"""CLI validate deterministic cho dataset QA thường V2.

Chạy từ thư mục ``backend/``.

Ví dụ:

    python scripts/validate_legal_qa_v2.py \
      --input data/datasets/qa/v2/generated_full \
      --report data/datasets/qa/v2/generated_full/validation_report.json
"""

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.common.custom_exception import CustomException
from src.generation.qa_v2.validator import validate_dataset_v2


def parse_args() -> argparse.Namespace:
    """Parse tham số dòng lệnh.

    Returns:
        argparse.Namespace: Tham số đã parse.
    """
    parser = argparse.ArgumentParser(
        description="Validate dataset QA thường V2",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--input",
        type=str,
        default="data/datasets/qa/v2/generated_qa_v2",
        help="Thư mục chứa scenario_qa.jsonl",
    )
    parser.add_argument(
        "--report",
        nargs="?",
        const="__DEFAULT__",
        default=None,
        help="Đường dẫn file report; nếu không truyền giá trị dùng <input>/validation_report.json",
    )
    parser.add_argument(
        "--context-file",
        type=str,
        default="data/processed/qa_selected_article_context.json",
        help="Đường dẫn selected article context để đối chiếu",
    )
    return parser.parse_args()


def main() -> int:
    """Chạy CLI validate QA V2.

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
    try:
        report = validate_dataset_v2(
            input_dir=input_dir,
            output_report=output_report,
            context_file=Path(args.context_file),
        )
    except CustomException as exc:
        print(json.dumps(exc.to_dict(), ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
