"""Xây dựng message QA with verification từ kết quả kiểm chứng."""

from typing import Any

from src.rag.task_registry import TASK_REGISTRY, MessageBuilder, TaskId
from src.reasoning.rule_service import RuleService

FEW_SHOT_EXAMPLES = """Few-shot 1 – Đủ dữ kiện
QUESTION

Đông Nam và Mai Thị Ngọc thỏa thuận mua bán ô tô cũ. Cả hai có năng lực hành vi dân sự phù hợp, hoàn toàn tự nguyện, mục đích và nội dung giao dịch không vi phạm điều cấm của luật, không trái đạo đức xã hội. Giao dịch được lập thành văn bản giấy có chữ ký hai bên, không công chứng. Pháp luật không bắt buộc giao dịch này phải công chứng. Giao dịch có đáp ứng điều kiện có hiệu lực không?

ANSWER

Theo Khoản 1 Điều 117 Bộ luật Dân sự 2015, giao dịch dân sự có hiệu lực khi đáp ứng các điều kiện luật định.

Đối chiếu với tình huống:
- Về năng lực chủ thể: Hai bên có năng lực phù hợp với giao dịch theo Điểm a Khoản 1 Điều 117 [3].
- Về sự tự nguyện: Hai bên hoàn toàn tự nguyện theo Điểm b Khoản 1 Điều 117 [4].
- Về mục đích và nội dung: Giao dịch không vi phạm điều cấm của luật, không trái đạo đức xã hội theo Điểm c Khoản 1 Điều 117 [5].
Đối với hình thức, Khoản 2 Điều 117 quy định hình thức giao dịch là điều kiện có hiệu lực trong trường hợp luật có quy định. Kết quả kiểm chứng xác định điều kiện áp dụng quy định này không được thỏa mãn trong tình huống đã cho [6].

Vì vậy, giao dịch đáp ứng các điều kiện có hiệu lực được xem xét và kiểm chứng theo dữ kiện đã cung cấp.
Few-shot 2 – Thiếu dữ kiện
QUESTION

Lê Văn Hải ký hợp đồng chuyển nhượng quyền sử dụng đất với Trần Thị Thu. Hai bên có năng lực hành vi dân sự phù hợp, hoàn toàn tự nguyện, mục đích và nội dung hợp đồng không vi phạm điều cấm của luật, không trái đạo đức xã hội. Tuy nhiên, Hải chưa thanh toán đủ tiền đặt cọc đã thỏa thuận. Hợp đồng có đáp ứng điều kiện có hiệu lực không?

ANSWER

Theo Khoản 1 Điều 117 Bộ luật Dân sự 2015, giao dịch dân sự có hiệu lực khi đáp ứng các điều kiện luật định.

Đối chiếu với tình huống:
- Về năng lực chủ thể: Hai bên có năng lực phù hợp với giao dịch theo Điểm a Khoản 1 Điều 117 [3].
- Về sự tự nguyện: Hai bên hoàn toàn tự nguyện theo Điểm b Khoản 1 Điều 117 [4].
- Về mục đích và nội dung: Hợp đồng không vi phạm điều cấm của luật, không trái đạo đức xã hội theo Điểm c Khoản 1 Điều 117 [5].
Như vậy, các điều kiện tại Khoản 1 Điều 117 đã được xác định là đáp ứng.

Tuy nhiên, theo Khoản 2 Điều 117, hình thức giao dịch là điều kiện có hiệu lực trong trường hợp luật có quy định [1]. Hiện chưa đủ dữ kiện để xác định yêu cầu về hình thức áp dụng đối với hợp đồng này và việc hợp đồng đã đáp ứng yêu cầu đó hay chưa.

Đối với việc chưa thanh toán đủ tiền đặt cọc, chưa có đủ căn cứ pháp luật được cung cấp để xác định hệ quả của tình tiết này đối với hiệu lực hợp đồng.

Vì vậy, chưa đủ căn cứ để kết luận hợp đồng đã đáp ứng toàn bộ điều kiện có hiệu lực."""

