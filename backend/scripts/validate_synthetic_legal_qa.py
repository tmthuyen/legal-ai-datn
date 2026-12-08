"""CLI validate synthetic legal QA dataset.

Script này chỉ parse tham số và gọi service validate. Chạy từ thư mục
``backend/``.

Ví dụ validate dataset đã sinh, không gọi judge:

    python scripts/validate_synthetic_legal_qa.py --input data/datasets/qa/generated

Ví dụ validate và ghi report ra đường dẫn chỉ định:

    python scripts/validate_synthetic_legal_qa.py --input data/datasets/qa/generated --report data/datasets/qa/generated/validation_report.json

Ví dụ validate kèm LLM judge (gọi provider trong ``LLM_PROVIDER``):

    python scripts/validate_synthetic_legal_qa.py --input data/datasets/qa/pilot_v2 --judge

Mặc định không bật judge. Chạy ``--help`` để xem đủ tham số.
"""

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.generation.synthetic_data_generation import validate_dataset


def parse_args() -> argparse.Namespace:
    """Parse tham số dòng lệnh.

    Returns:
        argparse.Namespace: Tham số đã parse.
    """
    parser = argparse.ArgumentParser(
        description="Validate synthetic legal QA dataset",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Ví dụ:\n"
            "  python scripts/validate_synthetic_legal_qa.py --input data/datasets/qa/generated\n"
            "  python scripts/validate_synthetic_legal_qa.py --input data/datasets/qa/generated --report data/datasets/qa/generated/validation_report.json\n"
            "  python scripts/validate_synthetic_legal_qa.py --input data/datasets/qa/pilot_v2 --judge"
        ),
    )
    parser.add_argument(
        "--input",
        type=str,
        default="data/datasets/qa/generated",
        help="Thư mục chứa dataset",
    )
    parser.add_argument(
        "--report",
        nargs="?",
        const="__DEFAULT__",
        default=None,
        help="Đường dẫn file report. Nếu không truyền giá trị, dùng <input>/validation_report.json",
    )
    parser.add_argument(
        "--exclude-pending-review",
        action="store_true",
        help="Loại rule PENDING_REVIEW khi build allowed nodes",
    )
    parser.add_argument(
        "--judge",
        action="store_true",
        help="Chạy LLM judge sau khi validate",
    )
    return parser.parse_args()


def main() -> int:
    """Chạy CLI validate synthetic QA.

    Returns:
        int: Exit code.
    """
    args = parse_args()
    input_dir = Path(args.input)
    if args.report == "__DEFAULT__":
        output_report = input_dir / "validation_report.json"
    elif args.report:
        output_report = Path(args.report)
    else:
        output_report = None
    result = validate_dataset(
        input_dir=input_dir,
        output_report=output_report,
        include_pending_review=not args.exclude_pending_review,
        enable_judge=args.judge,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
