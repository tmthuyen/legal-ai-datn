"""Cross-Encoder Reranker cho tầng Retrieval pháp luật Việt Nam."""

import json
import math
import unicodedata
from collections import defaultdict, deque
from typing import Any, Dict, List, Optional, Sequence, Tuple

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from src.common.setting_config import get_settings
from src.utils.logger import setup_logger

logger = setup_logger("reranker", "reranker.log")

VALID_RERANKER_BACKENDS = ("local", "gradio_api")


def _sigmoid(x: float) -> float:
    """Chuyển logit thô sang xác suất trong khoảng (0, 1) ổn định số học."""
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    exp_x = math.exp(x)
    return exp_x / (1.0 + exp_x)


def _format_candidate_passage(node: Dict[str, Any]) -> str:
    """Ghép citation, tiêu đề và nội dung luật chỉ lúc gửi Cross-Encoder chấm điểm."""
    citation = str(node.get("citation") or "").strip()
    title = str(node.get("title") or "").strip()
    body = str(
        node.get("full_text") or node.get("text") or node.get("content") or ""
    ).strip()

    prefixes: List[str] = []
    body_prefix = body[:160].lower()
    if citation and citation.lower() not in body_prefix:
        prefixes.append(citation)
    if (
        title
        and title.lower() not in body_prefix
        and title.lower() not in citation.lower()
    ):
        prefixes.append(title)

    header = " — ".join(prefixes)
    if header and body:
        return f"{header}\n{body}"
    return body or header


def _extract_gradio_logits(payload: Any, texts: Sequence[str]) -> List[float]:
    """Trích xuất điểm logit/score đúng theo thứ tự danh sách `texts` đầu vào."""
    expected = len(texts)
    if expected == 0:
        return []

    if isinstance(payload, dict):
        debug = payload.get("debug")
        if isinstance(debug, dict):
            raw_logits = debug.get("logits")
            if isinstance(raw_logits, list) and len(raw_logits) == expected:
                return [float(x) for x in raw_logits]

        results = payload.get("results")
        if isinstance(results, list) and len(results) == expected:
            buckets: Dict[str, deque] = defaultdict(deque)
            for item in results:
                if not isinstance(item, dict):
                    continue
                txt = str(item.get("text") or "")
                if item.get("raw_logit") is not None:
                    val = float(item["raw_logit"])
                elif item.get("score") is not None:
                    prob = min(max(float(item["score"]), 1e-6), 1.0 - 1e-6)
                    val = math.log(prob / (1.0 - prob))
                else:
                    continue
                buckets[txt].append(val)

            aligned: List[float] = []
            for t in texts:
                if buckets.get(t):
                    aligned.append(buckets[t].popleft())
                else:
                    raise ValueError(
                        "Không khớp được văn bản trả về từ Gradio Space với input."
                    )
            return aligned

    if isinstance(payload, list) and len(payload) == expected:
        if all(isinstance(x, (int, float)) for x in payload):
            scores: List[float] = []
            for x in payload:
                val = float(x)
                if 0.0 < val < 1.0:
                    scores.append(math.log(val / (1.0 - val)))
                else:
                    scores.append(val)
            return scores

    raise ValueError(
        f"Định dạng phản hồi Gradio API không hợp lệ: {type(payload).__name__}"
    )


def _truncate_at_word_boundary(text: str, limit: int) -> str:
    """Giới hạn độ dài văn bản mà không cắt giữa từ nếu có ranh giới phù hợp."""
    if limit <= 0 or len(text) <= limit:
        return text
    truncated = text[:limit]
    boundary = truncated.rfind(" ")
    return truncated[:boundary] if boundary > 0 else truncated


VALID_FUSION_MODES = ("none", "minmax", "rank_fusion")


def _min_max_normalize(values: Sequence[float]) -> List[float]:
    """Chuẩn hóa Min-Max theo từng query; trả 0.5 nếu tất cả giá trị bằng nhau."""
    if not values:
        return []
    v_min = min(values)
    v_max = max(values)
    span = v_max - v_min
    if span <= 1e-12:
        return [0.5 for _ in values]
    return [(float(v) - v_min) / span for v in values]


