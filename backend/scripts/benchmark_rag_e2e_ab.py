"""Đo đối chiếu A/B End-to-End từ Retrieval sang Qwen3-4B (`stage1` cũ vs `post_flat` mới).

Chạy offline KG (`nodes.json` + `relations.json`) + Qdrant local + `llama-server` (GGUF) trên Colab T4
hoặc nối trực tiếp tới Neo4j / API LLM sẵn có trên máy local.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import tempfile
import time
import urllib.request
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.benchmark_post_flat_survey import (
    _summarize_distribution,
    build_runtime,
    extract_unique_article_ids,
    warmup_runtime,
)
from src.api.api_schemas import ConfigData
from src.rag.llm_service import LegalLlamaOpenAIProviderService
from src.rag.rag_run_store import RAGRunStore
from src.rag.rag_service import LegalRAGAdapterService
from src.reasoning.rule_service import RuleService
from src.retrieval.retrieval_util import RetrievalUtil

_ARTICLE_MENTION_RE = re.compile(r"\bđiều\s+(\d+)\b", flags=re.IGNORECASE)
_WORD_RE = re.compile(r"[0-9a-zA-ZÀ-ỹđĐ]+", flags=re.UNICODE)


def _normalize_article_id(node_id: Optional[str]) -> str:
    raw = str(node_id or "").strip()
    if not raw:
        return ""
    return RetrievalUtil._extract_article_id(raw)


def _extract_article_numbers(text: str) -> set[int]:
    return {int(m.group(1)) for m in _ARTICLE_MENTION_RE.finditer(text or "")}


def _tokenize_vi(text: str) -> list[str]:
    return [m.group(0).lower() for m in _WORD_RE.finditer(text or "")]


def _token_f1(pred: str, ref: str) -> float:
    pred_toks = _tokenize_vi(pred)
    ref_toks = _tokenize_vi(ref)
    if not pred_toks or not ref_toks:
        return 0.0
    ref_counts: dict[str, int] = defaultdict(int)
    for t in ref_toks:
        ref_counts[t] += 1
    overlap = 0
    for t in pred_toks:
        if ref_counts[t] > 0:
            overlap += 1
            ref_counts[t] -= 1
    if overlap == 0:
        return 0.0
    prec = overlap / len(pred_toks)
    rec = overlap / len(ref_toks)
    return 2.0 * prec * rec / (prec + rec)


def _rouge_l_f1(pred: str, ref: str) -> float:
    a = _tokenize_vi(pred)[:512]
    b = _tokenize_vi(ref)[:512]
    if not a or not b:
        return 0.0
    prev = [0] * (len(b) + 1)
    for tok_a in a:
        curr = [0] * (len(b) + 1)
        for j, tok_b in enumerate(b, start=1):
            if tok_a == tok_b:
                curr[j] = prev[j - 1] + 1
            else:
                curr[j] = prev[j] if prev[j] >= curr[j - 1] else curr[j - 1]
        prev = curr
    lcs = prev[-1]
    if lcs == 0:
        return 0.0
    prec = lcs / len(a)
    rec = lcs / len(b)
    return 2.0 * prec * rec / (prec + rec)


def _load_real_qa_cases(path: Path) -> list[dict[str, Any]]:
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    cases: list[dict[str, Any]] = []
    for row in rows:
        gold_articles: list[str] = []
        seen: set[str] = set()
        for law in row.get("relevant_laws") or []:
            art_id = _normalize_article_id(law.get("node_id"))
            if art_id and art_id not in seen:
                seen.add(art_id)
                gold_articles.append(art_id)
        gold_nums: set[int] = set()
        for aid in gold_articles:
            if "_D" in aid:
                tail = aid.split("_D")[-1]
                if tail.isdigit():
                    gold_nums.add(int(tail))
        gold_nums |= _extract_article_numbers(row.get("answer") or "")
        cases.append(
            {
                "query_id": str(row.get("id") or len(cases) + 1),
                "question": str(row.get("question") or "").strip(),
                "gold_answer": str(row.get("answer") or "").strip(),
                "gold_context": ", ".join(
                    str(law.get("citation") or "")
                    for law in (row.get("relevant_laws") or [])
                    if law.get("citation")
                ),
                "gold_article_ids": gold_articles,
                "gold_article_numbers": sorted(gold_nums),
                "source": str(row.get("source") or "real_qa"),
                "category": str(row.get("category") or "unknown"),
            }
        )
    return cases


def _load_testcases_100(path: Path) -> list[dict[str, Any]]:
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    cases: list[dict[str, Any]] = []
    for idx, row in enumerate(rows, start=1):
        gold_ctx = str(row.get("gold_context") or "").strip()
        gold_ans = str(row.get("gold_answer") or "").strip()
        gold_nums = _extract_article_numbers(gold_ctx) | _extract_article_numbers(
            gold_ans
        )
        cases.append(
            {
                "query_id": f"{row.get('source', 'tc')}_{idx}",
                "question": str(row.get("question") or "").strip(),
                "gold_answer": gold_ans,
                "gold_context": gold_ctx,
                "gold_article_ids": [],
                "gold_article_numbers": sorted(gold_nums),
                "source": str(row.get("source") or "testcase"),
                "category": str(row.get("source") or "testcase"),
            }
        )
    return cases


def _stratified_sample(
    cases: list[dict[str, Any]], limit: int, seed: int
) -> list[dict[str, Any]]:
    if limit <= 0 or limit >= len(cases):
        return list(cases)
    rng = random.Random(seed)
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for c in cases:
        buckets[(c["category"], c["source"])].append(c)
    keys = sorted(buckets.keys())
    for k in keys:
        rng.shuffle(buckets[k])

    selected: list[dict[str, Any]] = []
    idx = 0
    while len(selected) < limit:
        added_in_round = False
        for k in keys:
            if idx < len(buckets[k]):
                selected.append(buckets[k][idx])
                added_in_round = True
                if len(selected) >= limit:
                    break
        if not added_in_round:
            break
        idx += 1
    return selected


def _resolve_model_name(base_url: str, requested_name: str) -> str:
    if requested_name.strip():
        return requested_name.strip()
    url = base_url.rstrip("/") + "/models"
    try:
        with urllib.request.urlopen(url, timeout=3.0) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        models = payload.get("data") or []
        if models and isinstance(models[0], dict) and models[0].get("id"):
            return str(models[0]["id"])
    except Exception:
        pass
    return "Qwen3-4b-Instruct-2507-Legal-V3"


class TrackedLlamaService(LegalLlamaOpenAIProviderService):
    """Bọc `LegalLlamaOpenAIProviderService` để đếm chính xác token và thời gian LLM."""

    def __init__(self, api_key: str, base_url: str, model_name: str) -> None:
        super().__init__(api_key=api_key, base_url=base_url, model_name=model_name)
        self.reset_turn_stats()

    def reset_turn_stats(self) -> None:
        self.turn_prompt_tokens = 0
        self.turn_completion_tokens = 0
        self.turn_total_tokens = 0
        self.turn_llm_ms = 0.0
        self.turn_llm_calls = 0

    def _create_chat_completion(
        self,
        messages: list[dict[str, str]],
        stream: bool = False,
        params: dict | None = None,
        response_format: dict | None = None,
    ):
        t0 = time.perf_counter()
        resp = super()._create_chat_completion(
            messages=messages,
            stream=stream,
            params=params,
            response_format=response_format,
        )
        self.turn_llm_ms += (time.perf_counter() - t0) * 1000.0
        self.turn_llm_calls += 1
        usage = getattr(resp, "usage", None)
        if usage is not None:
            self.turn_prompt_tokens += int(getattr(usage, "prompt_tokens", 0) or 0)
            self.turn_completion_tokens += int(
                getattr(usage, "completion_tokens", 0) or 0
            )
            self.turn_total_tokens += int(getattr(usage, "total_tokens", 0) or 0)
        return resp


def _load_base_config(reranker_backend: Optional[str], batch_size: int) -> ConfigData:
    cfg_path = BACKEND_DIR / "config" / "config.json"
    cfg_raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg = ConfigData.model_validate(cfg_raw)
    if reranker_backend:
        cfg.reranker_backend = reranker_backend  # type: ignore[assignment]
    if batch_size > 0:
        cfg.reranker_batch_size = batch_size
    return cfg


def _summarize_arm(records: list[dict[str, Any]]) -> dict[str, Any]:
    n = max(len(records), 1)
    ok = [r for r in records if r["status"] == "success"]
    ok_n = max(len(ok), 1)

    with_gold_ids = [r for r in ok if r["gold_article_ids"]]
    with_gold_nums = [r for r in ok if r["gold_article_numbers"]]

    e2e_list = [r["e2e_ms"] for r in ok]
    ret_list = [r["retrieval_ms"] for r in ok]
    llm_list = [r["llm_ms"] for r in ok]
    ctx_chars = [float(r["context_chars"]) for r in ok]
    prompt_toks = [float(r["prompt_tokens"]) for r in ok]
    comp_toks = [float(r["completion_tokens"]) for r in ok]

    total_comp = sum(comp_toks)
    total_llm_s = sum(llm_list) / 1000.0

    return {
        "total_queries": len(records),
        "success_count": len(ok),
        "error_count": len(records) - len(ok),
        "retrieval_hit_gold_rate": (
            round(
                sum(1 for r in with_gold_ids if r["retrieval_hit_gold"])
                / len(with_gold_ids)
                * 100.0,
                2,
            )
            if with_gold_ids
            else None
        ),
        "citation_present_rate": round(
            sum(1 for r in ok if r["citation_count"] > 0) / ok_n * 100.0, 2
        ),
        "cited_gold_article_rate": (
            round(
                sum(1 for r in with_gold_ids if r["cited_gold_article"])
                / len(with_gold_ids)
                * 100.0,
                2,
            )
            if with_gold_ids
            else None
        ),
        "gold_article_mention_rate": (
            round(
                sum(1 for r in with_gold_nums if r["mentioned_gold_article"])
                / len(with_gold_nums)
                * 100.0,
                2,
            )
            if with_gold_nums
            else None
        ),
        "avg_token_f1": round(sum(r["token_f1"] for r in ok) / ok_n, 4),
        "avg_rouge_l_f1": round(sum(r["rouge_l_f1"] for r in ok) / ok_n, 4),
        "avg_context_items": round(sum(r["context_items"] for r in ok) / ok_n, 2),
        "avg_context_unique_articles": round(
            sum(r["context_unique_articles"] for r in ok) / ok_n, 2
        ),
        "context_chars": _summarize_distribution(ctx_chars),
        "prompt_tokens": _summarize_distribution(prompt_toks),
        "completion_tokens": _summarize_distribution(comp_toks),
        "tokens_per_sec": (
            round(total_comp / total_llm_s, 2) if total_llm_s > 0 else 0.0
        ),
        "retrieval_ms": _summarize_distribution(ret_list),
        "llm_ms": _summarize_distribution(llm_list),
        "e2e_ms": _summarize_distribution(e2e_list),
        "total_wall_time_s": round(sum(e2e_list) / 1000.0, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Benchmark End-to-End RAG A/B (stage1 cũ vs post_flat mới) với Qwen3-4B."
    )
    parser.add_argument(
        "--dataset",
        choices=["real_qa", "testcases_100", "custom"],
        default="real_qa",
    )
    parser.add_argument("--dataset-path", type=str, default="")
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Giới hạn số câu (0 = chạy toàn bộ tập).",
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--mode", choices=["content", "scenario"], default="content")
    parser.add_argument("--offline-kg", action="store_true")
    parser.add_argument("--local-qdrant", action="store_true")
    parser.add_argument("--reranker-backend", type=str, default="local")
    parser.add_argument("--batch-size", type=int, default=0)
    parser.add_argument("--llm-base-url", type=str, default="http://127.0.0.1:8085/v1")
    parser.add_argument("--llm-model", type=str, default="")
    parser.add_argument("--llm-api-key", type=str, default="sk-local")
    parser.add_argument("--stage1-top-k", type=int, default=5)
    parser.add_argument("--post-flat-seed-k", type=int, default=5)
    parser.add_argument("--warm-up", type=int, default=2)
    parser.add_argument(
        "--checkpoint",
        type=str,
        default="",
        help="Đường dẫn file checkpoint JSONL (mặc định <output>.checkpoint.jsonl).",
    )
    parser.add_argument(
        "--save-every",
        type=int,
        default=5,
        help="Cập nhật file JSON tổng hợp sau mỗi N câu (mặc định 5).",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Bỏ qua checkpoint cũ và chạy mới từ đầu.",
    )
    parser.add_argument("--output", type=str, default="")
    args = parser.parse_args()

    if args.dataset == "real_qa":
        ds_path = (
            Path(args.dataset_path)
            if args.dataset_path
            else BACKEND_DIR / "data" / "Store" / "final_legal_qa_civil_family.jsonl"
        )
        all_cases = _load_real_qa_cases(ds_path)
    elif args.dataset == "testcases_100":
        ds_path = (
            Path(args.dataset_path)
            if args.dataset_path
            else BACKEND_DIR
            / "scripts"
            / "test_script_result"
            / "test_cases"
            / "rag_sync_testcases_content_20261219_051309.jsonl"
        )
        all_cases = _load_testcases_100(ds_path)
    else:
        if not args.dataset_path:
            raise ValueError("--dataset custom yêu cầu --dataset-path")
        ds_path = Path(args.dataset_path)
        all_cases = (
            _load_real_qa_cases(ds_path)
            if ds_path.suffix.lower() == ".jsonl"
            else _load_testcases_100(ds_path)
        )

    cases = _stratified_sample(all_cases, limit=args.limit, seed=args.seed)
    print(
        f"[Dataset] {args.dataset} ({ds_path.name}): chọn {len(cases)}/{len(all_cases)} câu.",
        flush=True,
    )

    neo4j, vs, hyb, ret, proxy, runtime_cfg, hw_info = build_runtime(
        offline_kg=args.offline_kg,
        local_qdrant=args.local_qdrant,
        backend_override=args.reranker_backend,
        batch_size_override=args.batch_size,
        enable_cache=False,
    )
    warmup_runtime(
        hybrid_svc=hyb,
        retrieval_svc=ret,
        reranker_proxy=proxy,
        cfg=runtime_cfg,
        device=hw_info["device"],
        steps=2,
    )

    base_cfg = _load_base_config(
        reranker_backend=args.reranker_backend,
        batch_size=runtime_cfg.reranker_batch_size,
    )
    arms: list[tuple[str, ConfigData]] = [
        (
            "stage1_old",
            base_cfg.model_copy(
                update={
                    "rerank_stage": "stage1",
                    "retrieval_top_k": args.stage1_top_k,
                    "qa_retrieval_top_k": args.stage1_top_k,
                }
            ),
        ),
        (
            "post_flat_v2",
            base_cfg.model_copy(
                update={
                    "rerank_stage": "post_flat",
                    "retrieval_top_k": args.post_flat_seed_k,
                    "qa_retrieval_top_k": args.post_flat_seed_k,
                    "post_flat_top_k": 6,
                    "post_flat_max_total_chars": 4500,
                    "post_flat_max_items_per_article": 2,
                }
            ),
        ),
    ]

    resolved_model = _resolve_model_name(args.llm_base_url, args.llm_model)
    print(f"[LLM] Connecting {args.llm_base_url} | model={resolved_model}", flush=True)
    llm_svc = TrackedLlamaService(
        api_key=args.llm_api_key,
        base_url=args.llm_base_url,
        model_name=resolved_model,
    )
    rule_svc = RuleService()

    orig_retrieve_mixed = ret.retrieve_mixed
    last_ret_ms = 0.0

    def _timed_retrieve_mixed(*r_args: Any, **r_kwargs: Any) -> dict[str, Any]:
        nonlocal last_ret_ms
        t0 = time.perf_counter()
        out = orig_retrieve_mixed(*r_args, **r_kwargs)
        last_ret_ms = (time.perf_counter() - t0) * 1000.0
        return out

    ret.retrieve_mixed = _timed_retrieve_mixed  # type: ignore[method-assign]

    out_path = (
        Path(args.output)
        if args.output
        else BACKEND_DIR
        / "experiments"
        / "eval"
        / f"rag_e2e_ab_{args.dataset}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ckpt_path = (
        Path(args.checkpoint)
        if args.checkpoint
        else out_path.with_suffix(".checkpoint.jsonl")
    )
    ckpt_path.parent.mkdir(parents=True, exist_ok=True)

    done_records: dict[tuple[str, str], dict[str, Any]] = {}
    if ckpt_path.exists() and not args.no_resume:
        for line in ckpt_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                arm_name = str(rec.get("arm") or "")
                qid = str(rec.get("query_id") or "")
                if arm_name and qid:
                    done_records[(qid, arm_name)] = rec
            except Exception:
                continue
        ok_resumed = sum(
            1 for rec in done_records.values() if rec.get("status") == "success"
        )
        print(
            f"[Checkpoint] Đã nạp {ok_resumed} lượt thành công từ {ckpt_path}",
            flush=True,
        )
    elif ckpt_path.exists() and args.no_resume:
        ckpt_path.unlink()

    pending_pairs = sum(
        1
        for case in cases
        for arm_name, _ in arms
        if done_records.get((case["query_id"], arm_name), {}).get("status") != "success"
    )
    print(
        f"[Progress] Còn {pending_pairs}/{len(cases) * len(arms)} lượt cần chạy.",
        flush=True,
    )

    def _ordered_records() -> dict[str, list[dict[str, Any]]]:
        ordered: dict[str, list[dict[str, Any]]] = {}
        for arm_name, _ in arms:
            arm_list: list[dict[str, Any]] = []
            for case in cases:
                rec = done_records.get((case["query_id"], arm_name))
                if rec is not None:
                    arm_list.append(rec)
            ordered[arm_name] = arm_list
        return ordered

    def _build_report_payload() -> (
        tuple[dict[str, Any], dict[str, Any], dict[str, Any]]
    ):
        records_by_arm = _ordered_records()
        summary = {
            arm_name: _summarize_arm(records_by_arm[arm_name]) for arm_name, _ in arms
        }
        s1 = summary.get("stage1_old", {})
        pf = summary.get("post_flat_v2", {})
        s1_pt = (s1.get("prompt_tokens") or {}).get("mean") or 0.0
        pf_pt = (pf.get("prompt_tokens") or {}).get("mean") or 0.0
        s1_llm = (s1.get("llm_ms") or {}).get("median") or 0.0
        pf_llm = (pf.get("llm_ms") or {}).get("median") or 0.0
        s1_e2e = (s1.get("e2e_ms") or {}).get("median") or 0.0
        pf_e2e = (pf.get("e2e_ms") or {}).get("median") or 0.0
        comparison = {
            "prompt_token_reduction_pct": (
                round((s1_pt - pf_pt) / s1_pt * 100.0, 2) if s1_pt > 0 else None
            ),
            "llm_speedup_median": round(s1_llm / pf_llm, 2) if pf_llm > 0 else None,
            "e2e_speedup_median": round(s1_e2e / pf_e2e, 2) if pf_e2e > 0 else None,
            "delta_cited_gold_article_pct": (
                round(
                    (pf.get("cited_gold_article_rate") or 0.0)
                    - (s1.get("cited_gold_article_rate") or 0.0),
                    2,
                )
                if pf.get("cited_gold_article_rate") is not None
                and s1.get("cited_gold_article_rate") is not None
                else None
            ),
            "delta_gold_article_mention_pct": (
                round(
                    (pf.get("gold_article_mention_rate") or 0.0)
                    - (s1.get("gold_article_mention_rate") or 0.0),
                    2,
                )
                if pf.get("gold_article_mention_rate") is not None
                and s1.get("gold_article_mention_rate") is not None
                else None
            ),
        }
        payload = {
            "created_at": datetime.now().isoformat(),
            "dataset": args.dataset,
            "dataset_path": str(ds_path),
            "mode": args.mode,
            "sample_size": len(cases),
            "seed": args.seed,
            "checkpoint_path": str(ckpt_path),
            "hardware": hw_info,
            "llm_model": resolved_model,
            "llm_base_url": args.llm_base_url,
            "summary": summary,
            "comparison": comparison,
            "details": records_by_arm,
        }
        return payload, summary, comparison

    def _save_report_snapshot() -> (
        tuple[dict[str, Any], dict[str, Any], dict[str, Any]]
    ):
        payload, summary, comparison = _build_report_payload()
        tmp_out = out_path.with_suffix(".tmp.json")
        tmp_out.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        tmp_out.replace(out_path)
        return payload, summary, comparison

    with (
        tempfile.TemporaryDirectory() as tmp_runs_dir,
        open(ckpt_path, "a", encoding="utf-8") as ckpt_fh,
    ):
        rag_svc = LegalRAGAdapterService(
            retrieval_service=ret,
            rule_service=rule_svc,
            legal_llm_service=llm_svc,
            run_store=RAGRunStore(output_dir=Path(tmp_runs_dir)),
        )

        try:
            if pending_pairs > 0 and args.warm_up > 0:
                for w_idx in range(args.warm_up):
                    q_warm = cases[w_idx % len(cases)]["question"]
                    llm_svc.reset_turn_stats()
                    try:
                        rag_svc.run_pipeline_sync(
                            input=q_warm, mode=args.mode, config_data=arms[1][1]
                        )
                    except Exception as exc:
                        print(f"[Warm-up] Warning: {exc}", flush=True)
                print(f"[Warm-up] Đã warm-up Qwen3-4B {args.warm_up} lượt.", flush=True)

            total = len(cases)
            new_queries_done = 0
            for idx, case in enumerate(cases, start=1):
                ran_any = False
                for arm_name, arm_cfg in arms:
                    prev = done_records.get((case["query_id"], arm_name))
                    if prev is not None and prev.get("status") == "success":
                        continue
                    ran_any = True
                    llm_svc.reset_turn_stats()
                    last_ret_ms = 0.0
                    t_e2e = time.perf_counter()
                    try:
                        res = rag_svc.run_pipeline_sync(
                            input=case["question"],
                            mode=args.mode,
                            config_data=arm_cfg,
                        )
                        e2e_ms = (time.perf_counter() - t_e2e) * 1000.0
                        answer = str(res.get("answer") or "")
                        rel_laws = res.get("relevant_laws") or []
                        citations = res.get("citations") or []

                        ctx_chars = sum(
                            len(str(x.get("content") or x.get("full_text") or ""))
                            for x in rel_laws
                        )
                        ret_arts = extract_unique_article_ids(rel_laws)
                        cited_arts = extract_unique_article_ids(citations)
                        gold_set = set(case["gold_article_ids"])
                        gold_nums = set(case["gold_article_numbers"])
                        ans_nums = _extract_article_numbers(answer)

                        rec: dict[str, Any] = {
                            "arm": arm_name,
                            "query_id": case["query_id"],
                            "source": case["source"],
                            "category": case["category"],
                            "question": case["question"],
                            "gold_answer": case["gold_answer"],
                            "gold_article_ids": case["gold_article_ids"],
                            "gold_article_numbers": case["gold_article_numbers"],
                            "status": "success",
                            "answer": answer,
                            "context_items": len(rel_laws),
                            "context_unique_articles": len(ret_arts),
                            "context_chars": ctx_chars,
                            "prompt_tokens": llm_svc.turn_prompt_tokens,
                            "completion_tokens": llm_svc.turn_completion_tokens,
                            "llm_calls": llm_svc.turn_llm_calls,
                            "retrieval_ms": round(last_ret_ms, 2),
                            "llm_ms": round(llm_svc.turn_llm_ms, 2),
                            "e2e_ms": round(e2e_ms, 2),
                            "retrieved_article_ids": ret_arts,
                            "cited_article_ids": cited_arts,
                            "citation_count": len(citations),
                            "retrieval_hit_gold": bool(gold_set & set(ret_arts)),
                            "cited_gold_article": bool(gold_set & set(cited_arts)),
                            "mentioned_gold_article": bool(gold_nums & ans_nums),
                            "token_f1": round(
                                _token_f1(answer, case["gold_answer"]), 4
                            ),
                            "rouge_l_f1": round(
                                _rouge_l_f1(answer, case["gold_answer"]), 4
                            ),
                        }
                    except Exception as exc:
                        e2e_ms = (time.perf_counter() - t_e2e) * 1000.0
                        rec = {
                            "arm": arm_name,
                            "query_id": case["query_id"],
                            "source": case["source"],
                            "category": case["category"],
                            "question": case["question"],
                            "gold_answer": case["gold_answer"],
                            "gold_article_ids": case["gold_article_ids"],
                            "gold_article_numbers": case["gold_article_numbers"],
                            "status": "error",
                            "error": str(exc),
                            "e2e_ms": round(e2e_ms, 2),
                        }
                    done_records[(case["query_id"], arm_name)] = rec
                    ckpt_fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    ckpt_fh.flush()

                if ran_any:
                    new_queries_done += 1
                    if new_queries_done % max(1, args.save_every) == 0 or idx == total:
                        _save_report_snapshot()
                if idx % 5 == 0 or idx == total:
                    print(
                        f"[E2E] {idx}/{total} câu (vừa chạy mới {new_queries_done} câu)...",
                        flush=True,
                    )
        finally:
            _, summary, comparison = _save_report_snapshot()
            if neo4j is not None:
                neo4j.close()
            vs.close()

    print("\n=== END-TO-END RAG A/B SUMMARY ===")
    for arm_name, m in summary.items():
        print(
            f"  {arm_name:14s} | ok={m['success_count']}/{m['total_queries']} | "
            f"ret_hit={m['retrieval_hit_gold_rate']}% cite_ok={m['citation_present_rate']}% "
            f"cite_gold={m['cited_gold_article_rate']}% mention_gold={m['gold_article_mention_rate']}% "
            f"F1={m['avg_token_f1']:.4f} RL={m['avg_rouge_l_f1']:.4f} | "
            f"ctx={m['context_chars']['mean']:.0f}ch ({m['avg_context_unique_articles']} arts) "
            f"ptok={m['prompt_tokens']['mean']:.0f} | "
            f"Med: ret={m['retrieval_ms']['median']:.0f}ms llm={m['llm_ms']['median']:.0f}ms "
            f"e2e={m['e2e_ms']['median']:.0f}ms ({m['tokens_per_sec']} tok/s)"
        )
    print("Comparison:", json.dumps(comparison, ensure_ascii=False))
    print(f"Saved E2E A/B report to: {out_path} (checkpoint: {ckpt_path})")


if __name__ == "__main__":
    main()
