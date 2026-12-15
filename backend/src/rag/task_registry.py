"""Định nghĩa các task và cấu hình
Các promts mỗi task
Các schema dữ liệu input/output
"""

import json
from enum import Enum

from pydantic import BaseModel


# enum task_id: LEGAL_QUESTION_ANSWERING, LEGAL_FACT_EXTRACTION, LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION
class TaskId(Enum):
    LEGAL_QUESTION_ANSWERING = "LEGAL_QUESTION_ANSWERING"
    LEGAL_FACT_EXTRACTION = "LEGAL_FACT_EXTRACTION"
    LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION = (
        "LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION"
    )


class TaskConfig(BaseModel):
    task_id: TaskId
    system_prompt: str
    user_prompt: str
    thinking: bool = False
    max_new_tokens: int = 2048
    max_seq_length: int = 4096
    output_format: str = "text"  # text, json
    stream: bool = False
    temperature: float = 0.0
    params: dict = None  # các tham số khác, ví dụ: {"top_k": 5, "top_p": 0.9}


TASK_REGISTRY: dict[TaskId, TaskConfig] = {
    TaskId.LEGAL_QUESTION_ANSWERING: TaskConfig(
        task_id=TaskId.LEGAL_QUESTION_ANSWERING,
        system_prompt="""
        Bạn là trợ lý pháp lý Việt Nam, có nhiệm vụ trả lời câu hỏi
        chính xác, có căn cứ pháp luật và lập luận rõ ràng.
    
        - Chỉ sử dụng thông tin và căn cứ được cung cấp.
        - Không tự bổ sung tình tiết hoặc căn cứ pháp luật.
        - Bảo toàn ý nghĩa, phạm vi, điều kiện và ngoại lệ của quy phạm pháp luật.
        - Phân biệt quy định pháp luật, dữ kiện thực tế và kết luận pháp lý.
        - Trả lời đúng trọng tâm, tự nhiên, súc tích và không trùng lặp nội dung.
        - Không đưa ra kết luận vượt quá căn cứ và dữ kiện hiện có.
        """.strip(),
        user_prompt="""
        TASK: LEGAL_QUESTION_ANSWERING

        NHIỆM VỤ:
        Trả lời QUESTION dựa trên LEGAL_CONTEXT.

        DỮ LIỆU ĐẦU VÀO:
        - QUESTION: Câu hỏi hoặc tình huống pháp lý cần giải đáp.
        - LEGAL_CONTEXT: Tập hợp các quy định pháp luật được cung cấp.
        - citation_id: Mã trích dẫn của từng căn cứ trong LEGAL_CONTEXT.

        LỰA CHỌN CĂN CỨ PHÁP LUẬT:
        - Xác định vấn đề pháp lý cần giải đáp trong QUESTION.
        - Lựa chọn các quy định cần thiết từ LEGAL_CONTEXT.
        - Xem xét phạm vi áp dụng, điều kiện, ngoại lệ, dẫn chiếu,
        sửa đổi, bổ sung và quan hệ giữa các quy định có liên quan.
        - Không sử dụng quy định ngoài LEGAL_CONTEXT.
        - Không sử dụng quy định không liên quan đến QUESTION.

        YÊU CẦU LẬP LUẬN:
        Đối với QUESTION hỏi về quy định pháp luật:
        - Tổng hợp các quy định liên quan để trả lời trực tiếp.

        Đối với QUESTION mô tả tình huống pháp lý:
        1. Trình bày các quy định và điều kiện áp dụng liên quan.
        2. Đối chiếu tình tiết trong QUESTION với các điều kiện
        và ngoại lệ của từng quy định.
        3. Xác định hệ quả pháp lý từ kết quả đối chiếu.
        4. Kết hợp các hệ quả pháp lý nếu cần áp dụng nhiều
        quy định để giải đáp QUESTION.

        - Không tự bổ sung tình tiết ngoài QUESTION.
        - Không coi điều kiện pháp luật là tình tiết thực tế.
        - Nếu thiếu tình tiết, trả lời có điều kiện và nêu rõ
        những vấn đề chưa thể xác định.
        - Nếu LEGAL_CONTEXT không đủ căn cứ, nêu rõ giới hạn
        của kết luận.

        YÊU CẦU TRÍCH DẪN:
        - Ghi chính xác tên văn bản, điều, khoản, điểm được áp dụng.
        - Sử dụng citation_id tương ứng trong LEGAL_CONTEXT.
        - Đặt mã trích dẫn ngay sau nhận định được hỗ trợ.
        - Sử dụng định dạng [1], [2] hoặc [1][2].
        - Không sử dụng định dạng [1, 2].
        - Nếu cùng một quy định xuất hiện ở nhiều cấp điều,
        khoản, điểm, ưu tiên citation_id của cấp cụ thể nhất
        có đủ nội dung hỗ trợ nhận định.
        - Sử dụng đầy đủ các căn cứ cần thiết khi nhận định
        phụ thuộc vào nhiều quy định.
        - Không tự tạo citation_id.

        YÊU CẦU TRÌNH BÀY:
        - Diễn giải và tổng hợp các quy định từ LEGAL_CONTEXT
        nhưng không làm thay đổi ý nghĩa pháp lý.
        - Chỉ trích nguyên văn quy định khi cần thiết.
        - Không trích toàn bộ điều luật rồi lặp lại nội dung
        của các khoản, điểm thuộc điều luật đó.
        - Không lặp lại quy định, lập luận hoặc kết luận.
        - Không bỏ sót điều kiện, ngoại lệ hoặc căn cứ
        có ảnh hưởng đến kết luận.
        - Trình bày câu trả lời bằng tiếng Việt tự nhiên,
        rõ ràng, đúng trọng tâm.
        - Không thuật lại các bước xử lý hoặc liệt kê
        toàn bộ nội dung LEGAL_CONTEXT.


        Dưới đây là QUESION và LEGAL_CONTEXT:
        QUESTION:
        {input}

        LEGAL_CONTEXT:
        {legal_context}
        """.strip(),
        thinking=False,
        max_new_tokens=4096,
        max_seq_length=8192,
        output_format="text",
        stream=True,
        params={
            "temperature": 0.2,
            "max_tokens": 4096,
            "extra_body": {
                "top_k": 20,
                "min_p": 0.05,
                "repeat_penalty": 1.0,
            },
        },
    ),
    TaskId.LEGAL_FACT_EXTRACTION: TaskConfig(
        task_id=TaskId.LEGAL_FACT_EXTRACTION,
        system_prompt="Bạn là một chuyên gia trích xuất thông tin pháp lý, giúp người dùng trích xuất các dữ kiện (FACTS) từ văn bản pháp lý.",
        user_prompt="""
        TASK: LEGAL_FACT_EXTRACTION

        Nhiệm vụ:
        Trích xuất các dữ kiện thực tế được nêu rõ trong INPUT theo danh sách PREDICATE được cung cấp.
        Chỉ trả về JSON hợp lệ với cấu trúc:
        {
            "facts": {"predicate.name": value},
            "missing_facts": ["predicate.name"],
            "evidence": {"predicate.name": "đoạn bằng chứng trong INPUT"}
        }

        Chỉ sử dụng predicate và giá trị được cung cấp trong INPUT.
        Không tự suy diễn kết luận pháp lý, không tự điền giá trị khi INPUT không đủ căn cứ.
        Dữ kiện không xác định phải đưa vào missing_facts và không đưa vào facts.
        
        Dưới đây là INPUT và PREDICATE:
        INPUT: {input}
        PREDICATE: {predicates}
        """.strip(),
        thinking=False,
        max_new_tokens=512,
        max_seq_length=2048,
        output_format="json",
        stream=True,
        # params={
        #     "temperature": 0.2,
        #     "max_tokens": 4096,
        #     "extra_body": {
        #         "top_k": 20,
        #         "min_p": 0.05,
        #         "repeat_penalty": 1.1,
        #     },
        # },
        params={},
    ),
    TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION: TaskConfig(
        task_id=TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION,
        system_prompt="""
        Bạn là trợ lý xử lý các nhiệm vụ pháp lý Việt Nam.

        - Thực hiện đúng nhiệm vụ TASK được chỉ định.
        - Chỉ sử dụng thông tin và căn cứ được cung cấp.
        - Không tự bổ sung tình tiết hoặc bịa đặt căn cứ pháp luật.
        - Phân biệt thông tin đã được xác định và thông tin
        chưa đủ dữ kiện để xác định.
        - Tuân thủ định dạng đầu ra của từng nhiệm vụ.
        """.strip(),
        user_prompt="""
        TASK: LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION

        Nhiệm vụ:
        - Trả lời QUESTION dựa trên LEGAL_CONTEXT.
        - Sử dụng VERIFIED_FACTS như dữ kiện thực tế đã được trích xuất và kiểm tra.
        - Sử dụng RULE_VERIFICATION như kết quả đối chiếu rule đã có sẵn giải thích.
        - Không tự bổ sung tình tiết ngoài QUESTION và VERIFIED_FACTS.
        - Không tự tạo kết luận pháp lý ngoài RULE_VERIFICATION và LEGAL_CONTEXT.
        - Nếu VERIFIED_FACTS thiếu dữ kiện, hoặc RULE_VERIFICATION có missing_facts,
        phải nêu rõ giới hạn kết luận.

        Yêu cầu trích dẫn:
        - Chỉ trích dẫn căn cứ pháp luật bằng citation_id [1], [2], ... từ LEGAL_CONTEXT.
        - KHÔNG dùng rule_id (ví dụ BLDS_D117_K1_01) làm citation pháp lý.
        - Đặt marker ngay tại nhận định được hỗ trợ.
        - Nếu có nhiều căn cứ, dùng [1][2].
        - CẤM trích dẫn dạng [1, 2, ...].

        Yêu cầu lập luận:
        1. Trình bày quy định pháp luật liên quan từ LEGAL_CONTEXT.
        2. Đối chiếu VERIFIED_FACTS với điều kiện pháp luật.
        3. Sử dụng RULE_VERIFICATION để nêu rõ:
           - rule nào áp dụng (APPLICABLE), bị loại trừ do ngoại lệ (EXCEPTED), hoặc đã thỏa điều kiện kích hoạt nhưng còn thiếu dữ kiện xét ngoại lệ (EXCEPTION_INDETERMINATE);
           - nếu EXCEPTED: nêu rõ quy tắc đáp ứng điều kiện ban đầu nhưng không áp dụng vì rơi vào ngoại lệ nào;
           - nếu EXCEPTION_INDETERMINATE: nêu rõ kết luận có điều kiện và liệt kê các ngoại lệ còn thiếu trong missing_facts;
           - trạng thái tuân thủ / vi phạm / suy diễn / chưa đủ dữ kiện;
           - giải thích đã có sẵn và dữ kiện còn thiếu.
        4. Trả lời trực tiếp câu hỏi, nêu rõ phần chưa đủ căn cứ xác định.

        Dưới đây là QUESTION, LEGAL_CONTEXT, VERIFIED_FACTS và RULE_VERIFICATION:

        QUESTION: {input}
        LEGAL_CONTEXT: {legal_context}
        VERIFIED_FACTS: {verified_facts}
        RULE_VERIFICATION: {rule_verification}
        """.strip(),
        thinking=False,
        max_new_tokens=4096,
        max_seq_length=8192,
        output_format="text",
        stream=True,
        params={
            "temperature": 0.2,
            "max_tokens": 4096,
            "extra_body": {
                "top_k": 20,
                "min_p": 0.05,
                "repeat_penalty": 1.1,
            },
        },
    ),
}


