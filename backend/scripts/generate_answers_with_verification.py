"""CLI sinh answer có kiểm chứng (QA with verification).

Script chỉ parse tham số và gọi AnswerWithVerificationService. Chạy từ thư mục
``backend/``. Cấu hình ``LLM_PROVIDER``, ``LLM_MODEL`` và API key trong
``backend/.env``.

Ví dụ smoke 1 row, không judge:

    python scripts/generate_answers_with_verification.py --row-id ba5758cf551a8306:original --output-dir data/datasets/qa/verification/smoke

Ví dụ chạy toàn bộ 323 row scenario gốc:

    python scripts/generate_answers_with_verification.py --output-dir data/datasets/qa/verification/geminiflash-v1
    python scripts/generate_answers_with_verification.py --output-dir data/datasets/qa/verification/smoke

Dùng ``--judge`` để bật LLM judge sau khi sinh. Chạy ``--help`` để xem đủ tham số.
"""

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.common.custom_exception import CustomException
from src.generation.verification import AnswerWithVerificationService


def parse_args() -> argparse.Namespace:
    """Parse tham số dòng lệnh.

    Returns:
        argparse.Namespace: Tham số đã parse.
    """
    parser = argparse.ArgumentParser(
        description="Sinh answer có kiểm chứng từ row scenario gốc",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Ví dụ:\n"
            "  python scripts/generate_answers_with_verification.py --row-id ba5758cf551a8306:original --output-dir data/datasets/qa/verification_smoke\n"
            "  python scripts/generate_answers_with_verification.py --limit 2 --output-dir data/datasets/qa/verification_smoke\n"
            "  python scripts/generate_answers_with_verification.py --output-dir data/datasets/qa/verification\n"
            "  python scripts/generate_answers_with_verification.py --output-dir data/datasets/qa/verification --judge"
        ),
    )
    parser.add_argument(
        "--input",
        type=str,
        default="data/datasets/fact_extraction/geminiflash-v1/variants.json",
        help="Đường dẫn file variants.json",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="data/datasets/qa/verification",
        help="Thư mục output",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Giới hạn số row đầu tiên (dùng cho smoke)",
    )
    parser.add_argument(
        "--row-id",
        action="append",
        default=None,
        help="Chỉ chạy row có row_id này; có thể truyền nhiều lần",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Chạy lại dù output đã có",
    )
    parser.add_argument(
        "--judge",
        action="store_true",
        help="Bật LLM judge sau khi sinh",
    )
    parser.add_argument(
        "--max-attempts",
        type=int,
        default=2,
        help="Số lần thử tối đa cho mỗi call LLM",
    )
    return parser.parse_args()


def main() -> int:
    """Chạy CLI sinh answer có kiểm chứng.

    Returns:
        int: Exit code.
    """
    args = parse_args()
    try:
        service = AnswerWithVerificationService(
            input_path=Path(args.input),
            output_dir=Path(args.output_dir),
            max_attempts=args.max_attempts,
        )
        summary = service.run(
            limit=args.limit,
            row_ids=args.row_id,
            force=args.force,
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

    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    return 1 if summary.get("fatal_error") else 0


if __name__ == "__main__":
    raise SystemExit(main())
