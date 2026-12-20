"""Chạy pipeline RAG đồng bộ cho scripts/eval.

Script là client mỏng: đọc config, khởi tạo service, gọi
`LegalRAGService.run_pipeline_sync` và lưu kết quả JSON.

Chạy (từ thư mục `backend/`):

    python scripts/run_rag_pipeline.py
    python scripts/run_rag_pipeline.py --mode content
    python scripts/run_rag_pipeline.py --mode content --checkpoint-test-file "rag_sync_testcases_content_20261219_051309.jsonl"
    python scripts/run_rag_pipeline.py --mode scenario
    python scripts/run_rag_pipeline.py --input "Câu hỏi..." --mode scenario
"""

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

load_dotenv(BACKEND_DIR / ".env")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from src.api.api_schemas import ConfigData
from src.common.container import build_services
from src.utils.file_util import FileUtil

DEFAULT_INPUTS = [
    "Điều 1 theo Hiến pháp nước Cộng hòa xã hội chủ nghĩa Việt Nam năm 2013 quy định gì?",
    # "Điều 522 của Bộ luật Dân sự 2015 quy định về vấn đề gì?",
    "Nam và nam được phép kết hôn với nhau không?",
]
DEFAULT_OUTPUT_DIR = BACKEND_DIR / "scripts" / "test_script_result" / "rag_sync"


def load_test_cases() -> list[dict]:
    """Load test cases from JSON files.

    Returns:
        [dict]: List of test cases with keys: source, question, gold_context, gold_answer.
    """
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


TESTCASE_RESULTS_DIR = BACKEND_DIR / "scripts" / "test_script_result" / "test_cases"
# keys: source, question, gold_context, gold_answer, result, run_id, mode, citations, relevant_laws, relevant_documents, usage
EVAL_TIME = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def parse_args() -> argparse.Namespace:
    """Đọc tham số dòng lệnh cho pipeline RAG sync.

    Returns:
        argparse.Namespace: Tham số đã parse.
    """
    parser = argparse.ArgumentParser(
        description="Chạy pipeline RAG đồng bộ cho scripts/eval."
    )
    parser.add_argument(
        "--input",
        action="append",
        dest="inputs",
        help="Câu hỏi đầu vào; truyền nhiều lần để chạy nhiều câu.",
    )
    parser.add_argument(
        "--mode",
        choices=["content", "scenario"],
        default="content",
        help="Chế độ chạy pipeline (mặc định: content).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Thư mục lưu kết quả JSON.",
    )

    # checkpoint file cũ đang test
    parser.add_argument(
        "--checkpoint-test-file",
        type=str,
        default=None,
        help="Đường dẫn tới file checkpoint JSONL cũ để test lại.",
    )

    return parser.parse_args()


def load_config() -> ConfigData:
    """Đọc và validate cấu hình từ `config/config.json`.

    Returns:
        ConfigData: Cấu hình đã validate.
    """
    config_path = BACKEND_DIR / "config" / "config.json"
    config_dict = FileUtil.load_json_file(file_path=config_path)
    return ConfigData.model_validate(config_dict)


