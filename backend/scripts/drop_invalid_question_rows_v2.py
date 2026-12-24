"""CLI lọc bỏ row có lỗi câu hỏi cứng khỏi dataset QA V2.

Mặc định chỉ thống kê (dry-run). Thêm ``--apply`` để tạo backup và ghi thay đổi.
Không gọi LLM.

Ví dụ chạy từ thư mục ``backend/``:

    python scripts/drop_invalid_question_rows_v2.py --apply
"""

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from src.generation.qa_v2.dataset_filter import drop_hard_question_error_rows


def parse_args() -> argparse.Namespace:
    """Parse tham số dòng lệnh.

    Returns:
        argparse.Namespace: Tham số đã parse.
    """
    parser = argparse.ArgumentParser(
        description="Lọc bỏ row lỗi câu hỏi cứng khỏi dataset QA V2",
    )
    parser.add_argument(
        "--dataset-dir",
        type=str,
        default="data/datasets/qa/v2/generated_gemini_v1",
        help="Thư mục dataset QA V2 cần lọc",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Ghi thay đổi ra file; bỏ trống chỉ thống kê",
    )
    return parser.parse_args()


def main() -> int:
    """Chạy CLI lọc row lỗi câu hỏi cứng.

    Returns:
        int: Exit code.
    """
    args = parse_args()
    report = drop_hard_question_error_rows(
        dataset_dir=Path(args.dataset_dir),
        apply=args.apply,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
