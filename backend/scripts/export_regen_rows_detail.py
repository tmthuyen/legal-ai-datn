"""Xuất chi tiết từng row QA V2 regen ra file Markdown để kiểm tra.


Chạy từ backend/:
$env:PYTHONIOENCODING="utf-8"

# Xuất toàn bộ
python scripts\export_regen_rows_detail.py

# Chỉ xuất row failed
python scripts\export_regen_rows_detail.py --status failed --output-file README_rows_failed.md

# Xuất 5 row cụ thể
python scripts\export_regen_rows_detail.py --row-ids QA_SCENARIO_V2_000871 QA_SCENARIO_V2_001144 --output-file README_rows_check.md

"""

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.common.custom_exception import CustomException
from src.generation.citation_utils import extract_citation_ids
from src.utils.file_util import FileUtil


def parse_args() -> argparse.Namespace:
    """Parse tham số dòng lệnh.

    Returns:
        argparse.Namespace: Tham số đã parse.
    """
    parser = argparse.ArgumentParser(
        description="Xuất chi tiết từng row scenario_qa.jsonl ra Markdown"
    )
    parser.add_argument(
        "--input-dir",
        type=str,
        default="data/datasets/qa/v2/generated_gemini_v1_regen",
        help="Thư mục chứa scenario_qa.jsonl",
    )
    parser.add_argument(
        "--output-file",
        type=str,
        default="README_rows_detail.md",
        help="Tên file Markdown xuất ra trong input-dir",
    )
    parser.add_argument(
        "--status",
        nargs="+",
        default=None,
        help="Lọc status: ok / warning / failed",
    )
    parser.add_argument(
        "--variant-types",
        nargs="+",
        default=None,
        help="Lọc theo variant_type",
    )
    parser.add_argument(
        "--row-ids",
        nargs="+",
        default=None,
        help="Lọc theo danh sách id row",
    )
    return parser.parse_args()


def build_row_markdown(row: dict[str, object], index: int) -> str:
    """Dựng Markdown chi tiết cho một row.

    Args:
        row: Row QA V2 dạng dict.
        index: Số thứ tự row trong file xuất.

    Returns:
        str: Nội dung Markdown của row.
    """
    answer = str(row.get("answer", ""))
    cited_ids = set(extract_citation_ids(answer=answer))
    reasons = row.get("status_reasons") or []
    unresolved = row.get("unresolved_facts") or []
    lines: list[str] = [
        f"## {index}. {row.get('id', '')}",
        "",
        f"- **Article:** `{row.get('article_id', '')}`",
        f"- **Variant:** `{row.get('variant_type', '')}`",
        f"- **Reasoning:** `{row.get('reasoning_type', '')}`",
        f"- **Scenario group:** `{row.get('scenario_group_id', '')}`",
        f"- **Status:** `{row.get('status', '')}`",
        f"- **Attempt:** `{row.get('attempt', '')}`",
        "",
        "### Question",
        "",
        str(row.get("question", "")),
        "",
        "### Answer",
        "",
        answer,
        "",
        "### Unresolved facts",
        "",
    ]
    if unresolved:
        for fact in unresolved:
            lines.append(f"- {fact}")
    else:
        lines.append("_(không có)_")
    lines.extend(["", "### Status reasons", ""])
    if reasons:
        for reason in reasons:
            if not isinstance(reason, dict):
                continue
            lines.append(
                f"- `{reason.get('level', '')}` / `{reason.get('code', '')}`: "
                f"{reason.get('message', '')}"
            )
    else:
        lines.append("_(không có)_")
    lines.extend(["", "### Relevant laws", ""])
    laws = row.get("relevant_laws") or []
    if not laws:
        lines.append("_(không có)_")
    for law in laws:
        if not isinstance(law, dict):
            continue
        citation_id = law.get("citation_id")
        role = "CITED" if citation_id in cited_ids else "DISTRACTOR"
        lines.extend(
            [
                f"#### [{citation_id}] {law.get('citation', '')} — {role}",
                "",
                f"- `node_id`: `{law.get('node_id', '')}`",
                f"- `document_id`: `{law.get('document_id', '')}`",
                f"- `document_name`: `{law.get('document_name', '')}`",
                "",
                "**Content:**",
                "",
                str(law.get("content", "")),
                "",
            ]
        )
    lines.extend(["---", ""])
    return "\n".join(lines)


def filter_rows(
    rows: list[dict[str, object]],
    statuses: list[str] | None,
    variant_types: list[str] | None,
    row_ids: list[str] | None,
) -> list[dict[str, object]]:
    """Lọc row theo tham số.

    Args:
        rows: Danh sách row gốc.
        statuses: Danh sách status cần lấy.
        variant_types: Danh sách variant_type cần lấy.
        row_ids: Danh sách row id cần lấy.

    Returns:
        list[dict[str, object]]: Danh sách row sau lọc.
    """
    status_set = set(statuses) if statuses else None
    variant_set = set(variant_types) if variant_types else None
    id_set = set(row_ids) if row_ids else None
    result: list[dict[str, object]] = []
    for row in rows:
        if status_set is not None and str(row.get("status", "")) not in status_set:
            continue
        if (
            variant_set is not None
            and str(row.get("variant_type", "")) not in variant_set
        ):
            continue
        if id_set is not None and str(row.get("id", "")) not in id_set:
            continue
        result.append(row)
    return result


def main() -> int:
    """Chạy xuất chi tiết row ra Markdown.

    Returns:
        int: Exit code.
    """
    args = parse_args()
    input_dir = Path(args.input_dir)
    input_file = input_dir / "scenario_qa.jsonl"
    if not input_file.exists():
        print(
            json.dumps(
                CustomException(
                    message=f"Không tìm thấy file: {input_file}",
                    status_code=404,
                    error_code="INPUT_NOT_FOUND",
                ).to_dict(),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    rows = FileUtil.load_jsonl_file(file_path=input_file)
    selected = filter_rows(
        rows=rows,
        statuses=args.status,
        variant_types=args.variant_types,
        row_ids=args.row_ids,
    )
    chunks = [
        "# Chi tiết từng row QA V2 regen",
        "",
        f"- File nguồn: `{input_file}`",
        f"- Tổng row nguồn: {len(rows)}",
        f"- Row xuất ra: {len(selected)}",
        "",
    ]
    for index, row in enumerate(selected, start=1):
        chunks.append(build_row_markdown(row=row, index=index))
    output_path = FileUtil.save_text_file(
        content="\n".join(chunks),
        dir=input_dir,
        file_name=args.output_file,
    )
    print(
        json.dumps(
            {
                "output": str(output_path),
                "rows": len(selected),
                "total_rows": len(rows),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