def fuse_stage1_and_rerank_scores(
    candidates: Sequence[Dict[str, Any]],
    raw_logits: Sequence[float],
    fusion_mode: str = "none",
    alpha: float = 0.0,
    rank_rrf_k: int = 60,
    top_k: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Kết hợp điểm Stage-1 và Cross-Encoder logits theo từng query (không trộn raw score).

    Args:
        candidates: Danh sách ứng viên Stage-1.
        raw_logits: Điểm logit thô từ Cross-Encoder ứng với từng ứng viên.
        fusion_mode: 'none' (chỉ sắp theo rerank_logit), 'minmax' (chuẩn hóa Min-Max theo query),
            hoặc 'rank_fusion' (RRF giữa thứ hạng Stage-1 và thứ hạng Reranker).
        alpha: Trọng số nhánh Stage-1 trong khoảng [0.0, 1.0].
        rank_rrf_k: Hằng số làm mượt RRF cho chế độ 'rank_fusion'.
        top_k: Số lượng kết quả tối đa cần trả về.
    """
    mode = (fusion_mode or "none").strip().lower()
    if mode not in VALID_FUSION_MODES:
        raise ValueError(
            f"Unsupported fusion_mode '{fusion_mode}'. Expected one of {VALID_FUSION_MODES}."
        )
    alpha_f = float(alpha)
    if not (0.0 <= alpha_f <= 1.0):
        raise ValueError(f"fusion alpha must be in [0.0, 1.0], got {alpha}.")
    if len(candidates) != len(raw_logits):
        raise ValueError(
            f"Length mismatch: {len(candidates)} candidates vs {len(raw_logits)} raw_logits."
        )
    if not candidates:
        return []

    stage1_scores = [float(node.get("score") or 0.0) for node in candidates]
    logits = [float(x) for x in raw_logits]

    if mode == "minmax":
        norm_s1 = _min_max_normalize(stage1_scores)
        norm_rr = _min_max_normalize(logits)
        fused_scores = [
            alpha_f * s1 + (1.0 - alpha_f) * rr for s1, rr in zip(norm_s1, norm_rr)
        ]
    elif mode == "rank_fusion":
        s1_sorted = sorted(
            range(len(candidates)),
            key=lambda idx: (
                (
                    int(candidates[idx]["rank"])
                    if candidates[idx].get("rank") is not None
                    else idx + 1
                ),
                -stage1_scores[idx],
                idx,
            ),
        )
        rr_sorted = sorted(range(len(candidates)), key=lambda idx: (-logits[idx], idx))
        s1_ranks = [0] * len(candidates)
        rr_ranks = [0] * len(candidates)
        for rank_pos, orig_idx in enumerate(s1_sorted, 1):
            s1_ranks[orig_idx] = rank_pos
        for rank_pos, orig_idx in enumerate(rr_sorted, 1):
            rr_ranks[orig_idx] = rank_pos
        fused_scores = [
            alpha_f / (rank_rrf_k + s1_r) + (1.0 - alpha_f) / (rank_rrf_k + rr_r)
            for s1_r, rr_r in zip(s1_ranks, rr_ranks)
        ]
    else:
        fused_scores = logits

    reranked: List[Dict[str, Any]] = []
    for idx, (node, logit) in enumerate(zip(candidates, logits)):
        prob = _sigmoid(logit)
        item = dict(node)
        item["pre_rerank_rank"] = node.get("rank")
        item["pre_rerank_score"] = node.get("score")
        item["rerank_logit"] = round(logit, 6)
        item["rerank_score"] = round(prob, 6)
        if mode == "none":
            item["score"] = round(prob, 6)
        else:
            fused_val = round(float(fused_scores[idx]), 6)
            item["fusion_mode"] = mode
            item["fusion_alpha"] = round(alpha_f, 4)
            item["fused_score"] = fused_val
            item["score"] = fused_val
        src = str(node.get("retrieval_source") or "hybrid")
        item["retrieval_source"] = src if src.endswith("+rerank") else f"{src}+rerank"
        reranked.append(item)

    if mode == "none":
        reranked.sort(key=lambda x: x["rerank_logit"], reverse=True)
    else:
        reranked.sort(key=lambda x: (x["fused_score"], x["rerank_logit"]), reverse=True)

    limit = top_k if top_k is not None else len(reranked)
    final_list = reranked[:limit]
    for final_rank, item in enumerate(final_list, 1):
        item["rank"] = final_rank
    return final_list


class CrossEncoderReranker:
    """Bộ xếp hạng lại ứng viên điều luật bằng Cross-Encoder (mặc định AITeamVN/Vietnamese_Reranker)."""

    def __init__(
        self,
        model_name: Optional[str] = None,
        device: Optional[str] = None,
        batch_size: Optional[int] = None,
        max_length: Optional[int] = None,
        query_char_limit: Optional[int] = None,
        passage_char_limit: Optional[int] = None,
        fusion_mode: str = "none",
        fusion_alpha: float = 0.0,
        backend: Optional[str] = None,
        api_space: Optional[str] = None,
        api_name: Optional[str] = None,
        gradio_client: Any = None,
        tokenizer: Any = None,
        model: Any = None,
    ):
        """Khởi tạo CrossEncoderReranker theo cấu hình từ Settings hoặc ConfigData.

        Hỗ trợ 2 backend:
        - `'local'`: nạp tokenizer + AutoModelForSequenceClassification trên CPU/GPU cục bộ.
        - `'gradio_api'`: gọi Hugging Face Space qua `gradio_client` (nhẹ RAM/CPU).
        """
        settings = get_settings()
        self.model_name = model_name or settings.reranker_model_name
        resolved_backend = (
            "local"
            if (tokenizer is not None or model is not None) and backend is None
            else (backend or getattr(settings, "reranker_backend", "local"))
        )
        backend_norm = str(resolved_backend).strip().lower()
        if backend_norm not in VALID_RERANKER_BACKENDS:
            raise ValueError(
                f"Unsupported reranker backend '{resolved_backend}'. Expected one of {VALID_RERANKER_BACKENDS}."
            )
        self.backend = backend_norm
        self.api_space = (
            api_space
            or getattr(settings, "reranker_api_space", None)
            or "tmtdev/bge-reranker-v2-m3-api"
        )
        self.api_name = (
            api_name or getattr(settings, "reranker_api_name", None) or "/rerank"
        )
        self.gradio_client = gradio_client

        resolved_device = device or settings.reranker_device
        if resolved_device is None:
            resolved_device = "cuda" if torch.cuda.is_available() else "cpu"
        elif str(resolved_device).startswith("cuda") and not torch.cuda.is_available():
            logger.warning(
                "Yêu cầu thiết bị '%s' nhưng CUDA không khả dụng, tự động chuyển về 'cpu'.",
                resolved_device,
            )
            resolved_device = "cpu"
        self.device = resolved_device
        self.batch_size = batch_size or settings.reranker_batch_size
        self.max_length = max_length or settings.reranker_max_length
        self.query_char_limit = max(
            0,
            int(
                settings.reranker_query_char_limit
                if query_char_limit is None
                else query_char_limit
            ),
        )
        self.passage_char_limit = max(
            0,
            int(
                settings.reranker_passage_char_limit
                if passage_char_limit is None
                else passage_char_limit
            ),
        )
        self.configured_max_length = self.max_length
        mode_norm = (fusion_mode or "none").strip().lower()
        if mode_norm not in VALID_FUSION_MODES:
            raise ValueError(
                f"Unsupported fusion_mode '{fusion_mode}'. Expected one of {VALID_FUSION_MODES}."
            )
        if not (0.0 <= float(fusion_alpha) <= 1.0):
            raise ValueError(f"fusion_alpha must be in [0.0, 1.0], got {fusion_alpha}.")
        self.fusion_mode = mode_norm
        self.fusion_alpha = float(fusion_alpha)
        self.dtype_label = "api" if self.backend == "gradio_api" else "float32"
        self.model_max_position_embeddings: Optional[int] = None
        self.model_revision: Optional[str] = None
        self.tokenizer = tokenizer
        self.model = model

    def load_model(self) -> None:
        """Nạp model cục bộ hoặc khởi tạo Gradio client nếu dùng `gradio_api`."""
        if self.backend == "gradio_api":
            if self.gradio_client is not None:
                return
            from gradio_client import Client

            logger.info(
                "Đang kết nối Gradio Reranker Space '%s' (api_name=%s)...",
                self.api_space,
                self.api_name,
            )
            self.gradio_client = Client(self.api_space)
            logger.info(
                "Kết nối Gradio Reranker Space '%s' thành công.", self.api_space
            )
            return

        if self.model is not None and self.tokenizer is not None:
            return

        use_cuda = str(self.device).startswith("cuda") and torch.cuda.is_available()
        model_kwargs: Dict[str, Any] = {}
        if use_cuda:
            major_cc = (
                torch.cuda.get_device_capability()[0]
                if hasattr(torch.cuda, "get_device_capability")
                else 0
            )
            dtype = (
                torch.bfloat16
                if major_cc >= 8
                and hasattr(torch.cuda, "is_bf16_supported")
                and torch.cuda.is_bf16_supported()
                else torch.float16
            )
            model_kwargs["torch_dtype"] = dtype
            dtype_label = str(dtype).replace("torch.", "")
        else:
            dtype_label = "float32"
        self.dtype_label = dtype_label

        logger.info(
            "Đang nạp Cross-Encoder Reranker '%s' trên thiết bị '%s' (%s, batch_size=%d)...",
            self.model_name,
            self.device,
            dtype_label,
            self.batch_size,
        )
        self.model = AutoModelForSequenceClassification.from_pretrained(
            self.model_name, **model_kwargs
        )
        self.model.to(self.device)
        self.model.eval()
        model_config = getattr(self.model, "config", None)
        self.model_revision = getattr(model_config, "_commit_hash", None)
        tokenizer_kwargs = (
            {"revision": self.model_revision} if self.model_revision else {}
        )
        self.tokenizer = AutoTokenizer.from_pretrained(
            self.model_name, **tokenizer_kwargs
        )
        pos_limit = getattr(model_config, "max_position_embeddings", None)
        self.model_max_position_embeddings = (
            pos_limit if isinstance(pos_limit, int) else None
        )
        model_type = getattr(model_config, "model_type", "")
        if isinstance(pos_limit, int) and pos_limit > 0:
            effective_limit = (
                pos_limit - 2
                if model_type in ("roberta", "xlm-roberta", "camembert")
                and pos_limit > 2
                else pos_limit
            )
            if self.max_length > effective_limit:
                logger.info(
                    "Giới hạn max_length từ %d xuống %d theo cấu hình model '%s'.",
                    self.max_length,
                    effective_limit,
                    self.model_name,
                )
                self.max_length = effective_limit
        logger.info("Nạp Reranker '%s' hoàn tất.", self.model_name)

    def warmup(
        self,
        sample_pairs: Optional[Sequence[Tuple[str, str]]] = None,
        steps: int = 2,
    ) -> None:
        """Chạy warm-up trên thiết bị đích để ổn định CUDA allocator trước khi đo latency."""
        self.load_model()
        pairs = list(
            sample_pairs
            or [
                ("Quy định về hợp đồng vay tài sản?", "Điều 463. Hợp đồng vay tài sản.")
            ]
            * min(self.batch_size, 8)
        )
        for _ in range(max(steps, 1)):
            self.score_pairs(pairs)
        if str(self.device).startswith("cuda") and torch.cuda.is_available():
            torch.cuda.synchronize()

    def get_runtime_metadata(self) -> Dict[str, Any]:
        """Trả về thông tin cấu hình thực tế của model reranker sau khi nạp."""
        self.load_model()
        use_cuda = str(self.device).startswith("cuda") and torch.cuda.is_available()
        return {
            "model_name": self.model_name,
            "model_revision": self.model_revision,
            "device": str(self.device),
            "gpu_name": torch.cuda.get_device_name(0) if use_cuda else None,
            "dtype": self.dtype_label,
            "batch_size": self.batch_size,
            "configured_max_length": self.configured_max_length,
            "effective_max_length": self.max_length,
            "model_max_position_embeddings": self.model_max_position_embeddings,
            "query_char_limit": self.query_char_limit,
            "passage_char_limit": self.passage_char_limit,
            "input_normalization": "NFC",
            "character_truncation": "last whitespace boundary",
            "passage_format": "title + '\\n' + full_text (if title not already in prefix)",
        }

    def _prepare_pair(
        self, query: str, passage: str
    ) -> Tuple[Tuple[str, str], bool, bool]:
        """Cắt query và passage theo cùng giới hạn ký tự trước mọi tokenizer."""
        query = unicodedata.normalize("NFC", query)
        passage = unicodedata.normalize("NFC", passage)
        query_text = _truncate_at_word_boundary(query, self.query_char_limit)
        passage_text = _truncate_at_word_boundary(passage, self.passage_char_limit)
        return (
            (query_text, passage_text),
            query_text != query,
            passage_text != passage,
        )

    def measure_truncation_stats(
        self, query_candidates: Sequence[Tuple[str, Sequence[Dict[str, Any]]]]
    ) -> Dict[str, Any]:
        """Đo chính xác số cặp (query, passage) vượt quá effective_max_length (ngoài vòng đo latency)."""
        self.load_model()
        token_lengths: List[int] = []
        queries_with_truncation = 0
        input_char_truncated_pairs = 0
        query_char_truncated_pairs = 0
        passage_char_truncated_pairs = 0
        for query_text, cands in query_candidates:
            if not cands:
                continue
            prepared = [
                self._prepare_pair(query_text, _format_candidate_passage(c))
                for c in cands
            ]
            pairs = [pair for pair, _, _ in prepared]
            input_char_truncated_pairs += sum(
                query_cut or passage_cut for _, query_cut, passage_cut in prepared
            )
            query_char_truncated_pairs += sum(query_cut for _, query_cut, _ in prepared)
            passage_char_truncated_pairs += sum(
                passage_cut for _, _, passage_cut in prepared
            )
            enc = self.tokenizer(
                pairs,
                padding=False,
                truncation=False,
                return_attention_mask=False,
            )
            ids_list = (
                enc["input_ids"]
                if isinstance(enc, dict) or hasattr(enc, "__getitem__")
                else []
            )
            q_lens = [len(seq) for seq in ids_list]
            token_lengths.extend(q_lens)
            if any(length > self.max_length for length in q_lens):
                queries_with_truncation += 1

        total_pairs = len(token_lengths)
        if total_pairs == 0:
            return {
                "total_pairs": 0,
                "truncated_pairs": 0,
                "truncated_pairs_pct": 0.0,
                "queries_with_truncation": 0,
                "input_char_truncated_pairs": input_char_truncated_pairs,
                "query_char_truncated_pairs": query_char_truncated_pairs,
                "passage_char_truncated_pairs": passage_char_truncated_pairs,
                "effective_max_length": self.max_length,
                "median_tokens": 0,
                "p95_tokens": 0,
                "max_tokens": 0,
            }
        sorted_lens = sorted(token_lengths)
        truncated_pairs = sum(1 for x in sorted_lens if x > self.max_length)
        mid = sorted_lens[total_pairs // 2]
        p95_idx = min(int(round(0.95 * (total_pairs - 1))), total_pairs - 1)
        return {
            "total_pairs": total_pairs,
            "truncated_pairs": truncated_pairs,
            "truncated_pairs_pct": round(truncated_pairs / total_pairs * 100.0, 2),
            "queries_with_truncation": queries_with_truncation,
            "input_char_truncated_pairs": input_char_truncated_pairs,
            "query_char_truncated_pairs": query_char_truncated_pairs,
            "passage_char_truncated_pairs": passage_char_truncated_pairs,
            "effective_max_length": self.max_length,
            "configured_max_length": self.configured_max_length,
            "median_tokens": int(mid),
            "p95_tokens": int(sorted_lens[p95_idx]),
            "max_tokens": int(sorted_lens[-1]),
        }

    def _score_pairs_gradio(
        self, prepared_pairs: Sequence[Tuple[str, str]]
    ) -> List[float]:
        """Gửi các cặp (query, passage) lên Gradio Space API, gom theo từng query."""
        self.load_model()
        grouped_indices: Dict[str, List[int]] = defaultdict(list)
        for idx, (q_text, _) in enumerate(prepared_pairs):
            grouped_indices[q_text].append(idx)

        scores = [0.0] * len(prepared_pairs)
        for q_text, idx_list in grouped_indices.items():
            texts = [prepared_pairs[i][1] for i in idx_list]
            payload = self.gradio_client.predict(
                query=q_text,
                texts=json.dumps(texts, ensure_ascii=False),
                api_name=self.api_name,
            )
            logits = _extract_gradio_logits(payload, texts)
            for orig_idx, val in zip(idx_list, logits):
                scores[orig_idx] = float(val)
        return scores

    def score_pairs(
        self,
        pairs: Sequence[Tuple[str, str]],
        batch_size: Optional[int] = None,
        max_length: Optional[int] = None,
    ) -> List[float]:
        """Tính điểm relevance logit cho từng cặp (query, passage)."""
        if not pairs:
            return []
        self.load_model()

        prepared_pairs = [
            self._prepare_pair(query, passage)[0] for query, passage in pairs
        ]
        if self.backend == "gradio_api":
            return self._score_pairs_gradio(prepared_pairs)

        effective_batch_size = max(1, int(batch_size or self.batch_size))
        effective_max_length = int(max_length or self.max_length)
        if self.model_max_position_embeddings:
            effective_max_length = min(effective_max_length, self.max_length)

        # Sắp xếp theo tổng độ dài (query + passage) để gom các đoạn ngắn/dài vào cùng batch,
        # giảm padding thừa và VRAM, sau đó khôi phục đúng thứ tự ban đầu.
        indexed_pairs = sorted(
            enumerate(prepared_pairs),
            key=lambda item: len(item[1][0]) + len(item[1][1]),
        )
        scores = [0.0] * len(pairs)
        with torch.inference_mode():
            for i in range(0, len(indexed_pairs), effective_batch_size):
                chunk = indexed_pairs[i : i + effective_batch_size]
                batch = [pair for _, pair in chunk]
                inputs = self.tokenizer(
                    batch,
                    padding=True,
                    truncation=True,
                    max_length=effective_max_length,
                    return_tensors="pt",
                )
                if hasattr(inputs, "to"):
                    inputs = inputs.to(self.device)
                elif isinstance(inputs, dict):
                    inputs = {
                        k: v.to(self.device) if hasattr(v, "to") else v
                        for k, v in inputs.items()
                    }
                outputs = self.model(**inputs, return_dict=True)
                logits = outputs.logits.view(-1).float().cpu().tolist()
                for (orig_idx, _), val in zip(chunk, logits):
                    scores[orig_idx] = float(val)
        return scores

    def rerank(
        self,
        query: str,
        candidates: Sequence[Dict[str, Any]],
        top_k: Optional[int] = None,
        fusion_mode: Optional[str] = None,
        fusion_alpha: Optional[float] = None,
        batch_size: Optional[int] = None,
        max_length: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Chấm điểm lại và sắp xếp danh sách ứng viên theo mức độ liên quan với query."""
        if not query or not query.strip() or not candidates:
            return list(candidates[:top_k]) if top_k else list(candidates)

        pairs = [(query, _format_candidate_passage(c)) for c in candidates]
        try:
            raw_logits = self.score_pairs(
                pairs, batch_size=batch_size, max_length=max_length
            )
        except Exception as exc:
            if self.backend == "gradio_api":
                logger.warning(
                    "Gradio Reranker API lỗi (%s), fallback giữ nguyên thứ tự Stage 1.",
                    exc,
                )
                limit = top_k if top_k is not None else len(candidates)
                fallback_list = []
                for idx, node in enumerate(candidates[:limit], 1):
                    item = dict(node)
                    item["pre_rerank_rank"] = node.get("rank")
                    item["pre_rerank_score"] = node.get("score")
                    item["rank"] = idx
                    src = str(node.get("retrieval_source") or "hybrid")
                    item["retrieval_source"] = (
                        src
                        if src.endswith("+rerank_fallback")
                        else f"{src}+rerank_fallback"
                    )
                    fallback_list.append(item)
                return fallback_list
            raise

        mode = self.fusion_mode if fusion_mode is None else fusion_mode
        alpha = self.fusion_alpha if fusion_alpha is None else fusion_alpha
        return fuse_stage1_and_rerank_scores(
            candidates=candidates,
            raw_logits=raw_logits,
            fusion_mode=mode,
            alpha=alpha,
            top_k=top_k,
        )
