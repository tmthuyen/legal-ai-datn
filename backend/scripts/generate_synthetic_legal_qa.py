"""CLI sinh synthetic legal QA dataset.

Script này chỉ parse tham số và gọi service sinh QA. Chạy từ thư mục
``backend/``. Cấu hình ``LLM_PROVIDER`` và API key tương ứng trong
``backend/.env`` (``OPENAI_API_KEY`` hoặc ``GEMINI_API_KEY``).

Ví dụ chạy smoke test 1 Article, 1 câu, không gọi judge:

    python scripts/generate_synthetic_legal_qa.py --pilot --article-ids BLDS_2015_D586 --qa-type content --min-per-article 1 --max-per-article 1 --no-judge --output-dir data/datasets/qa/smoke

Ví dụ chạy pilot 5 Article, chưa gọi judge:

    python scripts/generate_synthetic_legal_qa.py --pilot --articles 5 --qa-type both --min-per-article 5 --max-per-article 10 --no-judge --output-dir data/datasets/qa/pilot_v2

Ví dụ chạy toàn bộ Article, judge bật mặc định:

    python scripts/generate_synthetic_legal_qa.py --all --qa-type both --min-per-article 5 --max-per-article 10 --output-dir data/datasets/qa/generated --no-judge

Dùng ``--no-judge`` để tắt judge khi sinh. Chạy ``--help`` để xem đủ tham số.
"""

""" 
cd C:\52300070_TMTHUYEN\LEARN_MORE\Apps\datn-legal-ai\backend
$env:PYTHONIOENCODING="utf-8"
1. Smoke test trước — 1 Article, 1 QA mỗi loại, không judge
.\.venv\Scripts\python.exe scripts\generate_synthetic_legal_qa.py `
  --pilot `
  --article-ids BLDS_2015_D586 `
  --qa-type both `
  --min-per-article 1 `
  --max-per-article 1 `
  --no-judge `
  --output-dir data/datasets/qa/smoke_v3
Lệnh này có gọi LLM để sinh QA, nhưng không gọi judge.
2. Pilot 5 Article
.\.venv\Scripts\python.exe scripts\generate_synthetic_legal_qa.py `
  --pilot `
  --articles 3 `
  --qa-type both `
  --min-per-article 5 `
  --max-per-article 10 `
  --no-judge `
  --output-dir data/datasets/qa/pilot_v3
3. Chạy toàn bộ
.\.venv\Scripts\python.exe scripts\generate_synthetic_legal_qa.py `
  --all `
  --qa-type both `
  --min-per-article 5 `
  --max-per-article 10 `
  --no-judge `
  --output-dir data/datasets/qa/generated_gptluna_v3
4. Validate sau khi sinh
.\.venv\Scripts\python.exe scripts\validate_synthetic_legal_qa.py `
  --input data/datasets/qa/pilot_v3 `
  --report data/datasets/qa/pilot_v3/validation_report.json
Muốn chạy thêm LLM judge sau validate thì thêm --judge.

"""

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.generation.synthetic_data_generation import run_all, run_pilot


def parse_args() -> argparse.Namespace:
    """Parse tham số dòng lệnh.

    Returns:
        argparse.Namespace: Tham số đã parse.
    """
    parser = argparse.ArgumentParser(
        description="Sinh synthetic legal QA dataset",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Ví dụ:\n"
            "  python scripts/generate_synthetic_legal_qa.py --pilot --article-ids BLDS_2015_D586 --qa-type content --min-per-article 1 --max-per-article 1 --no-judge --output-dir data/datasets/qa/smoke\n"
            "  python scripts/generate_synthetic_legal_qa.py --pilot --articles 5 --qa-type both --min-per-article 5 --max-per-article 10 --no-judge --output-dir data/datasets/qa/pilot_v2\n"
            "  python scripts/generate_synthetic_legal_qa.py --all --qa-type both --min-per-article 5 --max-per-article 10 --output-dir data/datasets/qa/generated"
        ),
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--pilot", action="store_true", help="Chạy pilot")
    mode_group.add_argument("--all", action="store_true", help="Chạy toàn bộ Article")

    parser.add_argument(
        "--article-ids",
        nargs="*",
        default=None,
        help="Danh sách Article ID cần sinh",
    )
    parser.add_argument(
        "--articles",
        type=int,
        default=None,
        help="Số lượng Article pilot mặc định cần lấy",
    )
    parser.add_argument(
        "--qa-type",
        choices=["content", "scenario", "both"],
        default="both",
        help="Loại QA cần sinh",
    )
    parser.add_argument(
        "--min-per-article", type=int, default=5, help="Số QA tối thiểu"
    )
    parser.add_argument("--max-per-article", type=int, default=10, help="Số QA tối đa")
    parser.add_argument(
        "--output-dir",
        type=str,
        default="data/datasets/qa/generated",
        help="Thư mục output",
    )
    parser.add_argument(
        "--exclude-pending-review",
        action="store_true",
        help="Loại rule PENDING_REVIEW",
    )
    parser.add_argument(
        "--no-judge",
        action="store_true",
        help="Tắt LLM judge sau khi sinh",
    )
    return parser.parse_args()


def main() -> int:
    """Chạy CLI sinh synthetic QA.

    Returns:
        int: Exit code.
    """
    args = parse_args()
    qa_types = ["content", "scenario"] if args.qa_type == "both" else [args.qa_type]
    output_dir = Path(args.output_dir)
    include_pending_review = not args.exclude_pending_review
    enable_judge = None if not args.no_judge else False

    article_ids = args.article_ids
    if args.pilot and article_ids is None and args.articles is not None:
        from src.generation.service import DEFAULT_PILOT_ARTICLES

        article_ids = DEFAULT_PILOT_ARTICLES[: args.articles]

    if args.pilot:
        result = run_pilot(
            article_ids=article_ids,
            min_per_article=args.min_per_article,
            max_per_article=args.max_per_article,
            qa_types=qa_types,
            output_dir=output_dir,
            include_pending_review=include_pending_review,
            enable_judge=enable_judge,
        )
    else:
        result = run_all(
            min_per_article=args.min_per_article,
            max_per_article=args.max_per_article,
            qa_types=qa_types,
            output_dir=output_dir,
            include_pending_review=include_pending_review,
            enable_judge=enable_judge,
        )

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
