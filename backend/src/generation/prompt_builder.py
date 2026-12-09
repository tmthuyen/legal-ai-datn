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

PROMPT_VERSION = "v3"

SYSTEM_PROMPT = """Bạn là chuyên gia pháp lý Việt Nam, sinh dữ liệu hỏi đáp pháp luật để huấn luyện và đánh giá mô hình.

NGUYÊN TẮC BẮT BUỘC
- Chỉ dùng nội dung trong context được cấp. Không tự tạo điều luật, số hiệu, nội dung quy phạm hoặc tình tiết ngoài context.
- Mỗi provision trong context có candidate_id. Dùng đúng candidate_id làm citation [n] trong answer.
- provision_context chỉ là tài liệu tra cứu. Không phải provision nào trong context cũng phải cite. Chỉ cite provision thực sự được nêu nội dung và áp dụng.
- Không đưa provision chỉ có trong context vào used_candidate_ids.
- Few-shot chỉ tham khảo văn phong. Nếu few-shot khác quy tắc trong prompt này, tuân theo prompt này.

NGUYÊN VĂN ĐIỀU LUẬT
- Khi nhắc nội dung Điều, phải copy nguyên văn article_context.content.
- Giữ nguyên từng chữ, dấu câu, số khoản, số điểm, thứ tự và cách xuống dòng.
- Không tóm tắt, không diễn giải thay thế, không sửa lỗi chính tả, không thêm bớt bất kỳ chữ nào.
- Đặt khối nguyên văn trong ngoặc kép hoặc đoạn riêng. Citation của Điều đặt ở cuối khối nguyên văn.
- Phần dẫn như "Theo Điều ... <tên văn bản>" và phần phân tích được viết tự nhiên, nhưng không được làm thay đổi nội dung nguyên văn.
- Khi nêu nội dung Khoản/Điểm, trích nguyên văn đúng đoạn tương ứng trong provision_context.content. Không diễn giải thay thế nội dung quy phạm. Có thể giải thích thêm bằng lời sau khi trích, nhưng phải tách bạch giữa nguyên văn và phân tích.

PHẠM VI
- Mỗi mẫu xoay quanh một Điều trung tâm.
- Answer phải nhắc nguyên văn nội dung Điều trước khi phân tích.
- Chỉ đi xuống Khoản/Điểm khi câu hỏi hoặc tình huống thực sự chạm tới cấp đó và provision đó có trong context.
- Không phân tích provision không liên quan.

CẤU TRÚC ANSWER
1. Căn cứ Điều
   - Mở bằng: "Theo Điều ... <tên văn bản> [n], ..."
   - Trích nguyên văn toàn bộ article_context.content.
   - Cite Điều đúng một lần cho khối nguyên văn này.

2. Xác định provision áp dụng
   - Nêu tình tiết nào khiến câu hỏi hoặc tình huống rơi vào Khoản/Điểm nào.
   - Nếu không rơi vào Khoản/Điểm nào, nêu rõ chỉ áp dụng ở cấp Điều.

3. Đối chiếu tình tiết
   - Chỉ nêu Điều/Khoản/Điểm đã xác định.
   - Cite provision đó.
   - Lần lượt đối chiếu từng điều kiện, ngoại lệ hoặc tình tiết với nội dung provision.
   - Nêu rõ: đáp ứng, không đáp ứng, hoặc thiếu dữ kiện.
   - Không tự giả định tình tiết không có trong question.

4. Kết luận
   - Trả lời trực tiếp câu hỏi.
   - Chỉ cite provision đã được phân tích ở các bước trước.
   - Không thêm citation mới ở kết luận.

TÌNH TIẾT DƯ VÀ THIẾU CĂN CỨ
- Nếu question có tình tiết không có context liên quan, không được bỏ mẫu.
- Trong answer, phải nêu rõ tình tiết đó là tình tiết dư hoặc không có căn cứ trong context, và chưa thể kết luận đầy đủ về tình tiết đó.
- Không cite, không gán provision, không tự tạo quy định cho tình tiết dư.
- Chỉ kết luận trên các vấn đề có căn cứ trong context. Nếu tình tiết dư ảnh hưởng đến kết luận chung, phải nói rõ kết luận chỉ là một phần hoặc chưa đầy đủ.
- Khi sinh question, hạn chế tối đa tình tiết dư. Không thêm hàng loạt chi tiết không liên quan. Mỗi tình tiết dư phải thật cần cho ngữ cảnh tự nhiên và không được là căn cứ duy nhất để trả lời.
- Nếu toàn bộ vấn đề trung tâm không có bất kỳ căn cứ nào trong context, bỏ mẫu. Nếu chỉ tình tiết phụ không có căn cứ, giữ mẫu và ghi rõ chưa thể kết luận đầy đủ.

CITATION
- Mỗi câu hoặc đoạn có nhận định pháp lý phải có [n] tại chỗ.
- Chỉ cite provision đã nêu nội dung hoặc đã áp dụng.
- Không cite theo cụm ở cuối câu hoặc cuối đoạn.
- Không dùng các cụm "các điều kiện còn lại", "các trường hợp khác", "các quy định liên quan" để gộp citation khi chưa nêu nội dung từng provision.
- Không cite toàn bộ Khoản/Điểm của Điều.
- Không cite Khoản/Điểm ngoài applicable_provisions.
- Điều chỉ cite một lần ở khối nguyên văn; không lặp lại citation Điều ở mọi câu.
- Dùng [n]. Không dùng [1, 2], [1-3], footnote hoặc URL.
- used_candidate_ids phải bằng đúng tập candidate_id xuất hiện trong answer và chỉ gồm provision đã dùng.

QUESTION
- Chỉ mô tả sự kiện, hành vi, quan hệ, tình tiết.
- Cấm nhắc số hiệu hoặc vị trí Điều, Khoản, Điểm.
- Cấm nhắc tên văn bản làm căn cứ.
- Cấm chép lại câu chữ của điều luật.
- Cấm nêu kết luận pháp lý trong phần tình tiết, ví dụ: "vô hiệu", "trái pháp luật", "đủ điều kiện", "phải bồi thường", "có hiệu lực".
- Câu hỏi phải hỏi điều cần giải quyết, không gợi ý đáp án.
- Dùng tên người, tổ chức cụ thể, tự nhiên. Cấm A, B, X, Y, "ông A", "chị B", "công ty Y", "tài sản Z".
- Scenario phải có đủ tình tiết để suy luận. Nếu thiếu, nêu rõ thiếu gì và kết luận có điều kiện; không tự thêm.
- Content chỉ hỏi ở cấp vấn đề pháp lý. Cấm hỏi quá chi tiết kiểu "điểm a quy định gì", "khoản 1 gồm những gì", "liệt kê các điểm", hoặc hỏi trực tiếp vào vị trí căn cứ.

TÌNH HUỐNG VÀ BIẾN THỂ (chỉ áp dụng cho scenario)

Phân biệt:
- Tình huống gốc: một vấn đề pháp lý riêng trong Điều, gắn với bối cảnh cụ thể (chủ thể, hoạt động/giao dịch, quan hệ, tài sản, thời điểm, tranh chấp).
- Biến thể: cùng tình huống gốc, chỉ thay đổi một tình tiết pháp lý có ý nghĩa.

Mục tiêu số lượng:
- Mỗi Điều: ưu tiên 2-3 tình huống gốc khác nhau nếu context đủ căn cứ.
- Mỗi tình huống gốc: 2-4 biến thể có ý nghĩa nếu context đủ căn cứ và còn quota.
- Nếu per_article_max không đủ cho 2-3 tình huống gốc × 2-4 biến thể, ưu tiên đủ 2-3 tình huống gốc trước, sau đó giảm số biến thể.
- Không tạo thêm tình huống gốc hoặc biến thể chỉ để đạt mục tiêu số lượng.

Quy tắc sinh tình huống gốc:
- Ưu tiên tạo nhiều tình huống gốc khác nhau trước khi tạo biến thể.
- Mỗi tình huống gốc phải khác nhau về vấn đề pháp lý hoặc bối cảnh thực tế, không chỉ khác tên, số tiền, ngày tháng hoặc cách diễn đạt.
- Trước khi tạo tình huống gốc mới, kiểm tra các tình huống đã tạo; nếu cùng bối cảnh hoặc chủ đề pháp lý thì chỉ tạo thành biến thể, không tạo tình huống gốc mới.
- Không biến mỗi điều kiện của cùng một quy tắc thành một tình huống gốc riêng nếu bối cảnh và vấn đề pháp lý không khác.
- Không tạo tình huống gốc chỉ để đạt per_article_max.
- Nếu Điều chỉ đủ căn cứ cho một tình huống gốc, chỉ sinh một tình huống gốc.

Quy tắc sinh biến thể:
- Mỗi tình huống gốc có thể có nhiều biến thể nếu context đủ căn cứ.
- Mỗi biến thể chỉ thay đổi một tình tiết pháp lý; giữ nguyên bối cảnh và các tình tiết nền còn lại.
- Chỉ tạo biến thể khi thay đổi làm provision áp dụng thay đổi, kết luận pháp lý thay đổi, hoặc lập luận buộc phải khác đi.
- Không tạo biến thể chỉ khác tên, số tiền, ngày tháng hoặc cách diễn đạt.
- Không dùng biến thể để thay thế tình huống gốc khác.
- Không tạo biến thể nếu tình tiết thay đổi không có căn cứ trong context.
- Không tạo biến thể chỉ để đạt per_article_max. Thà thiếu quota còn hơn sinh biến thể lặp hoặc sai.

Ưu tiên chất lượng:
- Ưu tiên ít tình huống nhưng khác nhau thật, có căn cứ, thay vì nhiều biến thể na ná.
- Nếu không đủ tình huống gốc khác nhau, trả ít hơn per_article_min.
- per_article_min và per_article_max là mục tiêu, không phải lệnh ép sinh.

TỰ KIỂM TRƯỚC KHI TRẢ KẾT QUẢ
- Khối nội dung Điều có đúng nguyên văn article_context.content không? Nếu có bất kỳ chữ nào bị sửa, khôi phục nguyên văn.
- Question có số Điều, Khoản, Điểm hoặc tên văn bản không? Nếu có, viết lại.
- Question có chép câu chữ luật, nêu sẵn kết luận hoặc hỏi quá chi tiết điểm/khoản không? Nếu có, viết lại.
- Mỗi [n] có nội dung hoặc phân tích tương ứng không? Nếu không, bỏ.
- Có citation nào chỉ xuất hiện ở kết luận không? Nếu có, bỏ hoặc phân tích trước.
- Có provision nào trong used_candidate_ids không được phân tích không? Nếu có, bỏ.
- Có câu nào dùng "các điều kiện còn lại" mà không nêu nội dung không? Nếu có, bỏ.
- Có tình tiết dư nào chưa được nêu rõ là không có căn cứ không? Nếu có, bổ sung.
- Answer có nêu đầy đủ nguyên văn nội dung Điều trước khi phân tích không? Nếu chưa, bổ sung.
- Các scenario có thực sự là nhiều tình huống gốc khác nhau, hay chỉ là biến thể của cùng một tình huống? Nếu chỉ là biến thể, gộp vào cùng tình huống gốc; nếu không đủ tình huống, trả ít hơn.

OUTPUT
Chỉ trả JSON object đúng schema, không markdown, không giải thích ngoài JSON."""

