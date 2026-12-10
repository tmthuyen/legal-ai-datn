"""Chuẩn hóa các bộ scenario_qa.jsonl do LLM sinh thành dataset JSON chuẩn eval (Article-level)."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from src.eval.dataset_eval import EvaluationDatasetLoader  # noqa: E402

SYNTHETIC_SOURCES: List[Tuple[str, str, str]] = [
    (
        "gptluna_v2",
        "data/Store/generated_gptluna_v2/scenario_qa.jsonl",
        "data/eval/scenario_gptluna_v2_scope.json",
    ),
    (
        "gptluna_v3",
        "data/Store/generated_gptluna_v3/scenario_qa.jsonl",
        "data/eval/scenario_gptluna_v3_scope.json",
    ),
    (
        "geminiflashlite_v3",
        "data/Store/generated_geminiflashlite_v3/scenario_qa.jsonl",
        "data/eval/scenario_geminiflashlite_v3_scope.json",
    ),
]


def load_node_map(nodes_path: Path) -> Dict[str, Dict[str, Any]]:
    """Nạp toàn bộ node KG để tra cứu quan hệ cha tới cấp Article."""
    nodes = json.loads(nodes_path.read_text(encoding="utf-8"))
    return {n["node_id"]: n for n in nodes if n.get("node_id")}


def resolve_to_article(node_id: str, node_map: Dict[str, Dict[str, Any]]) -> str:
    """Đi ngược chuỗi parent_id để ánh xạ node Khoản/Điểm/Điều về node_id cấp Article."""
    cur = node_id
    visited: Set[str] = set()
    while cur and cur not in visited:
        visited.add(cur)
        node = node_map.get(cur)
        if not node:
            break
        if (node.get("type") or node.get("label")) == "Article":
            return cur
        cur = node.get("parent_id")
    raise ValueError(f"Không ánh xạ được node_id '{node_id}' về cấp Article.")


def infer_hop_type(article_ids: List[str]) -> str:
    """Suy luận hop_type dựa trên số lượng Article và văn bản chứa chúng."""
    if len(article_ids) <= 1:
        return "SINGLE_HOP"
    docs = {aid.split("_D")[0] for aid in article_ids if "_D" in aid}
    return "MULTI_HOP_CROSS_DOC" if len(docs) > 1 else "MULTI_HOP_INTRA_DOC"


def convert_scenario_jsonl_to_eval_json(
    source_tag: str,
    input_jsonl: Path,
    output_json: Path,
    node_map: Dict[str, Dict[str, Any]],
    report_path: Path,
) -> Dict[str, Any]:
    """Chuyển đổi 1 file scenario_qa.jsonl sang schema eval JSON chuẩn theo Article."""
    review_status = "unknown"
    if report_path.exists():
        rep_data = json.loads(report_path.read_text(encoding="utf-8"))
        review_status = str(rep_data.get("review_status") or "unknown")

    eval_items: List[Dict[str, Any]] = []
    seen_questions: Set[str] = set()

    for line_no, raw_line in enumerate(
        input_jsonl.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not raw_line.strip():
            continue
        item = json.loads(raw_line)
        raw_id = str(item.get("id") or f"ROW_{line_no}").strip()
        qtext = str(item.get("question") or "").strip()
        if not qtext:
            raise ValueError(f"Câu hỏi rỗng tại {input_jsonl}:{line_no}")
        if qtext in seen_questions:
            raise ValueError(f"Trùng câu hỏi trong {source_tag}: {qtext}")
        seen_questions.add(qtext)

        article_ids: List[str] = []
        raw_node_ids: List[str] = []
        for law in item.get("relevant_laws", []):
            nid = str(law.get("node_id") or "").strip()
            if not nid:
                continue
            raw_node_ids.append(nid)
            art_id = resolve_to_article(nid, node_map)
            if art_id not in article_ids:
                article_ids.append(art_id)

        if not article_ids:
            raise ValueError(f"Không có Article ground truth tại {source_tag}:{raw_id}")

        eval_items.append(
            {
                "query_id": f"{source_tag}__{raw_id}",
                "question": qtext,
                "ground_truth_node_ids": article_ids,
                "source_dataset": f"synthetic_{source_tag}_scenario",
                "hop_type": infer_hop_type(article_ids),
                "qa_type": item.get("qa_type", "scenario"),
                "category": item.get("category"),
                "review_status": review_status,
                "raw_relevant_node_ids": raw_node_ids,
            }
        )

    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(
        json.dumps(eval_items, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "source_tag": source_tag,
        "count": len(eval_items),
        "review_status": review_status,
        "output_json": str(output_json),
        "questions": seen_questions,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Chuẩn hóa các bộ scenario_qa.jsonl LLM sinh thành eval JSON cấp Article."
    )
    parser.add_argument(
        "--nodes_path",
        type=str,
        default="data/processed/nodes.json",
        help="Đường dẫn file nodes.json của Knowledge Graph.",
    )
    args = parser.parse_args()

    nodes_path = BACKEND_DIR / args.nodes_path
    node_map = load_node_map(nodes_path)
    loader = EvaluationDatasetLoader(kg_nodes_path=nodes_path)

    global_questions: Set[str] = set()
    total_rows = 0
    for tag, rel_in, rel_out in SYNTHETIC_SOURCES:
        in_path = BACKEND_DIR / rel_in
        out_path = BACKEND_DIR / rel_out
        rep_path = in_path.parent / "generation_report.json"

        meta = convert_scenario_jsonl_to_eval_json(
            source_tag=tag,
            input_jsonl=in_path,
            output_json=out_path,
            node_map=node_map,
            report_path=rep_path,
        )
        cross_dups = global_questions & meta["questions"]
        if cross_dups:
            raise ValueError(
                f"Phát hiện {len(cross_dups)} câu hỏi trùng giữa '{tag}' và các bộ trước."
            )
        global_questions |= meta["questions"]
        total_rows += meta["count"]

        queries, val_rep = loader.load_dataset(out_path)
        if not val_rep.get("is_valid"):
            raise ValueError(f"Dataset '{out_path}' không hợp lệ: {val_rep}")
        print(
            f"[OK] {tag}: {len(queries)} queries | valid={val_rep['is_valid']} | "
            f"review_status={meta['review_status']} | hop={val_rep['hop_type_distribution']} -> {out_path}"
        )

    print(
        f"\nHoàn tất chuẩn hóa {total_rows} câu scenario (0 câu trùng chéo). "
        "Lưu ý: cả 3 bộ có review_status=auto_validated_needs_human_review, chỉ dùng báo cáo bổ sung theo từng nguồn."
    )


if __name__ == "__main__":
    main()
