"""
python scripts/eval_v1.py
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any, Optional

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


from src.utils.file_util import FileUtil


def load_test_cases() -> list[dict]:
    test_files = [
        {
            "source": "meta",
            "file": "test_meta.json",
        },
        {
            "source": "claude",
            "file": "test_claude.json",
        },
    ]

    data = []

    for tf in test_files:
        print(f"Loading test data from {tf['file']}...")

        test_data = []
        file = tf["file"]
        source = tf["source"]

        try:
            test_data = FileUtil.load_json_file(
                file_path=FileUtil.get_data_dir() / file
            )

            for test_case in test_data:
                test_case["source"] = source
                data.append(
                    {
                        "source": source,
                        "question": test_case["question"],
                        "gold_context": test_case["context"],
                        "gold_answer": test_case["answer"],
                    }
                )
        except Exception as e:
            print(f"Error loading test data from {file}: {e}")
            continue
        finally:
            print(
                f"Loaded {len(test_data)} test cases from {file}. Total test cases: {len(data)}"
            )

        print(f"Total test cases loaded: {len(data)}")
        print(
            f"Test cases by source: {Counter([test_case['source'] for test_case in data])}"
        )

    return data


load_test_cases()
