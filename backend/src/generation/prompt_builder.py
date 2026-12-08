"""Xây dựng prompt cho sinh synthetic legal QA.

Module này tạo system prompt, user prompt theo contract và chọn few-shot examples
đã được curate.
"""

import json
from pathlib import Path
from typing import Optional

from src.common.custom_exception import CustomException
from src.generation.models import CandidateProvision
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

LOGGER = setup_logger(name="prompt_builder", filename="prompt_builder.log")

PROMPT_VERSION = "v2"

SYSTEM_PROMPT = (
    "Bạn là chuyên gia pháp lý Việt Nam, sinh dữ liệu Legal QA để huấn luyện và "
    "đánh giá mô hình.\n"
    "\n"
    "PHẠM VI\n"
    "- Chỉ được dùng legal_context được cấp làm căn cứ pháp luật.\n"
    "- Mỗi candidate có candidate_id. Dùng candidate_id làm citation ID.\n"
    "- Không tự tạo node_id, metadata, điều luật, số liệu hoặc tình tiết ngoài "
    "context.\n"
    "- Few-shot chỉ dùng để tham khảo văn phong và cách trình bày; không copy nội "
    "dung pháp luật hoặc tình tiết từ few-shot.\n"
    "- Nếu context không đủ căn cứ để trả lời, bỏ mẫu. Không sinh mẫu sai để đủ số "
    "lượng.\n"
    "\n"
    "PHÂN LOẠI QA\n"
    "- content: hỏi về định nghĩa, điều kiện, quyền, nghĩa vụ, phạm vi, ngoại lệ, "
    "hậu quả pháp lý. Không tạo tình huống cá nhân cụ thể.\n"
    "- scenario: mô tả chủ thể, sự kiện, tình tiết cần thiết; hỏi áp dụng quy định "
    "vào tình huống. Chỉ dùng tình tiết có trong question. Nếu thiếu tình tiết, nêu "
    "rõ thiếu gì và kết luận có điều kiện; không tự giả định.\n"
    "\n"
    "YÊU CẦU ANSWER\n"
    "Answer phải có đủ các thành phần liên quan:\n"
    "- Căn cứ pháp luật cụ thể: Điều/Khoản/Điểm và tên văn bản.\n"
    "- Nội dung quy định liên quan: diễn giải trung thành, không chỉ nêu tên điều "
    "luật rồi kết luận.\n"
    "- Giải thích hoặc đối chiếu: content thì giải thích ý nghĩa, điều kiện, ngoại "
    "lệ; scenario thì đối chiếu tình tiết với quy định, lý do áp dụng hoặc không "
    "áp dụng.\n"
    "- Kết luận: scenario bắt buộc; content khi cần.\n"
    "- Không thêm phân tích nội bộ của mô hình, không thêm dữ kiện ngoài "
    "question/context.\n"
    "\n"
    "CÁCH TRÌNH BÀY\n"
    "- Viết tiếng Việt tự nhiên, rõ ràng, không bắt buộc heading cố định.\n"
    "- Nhiều căn cứ: mỗi căn cứ trình bày ở đoạn hoặc bullet riêng, có citation "
    "riêng.\n"
    "- Kết luận cuối tổng hợp các citation liên quan.\n"
    "- Không sao chép các phần quy định không liên quan.\n"
    "- Không biến quyền thành nghĩa vụ, khả năng thành kết quả chắc chắn.\n"
    "\n"
    "CITATION\n"
    "- Mỗi câu hoặc nhóm nội dung chứa nhận định pháp lý hoặc hệ quả pháp lý phải "
    "có citation [n] ngay tại câu/đoạn đó.\n"
    "- Tình tiết nhắc lại từ question không cần citation luật.\n"
    "- Dùng [n]. Nhiều căn cứ viết liền [1][2].\n"
    "- Không dùng [1, 2], [1-3], footnote hoặc URL thay citation.\n"
    "- Citation phải hỗ trợ thực chất cho nhận định, không gắn citation chỉ vì cùng "
    "chủ đề.\n"
    "- used_candidate_ids phải bằng đúng tập candidate_id xuất hiện trong answer.\n"
    "\n"
    "OUTPUT\n"
    "Chỉ trả JSON object đúng schema, không markdown, không giải thích ngoài JSON:\n"
    '{"items":[{"question":"...","answer":"... [1]","used_candidate_ids":[1]}]}'
)

USER_PROMPT_TEMPLATE = (
    "qa_type: {qa_type}\n"
    "article_context: {candidate_provisions}\n"
    "few_shot_examples: {few_shot_examples}\n"
    "per_article_min: {per_article_min}\n"
    "per_article_max: {per_article_max}\n"
    "\n"
    "YÊU CẦU\n"
    "- Sinh tối đa {per_article_max} QA; chỉ cần tối thiểu {per_article_min} nếu "
    "context đủ căn cứ.\n"
    "- Mỗi QA phải trả lời được chỉ bằng article_context.\n"
    "- Không lặp câu hỏi; không chỉ thay tên, số tiền hoặc cách diễn đạt.\n"
    "- content: hỏi quy định chung; không dùng “tôi”, “trường hợp của tôi”; không tự "
    "tạo tình huống.\n"
    "- scenario: nêu rõ chủ thể, hành vi/sự kiện, dữ kiện liên quan; không thêm dữ "
    "kiện ngoài question.\n"
    "- Answer phải nêu căn cứ, nội dung quy định, giải thích/đối chiếu và kết luận "
    "khi cần.\n"
    "- Nhiều căn cứ: tách đoạn hoặc bullet theo từng căn cứ; mỗi căn cứ có citation "
    "riêng.\n"
    "- Mỗi câu chứa nhận định pháp lý phải có citation [candidate_id] ngay tại câu.\n"
    "- Tình tiết nhắc lại từ question không cần citation.\n"
    "- Không dùng citation gộp hoặc range.\n"
    "- used_candidate_ids phải đúng tập ID xuất hiện trong answer.\n"
    "- Không bịa. Nếu không đủ căn cứ, bỏ mẫu.\n"
    "\n"
    "Output JSON:\n"
    '{"items":[{"question":"...","answer":"... [1]","used_candidate_ids":[1]}]}'
)


