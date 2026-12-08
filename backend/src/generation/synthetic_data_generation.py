"""Facade cho pipeline sinh synthetic legal QA.

Module này cung cấp entrypoint mỏng để script gọi service sinh và validate QA.
"""

from pathlib import Path
from typing import Optional

from src.generation.service import SyntheticQAGenerationService


def run_pilot(
    article_ids: Optional[list[str]] = None,
    min_per_article: int = 5,
    max_per_article: int = 10,
    qa_types: Optional[list[str]] = None,
    output_dir: Optional[Path] = None,
    include_pending_review: bool = True,
    enable_judge: Optional[bool] = None,
) -> dict[str, object]:
    """Chạy pilot sinh synthetic QA.

    Args:
        article_ids: Danh sách Article ID.
        min_per_article: Số QA tối thiểu mỗi loại mỗi Article.
        max_per_article: Số QA tối đa mỗi loại mỗi Article.
        qa_types: Danh sách loại QA.
        output_dir: Thư mục output.
        include_pending_review: Có dùng rule PENDING_REVIEW hay không.
        enable_judge: Bật/tắt LLM judge. None nghĩa là dùng cấu hình.

    Returns:
        dict[str, object]: Thống kê kết quả sinh.
    """
    service = SyntheticQAGenerationService()
    return service.run_pilot(
        article_ids=article_ids,
        min_per_article=min_per_article,
        max_per_article=max_per_article,
        qa_types=qa_types,
        output_dir=output_dir,
        include_pending_review=include_pending_review,
        enable_judge=enable_judge,
    )


def run_all(
    min_per_article: int = 5,
    max_per_article: int = 10,
    qa_types: Optional[list[str]] = None,
    output_dir: Optional[Path] = None,
    include_pending_review: bool = True,
    enable_judge: Optional[bool] = None,
) -> dict[str, object]:
    """Chạy sinh synthetic QA cho toàn bộ Article.

    Args:
        min_per_article: Số QA tối thiểu mỗi loại mỗi Article.
        max_per_article: Số QA tối đa mỗi loại mỗi Article.
        qa_types: Danh sách loại QA.
        output_dir: Thư mục output.
        include_pending_review: Có dùng rule PENDING_REVIEW hay không.
        enable_judge: Bật/tắt LLM judge. None nghĩa là dùng cấu hình.

    Returns:
        dict[str, object]: Thống kê kết quả sinh.
    """
    service = SyntheticQAGenerationService()
    return service.run_all(
        min_per_article=min_per_article,
        max_per_article=max_per_article,
        qa_types=qa_types,
        output_dir=output_dir,
        include_pending_review=include_pending_review,
        enable_judge=enable_judge,
    )


def validate_dataset(
    input_dir: Path,
    output_report: Optional[Path] = None,
    include_pending_review: bool = True,
    enable_judge: bool = False,
) -> dict[str, object]:
    """Validate dataset synthetic QA đã sinh.

    Args:
        input_dir: Thư mục chứa dataset.
        output_report: Đường dẫn file report.
        include_pending_review: Có dùng rule PENDING_REVIEW khi build allowed nodes hay không.
        enable_judge: Có chạy LLM judge hay không.

    Returns:
        dict[str, object]: Báo cáo validate.
    """
    service = SyntheticQAGenerationService()
    return service.validate_dataset(
        input_dir=input_dir,
        output_report=output_report,
        include_pending_review=include_pending_review,
        enable_judge=enable_judge,
    )
