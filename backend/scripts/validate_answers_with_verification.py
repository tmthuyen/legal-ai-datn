"""CLI validate file answers_with_verification.jsonl.

Script chỉ parse tham số và gọi hàm validate của service. Chạy từ thư mục
``backend/``.

Ví dụ validate thư mục output:

    python scripts/validate_answers_with_verification.py --input data/datasets/qa/verification

Ví dụ validate kèm LLM judge:

    python scripts/validate_answers_with_verification.py --input data/datasets/qa/verification --judge

Mặc định không bật judge. Chạy ``--help`` để xem đủ tham số.
"""

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.common.custom_exception import CustomException
from src.generation.verification import validate_answers_file


def parse_args() -> argparse.Namespace:
    """Parse tham số dòng lệnh.

    Returns:
        argparse.Namespace: Tham số đã parse.
    """
    parser = argparse.ArgumentParser(
        description="Validate answers_with_verification.jsonl",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Ví dụ:\n"
            "  python scripts/validate_answers_with_verification.py --input data/datasets/qa/verification\n"
            "  python scripts/validate_answers_with_verification.py --input data/datasets/qa/verification --report data/datasets/qa/verification/validation_report.json\n"
            "  python scripts/validate_answers_with_verification.py --input data/datasets/qa/verification --judge"
        ),
    )
    parser.add_argument(
        "--input",
        type=str,
        default="data/datasets/qa/verification",
        help="Thư mục output hoặc đường dẫn file answers_with_verification.jsonl",
    )
    parser.add_argument(
        "--report",
        type=str,
        default=None,
        help="Đường dẫn file report; mặc định <input>/validation_report.json",
    )
    parser.add_argument(
        "--judge",
        action="store_true",
        help="Chạy LLM judge sau khi validate",
    )
    return parser.parse_args()


def main() -> int:
    """Chạy CLI validate answer có kiểm chứng.

    Returns:
        int: Exit code.
    """
    args = parse_args()
    try:
        report = validate_answers_file(
            input_path=Path(args.input),
            report_path=Path(args.report) if args.report else None,
            enable_judge=args.judge,
        )
    except CustomException as error:
        print(
            json.dumps(
                {
                    "error_code": error.error_code,
                    "message": error.message,
                    "status_code": error.status_code,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    except Exception as error:
        print(json.dumps({"message": str(error)}, ensure_ascii=False, indent=2))
        return 1

    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
