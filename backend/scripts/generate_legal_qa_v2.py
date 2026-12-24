"""CLI sinh QA thường V2 từ selected article context.

Chạy từ thư mục ``backend/``. Mỗi lần sinh ghi vào một thư mục con
``generated_<run_name>`` dưới ``data/datasets/qa/v2/``.

Ví dụ smoke 1 Article, không judge:

    python scripts/generate_legal_qa_v2.py --article-ids BLDS_2015_D122 --output-dir data/datasets/qa/v2/generated_smoke

Ví dụ pilot 5 Article:

    python scripts/generate_legal_qa_v2.py --pilot-articles 5 --output-dir data/datasets/qa/v2/generated_pilot

Ví dụ full 107 Article, resume mặc định:

    python scripts/generate_legal_qa_v2.py --all --output-dir data/datasets/qa/v2/generated_gemini_v1

$articleIds = @(
  "BLDS_2015_D60", "BLDS_2015_D122", "BLDS_2015_D123", "BLDS_2015_D129",
  "BLDS_2015_D132", "BLDS_2015_D133", "BLDS_2015_D139", "BLDS_2015_D140",
  "BLDS_2015_D143", "BLDS_2015_D175", "BLDS_2015_D176", "BLDS_2015_D406",
  "BLDS_2015_D420", "BLDS_2015_D427", "BLDS_2015_D438", "BLDS_2015_D445",
  "BLDS_2015_D468",
  "LUAT_HNGD_2014_D8", "LUAT_HNGD_2014_D12", "LUAT_HNGD_2014_D33",
  "LUAT_HNGD_2014_D38", "LUAT_HNGD_2014_D41", "LUAT_HNGD_2014_D50",
  "LUAT_HNGD_2014_D74", "LUAT_HNGD_2014_D84", "LUAT_HNGD_2014_D96"
)

python scripts\generate_legal_qa_v2.py `
  --article-ids $articleIds `
  --output-dir data/datasets/qa/v2/generated_ref_exception_articles
"""

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.common.custom_exception import CustomException
from src.generation.qa_v2.service import run_generation_v2


def parse_args() -> argparse.Namespace:
    """Parse tham số dòng lệnh.

    Returns:
        argparse.Namespace: Tham số đã parse.
    """
    parser = argparse.ArgumentParser(
        description="Sinh QA thường V2 từ selected article context",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--context-file",
        type=str,
        default="data/processed/qa_selected_article_context.json",
        help="Đường dẫn selected article context",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="data/datasets/qa/v2/generated_qa_v2",
        help="Thư mục output dạng generated_<run_name>",
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument(
        "--article-ids",
        nargs="+",
        default=None,
        help="Danh sách Article ID cần sinh",
    )
    mode_group.add_argument(
        "--pilot-articles",
        type=int,
        default=None,
        help="Số Article chọn cho pilot",
    )
    mode_group.add_argument(
        "--all",
        action="store_true",
        help="Sinh toàn bộ Article trong context",
    )
    parser.add_argument(
        "--resume",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Resume từ checkpoint (mặc định bật)",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=3,
        help="Số lần thử tối đa mỗi Article",
    )
    judge_group = parser.add_mutually_exclusive_group()
    judge_group.add_argument(
        "--judge",
        action="store_true",
        dest="enable_judge",
        default=False,
        help="Cờ judge tùy chọn sau validator",
    )
    judge_group.add_argument(
        "--no-judge",
        action="store_false",
        dest="enable_judge",
        help="Tắt judge",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ xem danh sách Article/candidate, không gọi LLM",
    )
    return parser.parse_args()


def main() -> int:
    """Chạy CLI sinh QA V2.

    Returns:
        int: Exit code.
    """
    args = parse_args()
    try:
        result = run_generation_v2(
            context_file=Path(args.context_file),
            output_dir=Path(args.output_dir),
            article_ids=args.article_ids,
            pilot_articles=args.pilot_articles,
            generate_all=args.all,
            resume=args.resume,
            max_retries=args.max_retries,
            dry_run=args.dry_run,
            enable_judge=args.enable_judge,
        )
    except CustomException as exc:
        print(json.dumps(exc.to_dict(), ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
