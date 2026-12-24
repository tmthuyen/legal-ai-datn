"""CLI regen answer cho QA thường V2 từ dataset hiện có.

Chạy từ thư mục ``backend/``. Mặc định là dry-run, không gọi LLM. Chỉ gọi LLM
khi truyền ``--apply``.

Ví dụ dry-run 20 row failed:

    python scripts/regenerate_legal_qa_v2.py --status failed --limit 20

Ví dụ smoke 20 row failed:

    python scripts/regenerate_legal_qa_v2.py --apply --status failed --limit 20


python scripts\regenerate_legal_qa_v2.py --apply --max-phan-thuc-per-article 15 --output-dir data/datasets/qa/v2/generated_gemini_v1_regen --resume
"""

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.common.custom_exception import CustomException
from src.generation.qa_v2.answer_regeneration import run_answer_regeneration_v2
from src.generation.qa_v2.models import ItemStatus, VariantType


def parse_args() -> argparse.Namespace:
    """Parse tham số dòng lệnh.

    Returns:
        argparse.Namespace: Tham số đã parse.
    """
    parser = argparse.ArgumentParser(
        description="Regen answer QA thường V2 từ row hiện có",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--source-dir",
        type=str,
        default="data/datasets/qa/v2/generated_gemini_v1",
        help="Thư mục dataset nguồn",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="data/datasets/qa/v2/generated_gemini_v1_regen",
        help="Thư mục output dạng generated_<run_name>",
    )
    parser.add_argument(
        "--context-file",
        type=str,
        default="data/processed/qa_selected_article_context.json",
        help="Đường dẫn selected article context",
    )
    parser.add_argument(
        "--row-ids",
        nargs="+",
        default=None,
        help="Danh sách row id cần regen",
    )
    parser.add_argument(
        "--article-ids",
        nargs="+",
        default=None,
        help="Danh sách article_id cần regen",
    )
    parser.add_argument(
        "--status",
        nargs="+",
        choices=[status.value for status in ItemStatus],
        default=None,
        help="Lọc theo status row",
    )
    parser.add_argument(
        "--variant-types",
        nargs="+",
        choices=[variant.value for variant in VariantType],
        default=None,
        help="Lọc theo variant_type",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Giới hạn số row xử lý",
    )
    parser.add_argument(
        "--max-phan-thuc-per-article",
        type=int,
        default=10,
        help="Tối đa số PHAN_THUC mỗi Article trong output (mặc định 10)",
    )
    parser.add_argument(
        "--max-tinh-tiet-du-per-article",
        type=int,
        default=2,
        help="Tối đa số TINH_TIET_DU mỗi Article trong output (mặc định 2)",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=3,
        help="Số lần gọi LLM tối đa mỗi row",
    )
    parser.add_argument(
        "--resume",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Resume từ regen_checkpoint.json (mặc định bật)",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ xem danh sách row được chọn, không gọi LLM (mặc định)",
    )
    mode_group.add_argument(
        "--apply",
        action="store_true",
        help="Gọi LLM và ghi output regen",
    )
    return parser.parse_args()


def main() -> int:
    """Chạy CLI regen answer QA V2.

    Returns:
        int: Exit code.
    """
    args = parse_args()
    dry_run = not args.apply
    try:
        result = run_answer_regeneration_v2(
            source_dir=Path(args.source_dir),
            output_dir=Path(args.output_dir),
            context_file=Path(args.context_file),
            row_ids=args.row_ids,
            article_ids=args.article_ids,
            statuses=args.status,
            variant_types=args.variant_types,
            limit=args.limit,
            max_phan_thuc_per_article=args.max_phan_thuc_per_article,
            max_tinh_tiet_du_per_article=args.max_tinh_tiet_du_per_article,
            max_retries=args.max_retries,
            resume=args.resume,
            dry_run=dry_run,
        )
    except CustomException as exc:
        print(json.dumps(exc.to_dict(), ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