def print_result(result: dict, index: int) -> None:
    """In tóm tắt kết quả một lần chạy RAG.

    Args:
        result: Kết quả trả về từ pipeline sync.
        index: Thứ tự câu hỏi trong lần chạy.
    """
    summary = {
        "index": index,
        "run_id": result.get("run_id"),
        "mode": result.get("mode"),
        "input": result.get("input"),
        "answer": result.get("answer"),
        "citation_count": len(result.get("citations", [])),
        "relevant_law_count": len(result.get("relevant_laws", [])),
        "relevant_document_count": len(result.get("relevant_documents", [])),
        "usage": result.get("usage", {}),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def main_v1() -> None:
    """Chạy pipeline RAG sync cho các input được chọn."""
    args = parse_args()
    inputs = args.inputs or DEFAULT_INPUTS
    config_data = load_config()
    services = build_services(config_data=config_data)

    try:
        for index, query_text in enumerate(inputs):
            print("=" * 100)
            print(f"CÂU HỎI {index + 1}/{len(inputs)}: {query_text}")
            print(f"MODE: {args.mode}")

            result = services.legal_rag_service.run_pipeline_sync(
                input=query_text,
                mode=args.mode,
                config_data=config_data,
            )

            output_path = FileUtil.save_json_object(
                data=result,
                dir=args.output_dir,
                file_name=f"rag_sync_{args.mode}_{index}_{EVAL_TIME}.json",
            )

            print_result(result=result, index=index)

            print(f"Đã lưu: {output_path}")
    finally:
        services.close()


def main() -> None:
    """Chạy pipeline RAG sync cho các input được chọn."""
    args = parse_args()
    # inputs = args.inputs or DEFAULT_INPUTS
    test_cases = load_test_cases()
    config_data = load_config()
    services = build_services(config_data=config_data)

    # keys: source, question, gold_context, gold_answer, result, run_id, mode, citations, relevant_laws, relevant_documents, usage
    testcase_results = []

    test_cases_checkpoint_file = "test_cases_checkpoint.jsonl"

    # load checkpoint đã test
    if args.checkpoint_test_file:
        test_cases_checkpoint_file = args.checkpoint_test_file
        try:
            checkpoint_data = FileUtil.load_jsonl_file(
                file_path=TESTCASE_RESULTS_DIR / test_cases_checkpoint_file
            )
            testcase_results.extend(checkpoint_data)
            print(
                f"Đã load {len(checkpoint_data)} test cases từ checkpoint: {test_cases_checkpoint_file}"
            )
        except Exception as e:
            print(
                f"Error loading checkpoint test file {test_cases_checkpoint_file}: {e}"
            )
        finally:
            print(
                f"Tổng số test cases sau khi load checkpoint: {len(testcase_results)}"
            )
            print("=" * 100)

    try:
        print("=" * 100)
        print(f"Tổng số test cases: {len(test_cases)}")
        print(f"MODE: {args.mode}")
        for index, test_case in enumerate(test_cases):
            print("=" * 100)

            # nếu index < len(testcase_results), nghĩa là đã có kết quả từ checkpoint, bỏ qua test case này
            if index < len(testcase_results):
                print(
                    f"Đã có kết quả từ checkpoint, bỏ qua test case {index + 1}/{len(test_cases)}"
                )
                continue

            source = test_case["source"]
            question = test_case["question"]
            gold_context = test_case["gold_context"]
            gold_answer = test_case["gold_answer"]

            print(f"CÂU HỎI {index + 1}/{len(test_cases)}: {question}")
            print(f"SOURCE: {source}")
            print(f"GOLD CONTEXT: {gold_context}")
            print(f"GOLD ANSWER: {gold_answer}")

            result = services.legal_rag_service.run_pipeline_sync(
                input=question,
                mode=args.mode,
                config_data=config_data,
            )

            print_result(result=result, index=index)

            testcase_result = {
                "source": source,
                "question": question,
                "gold_context": gold_context,
                "gold_answer": gold_answer,
                "result": result.get("answer"),
                "run_id": result.get("run_id"),
                "mode": result.get("mode"),
                "citations": result.get("citations", []),
                "relevant_laws": result.get("relevant_laws", []),
                "relevant_documents": result.get("relevant_documents", []),
                "usage": result.get("usage", {}),
            }

            testcase_results.append(testcase_result)

            # lưu jsonl
            FileUtil.save_jsonl_file(
                data=testcase_results,
                dir=TESTCASE_RESULTS_DIR,
                file_name=test_cases_checkpoint_file,
            )

    finally:
        print("Đã lưu kết quả test cases.")
        FileUtil.save_json_object(
            data=testcase_results,
            dir=TESTCASE_RESULTS_DIR,
            file_name=f"test_cases_result_{args.mode}_{EVAL_TIME}.json",
        )
        services.close()


if __name__ == "__main__":
    main()
