"""Chạy eval/cases.json ở 2 mode và ghi kết quả vào eval/cases_answered.json.

python scripts/eval_cases_v2.py `
  --input eval/cases.json `
  --output eval/cases_answered.json
"""

import argparse
import json
import sys
from pathlib import Path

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

EVAL_DIR = BACKEND_DIR / "eval"
INPUT_FILE = "cases.json"
OUTPUT_FILE = "cases_answered.json"
RUNS_DIR = BACKEND_DIR / "src" / "rag" / "rag_runs"

MODE_FIELDS = (
    ("with_verification", "scenario"),
    ("without_verification", "content"),
)


def parse_args() -> argparse.Namespace:
    """Đọc tham số dòng lệnh."""
    parser = argparse.ArgumentParser(description="Chạy eval cases ở 2 mode.")
    parser.add_argument(
        "--input",
        type=Path,
        default=EVAL_DIR / INPUT_FILE,
        help="Đường dẫn file cases.json",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=EVAL_DIR / OUTPUT_FILE,
        help="Đường dẫn file kết quả",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Chạy lại cả câu đã có kết quả",
    )
    parser.add_argument(
        "--retrieval-top-k",
        type=int,
        default=5,
        help="Override retrieval_top_k khi eval",
    )
    return parser.parse_args()


def load_config(retrieval_top_k: int) -> ConfigData:
    """Load config và override top_k cho eval."""
    config_path = BACKEND_DIR / "config" / "config.json"
    config_dict = FileUtil.load_json_file(file_path=config_path)
    config_data = ConfigData.model_validate(config_dict)
    config_data.retrieval_top_k = retrieval_top_k
    config_data.qa_retrieval_top_k = retrieval_top_k
    return config_data


def flatten_questions(value: object) -> list[dict]:
    """Chuẩn hóa dataset/datasets lồng nhau thành list câu hỏi."""
    if not isinstance(value, list):
        return []

    result: list[dict] = []
    for item in value:
        if isinstance(item, list):
            result.extend(flatten_questions(item))
        elif isinstance(item, dict):
            result.append(item)
    return result


def normalize_cases(raw_cases: list[dict]) -> list[dict]:
    """Chuẩn hóa mọi case về key dataset dạng list phẳng."""
    normalized: list[dict] = []

    for case in raw_cases:
        questions = flatten_questions(case.get("dataset", case.get("datasets", [])))
        new_case = {
            key: value
            for key, value in case.items()
            if key not in ("dataset", "datasets")
        }
        new_case["dataset"] = questions
        normalized.append(new_case)

    return normalized


def load_run_record(run_id: str) -> dict:
    """Đọc record run để lấy verification/fact extraction."""
    run_path = RUNS_DIR / f"{run_id}.json"
    if not run_path.exists():
        raise FileNotFoundError(f"Không thấy run record: {run_path}")
    return FileUtil.load_json_file(file_path=run_path)


def build_verification(record: dict) -> dict:
    """Rút gọn verification từ run record."""
    fact_extraction = record.get("fact_extraction") or {}
    verification = record.get("verification") or {}

    return {
        "extraction_status": record.get("extraction_status"),
        "extraction_error": record.get("extraction_error"),
        "facts": fact_extraction.get("facts", {}),
        "missing_facts": fact_extraction.get("missing_facts", []),
        "evidence": fact_extraction.get("evidence", {}),
        "results": verification.get("results", []),
        "verified_results": verification.get("verified_results", []),
    }


def save_cases(cases: list[dict], output_path: Path) -> None:
    """Ghi danh sách case ra JSON."""
    FileUtil.save_json_file(
        data=cases,
        dir=output_path.parent,
        file_name=output_path.name,
    )


def main() -> int:
    """Chạy toàn bộ case ở 2 mode và ghi kết quả."""
    args = parse_args()
    raw_cases = FileUtil.load_json_file(file_path=args.input)
    cases = normalize_cases(raw_cases)

    config_data = load_config(retrieval_top_k=args.retrieval_top_k)
    services = build_services(config_data=config_data)

    # Lưu file kết quả ban đầu để có cấu trúc chuẩn
    save_cases(cases=cases, output_path=args.output)

    try:
        for case in cases:
            for question in case["dataset"]:
                question_id = question.get("id", "")
                question_text = str(question.get("question") or "").strip()

                if not question_text:
                    print(f"Bỏ qua {question_id}: question rỗng")
                    continue

                for field_name, mode in MODE_FIELDS:
                    if not args.force and question.get(field_name):
                        print(f"Bỏ qua {question_id} - {field_name}: đã có")
                        continue

                    print(f"Đang chạy {question_id} [{mode}]...")
                    result = services.legal_rag_service.run_pipeline_sync(
                        input=question_text,
                        config_data=config_data,
                        mode=mode,
                    )

                    block = {
                        "mode": mode,
                        "answer": result.get("answer", ""),
                        "relevant_laws": result.get("citations", []),
                    }

                    if mode == "scenario":
                        record = load_run_record(run_id=result["run_id"])
                        block["verification"] = build_verification(record=record)
                    else:
                        block["verification"] = None

                    question[field_name] = block
                    save_cases(cases=cases, output_path=args.output)

        print(f"Hoàn tất. Kết quả: {args.output}")
        return 0
    finally:
        services.close()


if __name__ == "__main__":
    raise SystemExit(main())
