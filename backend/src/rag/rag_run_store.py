"""Lưu kết quả chạy RAG ra file JSON trong thư mục ``rag_runs``."""

from datetime import datetime
from pathlib import Path
from uuid import uuid4

from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

logger = setup_logger("rag_run_store", "rag_run_store.log")


class RAGRunStore:
    """Ghi kết quả một lần chạy RAG thành file JSON riêng."""

    def __init__(self, output_dir: Path | None = None) -> None:
        """Khởi tạo store và chọn thư mục lưu kết quả.

        Args:
            output_dir: Thư mục lưu file JSON. Mặc định là ``src/rag/rag_runs``.
        """
        self.output_dir = output_dir or Path(__file__).resolve().parent / "rag_runs"

    @staticmethod
    def create_run_id() -> str:
        """Tạo mã run dạng ``YYYYMMDD_HHMMSS_<8 ký tự>``.

        Returns:
            str: Mã run dùng làm tên file.
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"{timestamp}_{uuid4().hex[:8]}"

    def save(self, record: dict, run_id: str | None = None) -> Path | None:
        """Lưu một record RAG ra file JSON.

        Args:
            record: Dữ liệu kết quả RAG.
            run_id: Mã run. Nếu bỏ trống sẽ tự sinh.

        Returns:
            Path | None: Đường dẫn file đã lưu, hoặc ``None`` nếu ghi lỗi.
        """
        run_id = run_id or self.create_run_id()
        payload = {
            **record,
            "run_id": run_id,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        file_name = f"{run_id}.json"

        try:
            file_path = FileUtil.save_json_object(
                data=payload,
                dir=self.output_dir,
                file_name=file_name,
            )
            logger.info(f"Đã lưu kết quả RAG: {file_path}")
            return file_path
        except Exception as error:
            logger.error(f"Không ghi được kết quả RAG {run_id}: {error}")
            return None
