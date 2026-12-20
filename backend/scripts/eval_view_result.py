"""
python scripts/eval_view_result.py --result_file rag_sync_testcases_content_20261219_051309.jsonl --sleep_time 1.0
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter, sleep
from typing import Any, Optional

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


from src.utils.file_util import FileUtil

EVAL_DIR = FileUtil.get_project_root() / "scripts" / "test_script_result" / "test_cases"


def parse_args() -> argparse.Namespace:
    """Đọc tham số dòng lệnh cho pipeline RAG sync.

    Returns:
        argparse.Namespace: Tham số đã parse.
    """
    parser = argparse.ArgumentParser(
        description="Chạy pipeline RAG đồng bộ cho scripts/eval."
    )
    parser.add_argument(
        "--result_file",
        type=str,
        default="rag_sync_testcases_content_20261219_051309.jsonl",
        help="Đường dẫn tới file kết quả đã eval (jsonl).",
    )

    parser.add_argument(
        "--sleep_time",
        type=float,
        default=1.0,
        help="Thời gian sleep giữa các kết quả (giây).",
    )

    return parser.parse_args()


def load_result_file(file_path: Path) -> list[dict[str, Any]]:
    """load jsonl file đã eval"""

    data = FileUtil.load_jsonl_file(file_path=file_path)

    return data


def main():
    args = parse_args()

    result_file_path = EVAL_DIR / args.result_file

    if not result_file_path.exists():
        print(f"File {result_file_path} không tồn tại.")
        sys.exit(1)

    results = load_result_file(result_file_path)

    for idx, result in enumerate(results):
        print(f"Result {idx + 1}:")
        print(json.dumps(result, indent=4, ensure_ascii=False))
        print("-" * 40)

        # sleep
        sleep(args.sleep_time)

        # nhập input nếu 1 là tiếp tục, 0 là dừng
        user_input = input("Nhập 1 để tiếp tục, 0 để dừng: ")
        if user_input.strip() == "0":
            print("Dừng hiển thị kết quả.")
            break


if __name__ == "__main__":
    main()
