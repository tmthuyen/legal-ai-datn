"""
test_retrieval.py
Script chạy thủ công pipeline Retrieval V1: Parse -> Validate -> Resolve -> Graph Retrieval.

Script chỉ là client mỏng: logic nghiệp vụ và wiring service nằm trong `src/`
(`src/common/container.py` + `src/retrieval/retrieval_service.py`).

Chạy (từ thư mục `backend/`):
    python scripts/test_retrieval.py
"""

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from src.api.api_schemas import ConfigData
from src.retrieval.retrieval_util import RetrievalUtil
from src.utils.file_util import FileUtil

BACKEND_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_DIR / ".env")

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from src.common.container import build_services

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

QUERY_INPUTS = [
    "Nội dung Điều 1 theo Hiến pháp nước Cộng hòa xã hội chủ nghĩa Việt Nam năm 2013 là gì?",
    "Điều 1 thuộc Chương I theo Hiến pháp nước Cộng hòa xã hội chủ nghĩa Việt Nam năm 2013 quy định gì?",
    # "Chương I của Hiến pháp nước Cộng hòa xã hội chủ nghĩa Việt Nam năm 2013 quy định về vấn đề gì?",
    "Điều 522 của Bộ luật Dân sự 2015 quy định về vấn đề gì?",
    "Nam và nam được phép kết hôn với nhau không?",
]


def main() -> None:
    """Khởi tạo service dùng chung và chạy pipeline V1 trên các câu hỏi mẫu."""
    import psutil

    process = psutil.Process(os.getpid())

    # config
    cfg_dict = FileUtil.load_json_file(file_path=BACKEND_DIR / "config" / "config.json")
    config_data: ConfigData = ConfigData.model_validate(cfg_dict)
    print(
        f"Loaded config: {json.dumps(config_data.model_dump(), ensure_ascii=False, indent=2)}"
    )

    # services
    services = build_services()

    try:
        print(f"RAM process: {process.memory_info().rss / 1024**3:.2f} GB")

        for query_text in QUERY_INPUTS:
            print("=" * 100)
            print(f"CÂU HỎI: {query_text}")
            result = services.retrieval_service.retrieve_mixed(
                query_text=query_text, top_k=5, config_data=config_data
            )

            FileUtil.save_json_file(
                data=result,
                dir=BACKEND_DIR / "scripts" / "test_script_result",
                file_name=f"test_retrieval_result_{QUERY_INPUTS.index(query_text)}.json",
            )

            formatted_relevant_laws = result.get("final_relevant_laws", [])
            formatted_relevant_documents = RetrievalUtil.format_relevant_documents(
                relevant_documents=result.get("relevant_documents", [])
            )

            output = json.dumps(
                {
                    "query": query_text,
                    "relevant_laws": formatted_relevant_laws,
                    "relevant_documents": formatted_relevant_documents,
                },
                ensure_ascii=False,
                indent=2,
            )
            print(f"KẾT QUẢ TRUY VẤN:\n{output}")

            print(f"RAM process: {process.memory_info().rss / 1024**3:.2f} GB")
            print()
    finally:
        services.close()


if __name__ == "__main__":
    main()
