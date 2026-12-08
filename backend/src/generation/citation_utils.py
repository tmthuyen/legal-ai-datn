"""Tiện ích parse và chuẩn hóa citation dạng ``[n]``.

Module này cung cấp các hàm dùng chung cho post-processor và validator để
trích xuất, kiểm tra cú pháp và rewrite citation trong answer.
"""

import re

CITATION_PATTERN = re.compile(r"\[(\d+)\]")
BRACKET_PATTERN = re.compile(r"\[([^\[\]]*)\]")
GROUPED_CITATION_PATTERN = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)+)\]")


def normalize_citation_syntax(answer: str) -> str:
    """Chuẩn hóa citation gộp dạng ``[1, 2]`` thành ``[1][2]``.

    Args:
        answer: Nội dung answer gốc.

    Returns:
        str: Answer đã chuẩn hóa citation gộp.
    """

    def replace(match: re.Match[str]) -> str:
        ids = re.split(r"\s*[,;]\s*", match.group(1))
        return "".join(f"[{value}]" for value in ids)

    return GROUPED_CITATION_PATTERN.sub(replace, answer)


def validate_citation_syntax(answer: str) -> list[str]:
    """Kiểm tra answer chỉ dùng citation đơn dạng ``[n]``.

    Args:
        answer: Nội dung answer cần kiểm tra.

    Returns:
        list[str]: Danh sách lỗi cú pháp citation.
    """
    errors: list[str] = []
    for inner in BRACKET_PATTERN.findall(answer):
        stripped = inner.strip()
        if not stripped:
            continue
        if re.fullmatch(r"\d+", stripped):
            continue
        if re.search(r"\d", stripped):
            errors.append(f"citation không hợp lệ: [{inner}]")
    return errors


def extract_citation_ids(answer: str) -> list[int]:
    """Trích citation ID theo thứ tự xuất hiện lần đầu trong answer.

    Args:
        answer: Nội dung answer.

    Returns:
        list[int]: Danh sách citation ID duy nhất theo thứ tự xuất hiện.
    """
    ordered: list[int] = []
    seen: set[int] = set()
    for match in CITATION_PATTERN.finditer(answer):
        value = int(match.group(1))
        if value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    return ordered


def extract_all_citation_ids(answer: str) -> list[int]:
    """Trích toàn bộ citation ID trong answer, giữ cả lần lặp.

    Args:
        answer: Nội dung answer.

    Returns:
        list[int]: Danh sách citation ID theo thứ tự xuất hiện.
    """
    return [int(match.group(1)) for match in CITATION_PATTERN.finditer(answer)]


def rewrite_citations(answer: str, id_map: dict[int, int]) -> str:
    """Rewrite citation trong một lượt bằng callback mapping.

    Args:
        answer: Nội dung answer gốc.
        id_map: Mapping candidate_id/citation_id cũ sang ID mới.

    Returns:
        str: Answer đã rewrite citation.
    """

    def replace(match: re.Match[str]) -> str:
        value = int(match.group(1))
        return f"[{id_map[value]}]"

    return CITATION_PATTERN.sub(replace, answer)
