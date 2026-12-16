"""Chạy pipeline RAG đồng bộ cho scripts/eval.

Script là client mỏng: đọc config, khởi tạo service, gọi
`LegalRAGService.run_pipeline_sync` và lưu kết quả JSON.

Chạy (từ thư mục `backend/`):

    python scripts/run_rag_pipeline.py
    python scripts/run_rag_pipeline.py --mode content
    python scripts/run_rag_pipeline.py --mode scenario
    python scripts/run_rag_pipeline.py --input "Câu hỏi..." --mode scenario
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

DEFAULT_INPUTS = [
    "Điều 1 theo Hiến pháp nước Cộng hòa xã hội chủ nghĩa Việt Nam năm 2013 quy định gì?",
    "Điều 522 của Bộ luật Dân sự 2015 quy định về vấn đề gì?",
    "Nam và nam được phép kết hôn với nhau không?",
]

DEFAULT_OUTPUT_DIR = BACKEND_DIR / "scripts" / "test_script_result" / "rag_sync"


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


def main() -> None:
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
                file_name=f"rag_sync_{args.mode}_{index}.json",
            )
            print_result(result=result, index=index)
            print(f"Đã lưu: {output_path}")
    finally:
        services.close()


if __name__ == "__main__":
    main()