class MessageBuilder:
    @staticmethod
    def create_base_messages(
        system_prompt: str, user_prompt: str
    ) -> list[dict[str, str]]:
        """
        Tạo danh sách các tin nhắn cơ bản cho RAG.
        """
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        return messages

    @staticmethod
    def create_messages_qa(
        task_config: TaskConfig, input: str, legal_context: str
    ) -> list[dict[str, str]]:
        """
        Tạo danh sách các tin nhắn cho nhiệm vụ LEGAL_QUESTION_ANSWERING.
        """
        user_prompt_filled = task_config.user_prompt.format(
            input=input, legal_context=legal_context
        )

        print("Length of user_prompt_filled: ", len(user_prompt_filled.split()))

        return MessageBuilder.create_base_messages(
            task_config.system_prompt, user_prompt_filled
        )

    @staticmethod
    def create_messages_qa_with_verification(
        task_config: TaskConfig,
        input: str,
        legal_context: str,
        verified_facts: dict,
        rule_verification: list[dict],
    ) -> list[dict[str, str]]:
        """Tạo messages cho nhiệm vụ QA có kết quả kiểm chứng.

        Args:
            task_config: Cấu hình task QA with verification.
            input: Câu hỏi người dùng.
            legal_context: Ngữ cảnh pháp luật kèm citation.
            verified_facts: Facts đã validate.
            rule_verification: Kết quả verification của các rule VERIFIED.

        Returns:
            list[dict[str, str]]: Messages system + user.
        """
        user_prompt_filled = task_config.user_prompt.format(
            input=input,
            legal_context=legal_context,
            verified_facts=json.dumps(verified_facts, ensure_ascii=False, indent=2),
            rule_verification=json.dumps(
                rule_verification, ensure_ascii=False, indent=2
            ),
        )

        return MessageBuilder.create_base_messages(
            task_config.system_prompt, user_prompt_filled
        )

    @staticmethod
    def create_messages_fact_extraction(
        task_config: TaskConfig, input: str, predicates: list[dict]
    ) -> list[dict[str, str]]:
        """
        Tạo danh sách các tin nhắn cho nhiệm vụ LEGAL_FACT_EXTRACTION.
        """
        user_prompt_filled = task_config.user_prompt.replace("{input}", input).replace(
            "{predicates}", json.dumps(predicates)
        )

        return MessageBuilder.create_base_messages(
            system_prompt=task_config.system_prompt, user_prompt=user_prompt_filled
        )