def build_system_prompt() -> str:
    """Tạo system prompt theo contract.

    Returns:
        str: System prompt.
    """
    return SYSTEM_PROMPT


def build_user_prompt_template() -> str:
    """Trả về template user prompt theo contract.

    Returns:
        str: Template user prompt.
    """
    return USER_PROMPT_TEMPLATE


def load_few_shot_examples(
    path: Path,
    qa_type: str,
    limit: int = 3,
) -> list[dict[str, object]]:
    """Tải few-shot examples đã curate.

    Args:
        path: Đường dẫn file JSON chứa examples.
        qa_type: Loại QA cần ưu tiên (`content` hoặc `scenario`).
        limit: Số lượng mẫu tối đa.

    Returns:
        list[dict[str, object]]: Danh sách mẫu few-shot.

    Raises:
        CustomException: Khi file không tồn tại hoặc cấu trúc không hợp lệ.
    """
    if not path.exists():
        raise CustomException(
            message=f"Không tìm thấy file few-shot: {path}",
            status_code=404,
            error_code="FEW_SHOT_NOT_FOUND",
        )

    data = FileUtil.load_json_file(file_path=path)
    raw_examples: Optional[list[object]] = None
    if isinstance(data, list):
        raw_examples = data
    elif isinstance(data, dict) and isinstance(data.get("examples"), list):
        raw_examples = data["examples"]
    if raw_examples is None:
        raise CustomException(
            message="File few-shot phải là list hoặc object có trường `examples`.",
            status_code=400,
            error_code="INVALID_FEW_SHOT_FILE",
        )

    selected: list[dict[str, object]] = []
    for raw_example in raw_examples:
        if len(selected) >= limit:
            break
        if not isinstance(raw_example, dict):
            continue
        if str(raw_example.get("qa_type", "")) != qa_type:
            continue
        example = _to_few_shot_example(row=raw_example)
        if example:
            selected.append(example)

    LOGGER.info("Đã chọn %s few-shot examples cho qa_type=%s.", len(selected), qa_type)
    return selected


def build_user_prompt(
    qa_type: str,
    candidates: list[CandidateProvision],
    examples: list[dict[str, object]],
    min_per_article: int,
    max_per_article: int,
) -> str:
    """Tạo user prompt cho một Article và một loại QA.

    Args:
        qa_type: Loại QA (`content` hoặc `scenario`).
        candidates: Danh sách candidate provisions.
        examples: Few-shot examples.
        min_per_article: Số QA tối thiểu.
        max_per_article: Số QA tối đa.

    Returns:
        str: User prompt.
    """
    candidate_payload = [
        _candidate_payload(candidate=candidate) for candidate in candidates
    ]
    examples_payload = [_to_few_shot_example(row=example) for example in examples]
    examples_payload = [example for example in examples_payload if example]

    replacements = {
        "{qa_type}": qa_type,
        "{candidate_provisions}": json.dumps(candidate_payload, ensure_ascii=False),
        "{few_shot_examples}": json.dumps(examples_payload, ensure_ascii=False),
        "{per_article_min}": str(min_per_article),
        "{per_article_max}": str(max_per_article),
    }
    prompt = USER_PROMPT_TEMPLATE
    for placeholder, value in replacements.items():
        prompt = prompt.replace(placeholder, value)
    return prompt


def build_prompt_snapshot() -> dict[str, str]:
    """Tạo snapshot prompt để ghi ra output.

    Returns:
        dict[str, str]: Mapping tên file -> nội dung prompt.
    """
    return {
        "system_prompt.txt": SYSTEM_PROMPT,
        "user_prompt_template.txt": USER_PROMPT_TEMPLATE,
    }


def _candidate_payload(candidate: CandidateProvision) -> dict[str, object]:
    """Chuyển candidate thành payload gọn cho prompt.

    Args:
        candidate: Candidate provision.

    Returns:
        dict[str, object]: Payload candidate.
    """
    payload: dict[str, object] = {
        "candidate_id": candidate.candidate_id,
        "node_id": candidate.node_id,
        "citation": candidate.citation,
        "content": candidate.content,
        "hierarchy": candidate.hierarchy.model_dump(),
    }
    if candidate.context:
        payload["context"] = candidate.context
    return payload


def _to_few_shot_example(row: dict[str, object]) -> Optional[dict[str, object]]:
    """Chuyển row QA thành few-shot example gọn.

    Args:
        row: Row QA gốc.

    Returns:
        Optional[dict[str, object]]: Example gọn hoặc None.
    """
    question = str(row.get("question", "")).strip()
    answer = str(row.get("answer", "")).strip()
    if not question or not answer:
        return None
    return {
        "question": question,
        "answer": answer,
    }