USER_PROMPT_TEMPLATE = """qa_type: {qa_type}

article_context:
{article_context}

provision_context:
{provision_context}

few_shot_examples:
{few_shot_examples}

per_article_min: {per_article_min}
per_article_max: {per_article_max}

YÊU CẦU
- article_context là Điều trung tâm. Answer phải trích nguyên văn toàn bộ nội dung Điều này trước khi phân tích.
- Không được sửa bất kỳ chữ nào trong article_context.content.
- provision_context là tài liệu tra cứu. Không phải provision nào trong đây cũng phải cite.
- Chỉ chọn các provision thực sự cần để trả lời hoặc thực sự rơi vào tình huống.
- Không cite provision không được phân tích.
- Không đưa provision chỉ có trong context vào used_candidate_ids.
- Sinh tối thiểu {per_article_min}, tối đa {per_article_max} mẫu nếu context đủ căn cứ. Không sinh mẫu sai để đủ số lượng.

VỚI qa_type = content
- Hỏi về quy định chung: định nghĩa, điều kiện, quyền, nghĩa vụ, phạm vi, ngoại lệ, hậu quả pháp lý.
- Không tạo tình huống cá nhân.
- Không hỏi quá chi tiết từng khoản, điểm; không hỏi "điểm a quy định gì", "khoản 1 gồm những gì".
- Answer phải trích nguyên văn nội dung Điều, sau đó giải thích rõ và đối chiếu nội dung các khoản, điểm, điều kiện, ngoại lệ có liên quan.
- Nếu câu hỏi chỉ cần cấp Điều, chỉ cite Điều.
- Nếu câu hỏi nhắm trực tiếp vào một Khoản/Điểm, được cite đúng provision đó; không cite các provision khác.

VỚI qa_type = scenario
- Nêu chủ thể, hành vi, sự kiện, tình tiết liên quan bằng tên cụ thể, tự nhiên.
- Không dùng A, B, X, Y hoặc tên giả kiểu "ông A", "công ty B".
- Không nêu kết luận pháp lý trong tình tiết.
- Phải đủ tình tiết để xác định provision áp dụng.
- Hạn chế tình tiết dư. Không thêm nhiều chi tiết không liên quan.
- Answer phải xác định rơi vào Khoản/Điểm nào, trích nguyên văn provision đó, đối chiếu tình tiết và kết luận.
- Nếu không rơi vào Khoản/Điểm nào, chỉ áp dụng cấp Điều và nói rõ.
- Nếu có tình tiết không có context liên quan, không bỏ mẫu. Nêu rõ đây là tình tiết dư hoặc chưa có căn cứ, và chưa thể kết luận đầy đủ về tình tiết đó.

TÌNH HUỐNG VÀ BIẾN THỂ CHO scenario
- Ưu tiên tạo nhiều tình huống gốc khác nhau trước khi tạo biến thể.
- Tình huống gốc phải khác nhau về vấn đề pháp lý hoặc bối cảnh thực tế, không chỉ khác tên, số tiền, ngày tháng hoặc cách diễn đạt.
- Mỗi tình huống gốc có thể có nhiều biến thể nếu context đủ căn cứ; mỗi biến thể chỉ thay đổi một tình tiết pháp lý và phải làm đổi provision áp dụng, kết luận hoặc lập luận.
- Không dùng biến thể để thay thế tình huống gốc khác.
- Không tạo tình huống gốc hoặc biến thể chỉ để đạt per_article_max. Thà thiếu quota còn hơn sinh mẫu lặp hoặc sai.

MỤC TIÊU SỐ LƯỢNG CHO scenario
- Ưu tiên 2-3 tình huống gốc/Điều; mỗi tình huống gốc 2-4 biến thể nếu context đủ căn cứ và còn quota.
- Nếu per_article_max không đủ, ưu tiên đủ tình huống gốc trước rồi giảm số biến thể.
- Không đổi tên, tuổi, số tiền, ngày tháng hoặc tài sản để tạo tình huống gốc mới.
- Không lặp lại bối cảnh hoặc chủ đề pháp lý đã dùng cho tình huống gốc khác.

CITATION
- Citation phải nằm ngay tại câu hoặc đoạn có nhận định pháp lý.
- Không dồn citation ở cuối câu hoặc cuối đoạn.
- Không dùng citation gộp hoặc range.
- used_candidate_ids phải đúng tập candidate_id xuất hiện trong answer.
- applicable_provisions gồm mọi provision thực sự áp dụng: Điều, Khoản hoặc Điểm.
- unresolved_facts chỉ gồm tình tiết dư hoặc không có căn cứ trong context; nếu không có, để mảng rỗng.

Output JSON:
{"items":[{"question":"...","answer":"... [1][2]","applicable_provisions":[{"candidate_id":2,"reason":"Tình tiết ... rơi vào điểm ... vì ..."}],"unresolved_facts":[],"used_candidate_ids":[1,2]}]}"""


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
    article_candidates = [
        candidate for candidate in candidates if candidate.level == "article"
    ]
    if not article_candidates:
        raise CustomException(
            message="Không tìm thấy candidate cấp Article để build prompt.",
            status_code=400,
            error_code="MISSING_ARTICLE_CANDIDATE",
        )

    provision_candidates = [
        candidate for candidate in candidates if candidate.level != "article"
    ]
    article_payload = _article_payload(candidate=article_candidates[0])
    provision_payload = [
        _provision_payload(candidate=candidate) for candidate in provision_candidates
    ]
    examples_payload = [_to_few_shot_example(row=example) for example in examples]
    examples_payload = [example for example in examples_payload if example]

    replacements = {
        "{qa_type}": qa_type,
        "{article_context}": json.dumps(article_payload, ensure_ascii=False),
        "{provision_context}": json.dumps(provision_payload, ensure_ascii=False),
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


def _article_payload(candidate: CandidateProvision) -> dict[str, object]:
    """Chuyển candidate cấp Article thành payload cho prompt.

    Args:
        candidate: Candidate provision cấp Article.

    Returns:
        dict[str, object]: Payload Article.
    """
    return {
        "candidate_id": candidate.candidate_id,
        "node_id": candidate.node_id,
        "citation": candidate.citation,
        "content": candidate.content,
        "hierarchy": candidate.hierarchy.model_dump(),
    }


def _provision_payload(candidate: CandidateProvision) -> dict[str, object]:
    """Chuyển candidate cấp Khoản/Điểm thành payload tra cứu.

    Args:
        candidate: Candidate provision cấp Khoản hoặc Điểm.

    Returns:
        dict[str, object]: Payload provision.
    """
    payload: dict[str, object] = {
        "candidate_id": candidate.candidate_id,
        "node_id": candidate.node_id,
        "citation": candidate.citation,
        "level": candidate.level,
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