_FEW_SHOT_HEADER = "VÍ DỤ MẪU VỀ CẤU TRÚC ANSWER:"
_TAIL_MARKER = "Dưới đây là QUESTION, LEGAL_CONTEXT, DỮ KIỆN ĐÃ KIỂM CHỨNG"


def normalize_facts_payload(facts: dict[str, Any]) -> dict[str, Any]:
    """Chuẩn hoá facts của row về payload dùng cho renderer.

    Args:
        facts: Facts dict dạng ``values/missing`` hoặc ``facts/missing_facts``.

    Returns:
        dict[str, Any]: Payload gồm facts, missing_facts và evidence.
    """
    values = facts.get("values")
    if not isinstance(values, dict):
        values = facts.get("facts") or {}
    missing = facts.get("missing")
    if not isinstance(missing, list):
        missing = facts.get("missing_facts") or []
    evidence = facts.get("evidence")
    if not isinstance(evidence, dict):
        evidence = {}
    return {
        "facts": values,
        "missing_facts": missing,
        "evidence": evidence,
    }


def format_legal_context(relevant_laws: list[dict[str, Any]]) -> str:
    """Tạo legal context có citation cho prompt answer.

    Args:
        relevant_laws: Danh sách law node.

    Returns:
        str: Legal context dạng text.
    """
    blocks: list[str] = []
    for index, law in enumerate(relevant_laws, start=1):
        citation_id = law.get("citation_id", index)
        citation = law.get("citation", "")
        content = law.get("content", "")
        blocks.append(f"[{citation_id}] {citation}\n{content}")
    return "\n\n".join(blocks)


def build_answer_messages(
    row: dict[str, Any],
    rule_service: RuleService,
) -> list[dict[str, str]]:
    """Tạo messages cho QA with verification từ kết quả kiểm chứng.

    Args:
        row: Row scenario gốc đã có facts và verification results.
        rule_service: RuleService dùng để chọn và render kết quả kiểm chứng.

    Returns:
        list[dict[str, str]]: Messages system + user; rỗng nếu không có
            kết quả của rule đã verify.
    """
    verification = row.get("verification") or {}
    selected_results = rule_service.select_answerable_results(
        results=verification.get("results") or [],
    )
    if not selected_results:
        return []

    facts = row.get("facts")
    facts_payload = normalize_facts_payload(facts if isinstance(facts, dict) else {})
    verified_facts = rule_service.render_verified_facts(facts=facts_payload)
    working_facts = verification.get("working_facts")
    if not isinstance(working_facts, dict):
        working_facts = facts_payload["facts"]
    rules = (row.get("rules") or {}).get("rule_bundle") or []
    rule_verification = rule_service.render_verification(
        results=selected_results,
        rules=rules,
        facts=facts_payload,
        working_facts=working_facts,
    )
    task_config = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION]
    messages = MessageBuilder.create_messages_qa_with_verification(
        task_config=task_config,
        input=row["question"],
        legal_context=format_legal_context(row.get("relevant_laws") or []),
        verified_facts=verified_facts,
        rule_verification=rule_verification,
    )
    if len(messages) >= 2:
        messages[1]["content"] = _inject_few_shot(user_content=messages[1]["content"])
    return messages


def _inject_few_shot(user_content: str) -> str:
    """Chèn few-shot vào user message ngay trước khối dữ liệu cuối.

    Args:
        user_content: User prompt đã fill từ MessageBuilder.

    Returns:
        str: User prompt đã chèn few-shot.
    """
    block = f"{_FEW_SHOT_HEADER}\n\n{FEW_SHOT_EXAMPLES}\n\n"
    marker_index = user_content.find(_TAIL_MARKER)
    if marker_index == -1:
        return f"{user_content}\n\n{block}".rstrip()
    return f"{user_content[:marker_index]}{block}{user_content[marker_index:]}"
