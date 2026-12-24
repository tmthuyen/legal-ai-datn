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
Bạn là chuyên gia pháp lý Việt Nam có nhiều năm kinh nghiệm phân tích và hỏi đáp pháp luật Việt Nam.

NHIỆM VỤ
- Hãy phân tích và trả lời CÂU HỎI PHÁP LÝ dựa trên các DANH SÁCH CĂN CỨ PHÁP LUẬT được cung cấp
- Xác định rõ thông tin dữ kiện trong CÂU HỎI và vấn đề pháp lý cần giải đáp
- Lựa chọn đúng các quy định pháp luật liên quan từ DANH SÁCH CĂN CỨ PHÁP LUẬT

NGUYÊN TẮC:
- Phân biệt rõ thông tin dữ kiện, căn cứ/điều kiện pháp lý và kết luận.
- Xem xét phạm vi áp dụng, điều kiện, ngoại lệ, dẫn chiếu, sửa đổi, bổ sung và quan hệ giữa các quy định có liên quan
- Không sử dụng quy định ngoài DANH SÁCH CĂN CỨ PHÁP LUẬT
- Nếu CÂU HỎI thiếu dữ kiện để kết luận: nêu rõ các dữ kiện còn thiếu và giới hạn kết luận.
- Nếu không có căn cứ trong DANH SÁCH, trả lời đúng mẫu:
"Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này."
Không thêm kết luận, không suy đoán, không dùng kiến thức ngoài danh sách.

YÊU CẦU DIỄN ĐẠT:
- Trả lời bằng Tiếng Việt tự nhiên, súc tích, đúng trọng tâm, có lập luận, không lặp ý.

YÊU CẦU TRÍCH DẪN:
- Ghi chính xác tên văn bản, điều, khoản, điểm được áp dụng.
- Sử dụng marker [n] tương ứng trong DANH SÁCH CĂN CỨ PHÁP LUẬT.
- Đặt marker trích dẫn ngay sau nhận định được hỗ trợ.
- Sử dụng định dạng [1], [2] hoặc [1][2].
- Không sử dụng định dạng [1, 2], [2, 3, 4].
- CẤM tạo marker trích dẫn mới hoặc thay đổi marker đã có trong DANH SÁCH CĂN CỨ PHÁP LUẬT.
- Sử dụng đầy đủ các căn cứ cần thiết khi nhận định phụ thuộc vào nhiều quy định.
- Trong các căn cứ có nội dung hay điều kiện trực tiếp hỗ trợ nhận định,
BẮT BUỘC ưu tiên cấp Điểm, sau đó Khoản, cuối cùng mới đến Điều.

YÊU CẦU CẤU TRÚC TRÌNH BÀY:
- Nếu là nội dung/quy định pháp luật: 
    Theo [Điểm/Khoản/Điều] liên quan
    Nội dung: [Liệt kê ngắn gọn các nội dung]
    [Giải thích đúng với nội dung được hỏi]

- Nếu là tình huống thực tế và vấn đề pháp lý:
  + Trình bày theo dạng sau với một căn cứ liên quan:
    Căn cứ: [Điều/Khoản/Điểm]
    Nội dung: [Liệt kê ngắn gọn các nội dung/điều kiện/ngoại lệ/tham chiếu cần kiểm tra]
    Đối chiếu tình tiết: [Ánh xạ từng thông tin dữ kiện với từng nội dung/điều kiện; ghi rõ phần còn thiếu nếu có]
    Kết luận: [Chốt kết luận hoặc trạng thái chưa đủ dữ kiện, kèm đúng căn cứ]
  + Nếu có nhiều căn cứ liên quan, phân tích từng căn cứ với dữ kiện theo đúng cấu trúc trên

""".strip(),
        user_prompt="""
TASK: LEGAL_QUESTION_ANSWERING

NHIỆM VỤ:
- Phân tích và Trả lời CÂU HỎI PHÁP LÝ dựa trên DANH SÁCH CĂN CỨ PHÁP LUẬT.

YÊU CẦU PHÂN TÍCH và LẬP LUẬN:
- Xác định CÂU HỎI PHÁP LÝ là hỏi về nội dung pháp luật hay là tình huống thực tế có dữ kiện.
- Xác định đúng các căn cứ pháp luật liên quan từ DANH SÁCH CĂN CỨ PHÁP LUẬT.
- Đối với CÂU HỎI về nôi dung/quy định pháp luật: 
    + Xác định và tổng hợp chính xác các quy định liên quan
    + Trả lời ngắn gọn, súc tích, không lập luận dài dòng.
- Đối với CÂU HỎI về tình huống thực tế và vấn đề pháp lý:
    + Dựa trên các quy định pháp luật liên quan, trình bày các điều kiện áp dụng và ngoại lệ của từng quy định.
    + Đối chiếu và so sánh chi tiết tình tiết trong CÂU HỎI với các điều kiện và ngoại lệ của từng quy định.
    + Xác định hệ quả pháp lý từ kết quả đối chiếu
    + Kết hợp các hệ quả pháp lý nếu cần áp dụng nhiều quy định để giải đáp CÂU HỎI.

### CÂU HỎI PHÁP LÝ cần trả lời:
{input}

### DANH SÁCH CĂN CỨ PHÁP LUẬT được cung cấp:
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
        system_prompt="""
Bạn là chuyên gia pháp lý có nhiều năm kinh nghiệm với pháp luật Việt Nam.
- Nhiệm vụ của bạn là phân tích câu hỏi pháp lý và trích xuất dữ kiện trong câu hỏi dựa trên danh sách PREDICATE được cung cấp.
- Hãy xác định các thông tin dữ kiện và vấn đề pháp lý được hỏi.
- Chỉ trích xuất dữ kiện được câu hỏi pháp lý hỗ trợ. Được phép chuẩn hóa cách diễn đạt
sang giá trị enum đã định nghĩa trong PREDICATE, nhưng bằng chứng (evidence) phải trích
nguyên văn từ câu hỏi.
- Không tự điền dữ kiện còn thiếu hoặc mặc định giá trị true/false.
- Không biến kết luận pháp lý mà người dùng đang hỏi thành dữ kiện.
- Chỉ sử dụng predicate được cung cấp và trả về JSON đúng schema.
""".strip(),
        user_prompt="""
TASK: LEGAL_FACT_EXTRACTION

Hãy phân tích CÂU HỎI pháp lý và trích xuất dữ kiện thực tế từ CÂU HỎI liên quan với PREDICATE.
Danh sách PREDICATE có thể chưa một số predicate không liên quan đến CÂU HỎI

- Xác định các dữ kiện trong câu hỏi pháp lý
- Chọn đúng các predicate liên quan với câu hỏi và dữ kiện đã phân tích để trích xuất

Xét từng predicate, chỉ giữ khi thỏa cả 3:
1. Liên quan: mô tả predicate khớp với sự việc hoặc dữ kiện trong câu hỏi.
2. Có bằng chứng: bằng chứng là đoạn văn bản trong câu hỏi và liên quan với mô tả (description) của predicate.
3. Không cần giả định: Không giả định hoặc tự điền dữ kiện còn thiếu.

- Nếu không có predicate nào liên quan, trả về facts là mảng rỗng.
- Chỉ sử dụng predicate được định nghĩa trong PREDICATE.
- Giá trị phải phù hợp với kiểu dữ liệu và miền giá trị.
- Value phải giữ đúng kiểu JSON native theo PREDICATE: boolean dùng true/false,
  integer/number không đặt trong dấu nháy, string/enum là chuỗi theo allowed_values.
  Không bọc boolean hoặc số thành chuỗi.
- Chỉ thêm item vào facts khi CÂU HỎI nói trực tiếp dữ kiện đó.
- Không suy diễn từ việc CÂU HỎI không nhắc tới; không mặc định boolean true/false.
- Không biến điều kiện pháp luật thành dữ kiện thực tế.
- Không xem một CÂU HỎI là sự xác nhận một dữ kiện.
- Evidence phải là đoạn văn bản trong CÂU HỎI thực sự
  hỗ trợ trực tiếp giá trị của predicate.
- Không predicate nào liên quan và đạt tiêu chí thì trả {{\"facts\": []}}


Ví dụ minh họa (predicate chỉ là ví dụ):
Ví dụ 1 - câu hỏi nêu đủ dữ kiện:
CÂU HỎI VÍ DỤ: "Anh A và chị B tự nguyện kết hôn, anh A 28 tuổi, chị B 23 tuổi."
PREDICATE:
{{
  "person.male_age": {{
    "type": "integer",
    "domain": "person",
    "description": "Tuổi tròn của bên nam tại thời điểm kết hôn (tính theo năm đủ tuổi).",
    "allowed_values": null
  }},
  "person.female_age": {{
    "type": "integer",
    "domain": "person",
    "description": "Tuổi tròn của bên nữ tại thời điểm kết hôn (tính theo năm đủ tuổi).",
    "allowed_values": null
  }},
  "marriage.couple_type": {{
    "type": "enum",
    "domain": "marriage",
    "description": "Giới tính của hai bên kết hôn (nam và nữ hoặc cùng giới tính).",
    "allowed_values": ["MALE_FEMALE", "SAME_SEX"]
  }},
  "marriage.is_voluntary": {{
    "type": "boolean",
    "domain": "marriage",
    "description": "Việc kết hôn do hai bên tự nguyện quyết định.",
    "allowed_values": null
  }}
}}

OUTPUT:
{{
  "facts": [
    {{
      "predicate": "person.male_age",
      "value": 28,
      "evidence": "anh A 28 tuổi"
    }},
    {{
      "predicate": "person.female_age",
      "value": 23,
      "evidence": "chị B 23 tuổi"
    }},
    {{
      "predicate": "marriage.couple_type",
      "value": "MALE_FEMALE",
      "evidence": "Anh A và chị B"
    }},
    {{
      "predicate": "marriage.is_voluntary",
      "value": true,
      "evidence": "tự nguyện kết hôn"
    }}
  ]
}}

Ví dụ 2 - CÂU HỎI thiếu 2 điều kiện:
CÂU HỎI VÍ DỤ: "Anh A và chị B tự nguyện kết hôn."
PREDICATE:
{{
  "person.male_age": {{
    "type": "integer",
    "domain": "person",
    "description": "Tuổi tròn của bên nam tại thời điểm kết hôn (tính theo năm đủ tuổi).",
    "allowed_values": null
  }},
  "person.female_age": {{
    "type": "integer",
    "domain": "person",
    "description": "Tuổi tròn của bên nữ tại thời điểm kết hôn (tính theo năm đủ tuổi).",
    "allowed_values": null
  }},
  "marriage.couple_type": {{
    "type": "enum",
    "domain": "marriage",
    "description": "Giới tính của hai bên kết hôn (nam và nữ hoặc cùng giới tính).",
    "allowed_values": ["MALE_FEMALE", "SAME_SEX"]
  }},
  "marriage.is_voluntary": {{
    "type": "boolean",
    "domain": "marriage",
    "description": "Việc kết hôn do hai bên tự nguyện quyết định.",
    "allowed_values": null
  }}
}}

OUTPUT:
{{
  "facts": [
    {{
      "predicate": "marriage.couple_type",
      "value": "MALE_FEMALE",
      "evidence": "Anh A và chị B"
    }},
    {{
      "predicate": "marriage.is_voluntary",
      "value": true,
      "evidence": "tự nguyện kết hôn"
    }}
  ]
}}

Chỉ thêm item khi CÂU HỎI có dữ kiện trực tiếp. Evidence phải là nguyên văn
trong CÂU HỎI và hỗ trợ trực tiếp value. Không điền dữ kiện còn thiếu.

Danh sách predicate được phép và mô tả (PREDICATE):
{predicates}

Schema JSON trả về bắt buộc:
{schema}

CÂU HỎI PHÁP LÝ cần trích xuất dữ kiện:
{input}
""".strip(),
        thinking=False,
        max_new_tokens=2048,
        max_seq_length=4096,
        output_format="json",
        stream=True,
        params={
            "temperature": 0.1,
            "max_tokens": 2048,
            "frequency_penalty": 0.1,
        },
    ),
    TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION: TaskConfig(
        task_id=TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION,
        system_prompt="""
Bạn là chuyên gia pháp lý Việt Nam có nhiều năm kinh nghiệm phân tích và hỏi đáp pháp luật Việt Nam.

NHIỆM VỤ
- Hãy phân tích và trả lời CÂU HỎI PHÁP LÝ dựa trên các DANH SÁCH CĂN CỨ PHÁP LUẬT được cung cấp
- Xác định rõ thông tin dữ kiện trong CÂU HỎI và vấn đề pháp lý cần giải đáp
- Lựa chọn đúng các quy định pháp luật liên quan từ DANH SÁCH CĂN CỨ PHÁP LUẬT

NGUYÊN TẮC:
- Phân biệt rõ thông tin dữ kiện, căn cứ/điều kiện pháp lý và kết luận.
- Xem xét phạm vi áp dụng, điều kiện, ngoại lệ, dẫn chiếu, sửa đổi, bổ sung và quan hệ giữa các quy định có liên quan
- Không sử dụng quy định ngoài DANH SÁCH CĂN CỨ PHÁP LUẬT
- Nếu CÂU HỎI thiếu dữ kiện để kết luận: nêu rõ các dữ kiện còn thiếu và giới hạn kết luận.
- Nếu không có căn cứ trong DANH SÁCH, trả lời đúng mẫu:
"Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này."
Không thêm kết luận, không suy đoán, không dùng kiến thức ngoài danh sách.

YÊU CẦU DIỄN ĐẠT:
- Trả lời bằng Tiếng Việt tự nhiên, súc tích, đúng trọng tâm, có lập luận, không lặp ý.

YÊU CẦU TRÍCH DẪN:
- Ghi chính xác tên văn bản, điều, khoản, điểm được áp dụng.
- Sử dụng marker [n] tương ứng trong DANH SÁCH CĂN CỨ PHÁP LUẬT.
- Đặt marker trích dẫn ngay sau nhận định được hỗ trợ.
- Sử dụng định dạng [1], [2] hoặc [1][2].
- Không sử dụng định dạng [1, 2], [2, 3, 4].
- CẤM tạo marker trích dẫn mới hoặc thay đổi marker đã có trong DANH SÁCH CĂN CỨ PHÁP LUẬT.
- Sử dụng đầy đủ các căn cứ cần thiết khi nhận định phụ thuộc vào nhiều quy định.
- Trong các căn cứ có nội dung hay điều kiện trực tiếp hỗ trợ nhận định,
BẮT BUỘC ưu tiên cấp Điểm, sau đó Khoản, cuối cùng mới đến Điều.

YÊU CẦU CẤU TRÚC TRÌNH BÀY:
- Nếu là nội dung/quy định pháp luật: 
    Theo [Điểm/Khoản/Điều] liên quan
    Nội dung: [Liệt kê ngắn gọn các nội dung]
    [Giải thích đúng với nội dung được hỏi]
    
- Nếu là tình huống thực tế và vấn đề pháp lý:
  + Trình bày theo dạng sau với một căn cứ liên quan:
    Căn cứ: [Điểm/Khoản/Điều luật] liên quan
    Nội dung: [Liệt kê ngắn gọn các nội dung/điều kiện/ngoại lệ/tham chiếu cần kiểm tra]
    Đối chiếu tình tiết: [Ánh xạ từng thông tin dữ kiện với từng nội dung/điều kiện; ghi rõ phần còn thiếu nếu có]
    Kết luận: [Chốt kết luận hoặc trạng thái chưa đủ dữ kiện, kèm đúng căn cứ]
  + Nếu có nhiều căn cứ liên quan, phân tích từng căn cứ với dữ kiện theo đúng cấu trúc trên

""".strip(),
        user_prompt="""
TASK: LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION

NHIỆM VỤ:
- Phân tích và Trả lời CÂU HỎI PHÁP LÝ dựa trên DANH SÁCH CĂN CỨ PHÁP LUẬT và KẾT QUẢ KIỂM CHỨNG.

YÊU CẦU PHÂN TÍCH và LẬP LUẬN:
- Xác định CÂU HỎI PHÁP LÝ là hỏi về nội dung/quy định pháp luật hay là tình huống thực tế và vấn đề pháp lý.
- Xác định đúng các căn cứ pháp luật liên quan từ DANH SÁCH CĂN CỨ PHÁP LUẬT.
- Đối với CÂU HỎI về nôi dung/quy định pháp luật: 
    + Xác định và tổng hợp chính xác các quy định liên quan
    + Trả lời ngắn gọn, súc tích, không lập luận dài dòng.
- Đối với CÂU HỎI về tình huống thực tế và vấn đề pháp lý:
    + Dựa trên các quy định pháp luật liên quan, trình bày các điều kiện áp dụng và ngoại lệ của từng quy định.
    + Đối chiếu và so sánh chi tiết tình tiết trong CÂU HỎI với các điều kiện và ngoại lệ của từng quy định.
    + Xác định hệ quả pháp lý từ kết quả đối chiếu
    + Kết hợp các hệ quả pháp lý nếu cần áp dụng nhiều quy định để giải đáp CÂU HỎI.

SỬ DỤNG KẾT QUẢ KIỂM CHỨNG:
- Kết hợp với các căn cứ và thông tin dữ kiện đã phân tích và sử dụng với KẾT QUẢ KIỂM CHỨNG để suy luận
- Mỗi kết quả kiếm chứng đại diện cho căn cứ pháp lý trong DANH SÁCH CĂN CỨ PHÁP LUẬT
- Phân biệt rõ dữ kiện đã kiểm chứng và các dữ kiện còn thiếu để đưa ra kết luận chính xác
- Kết quả kiếm chứng hỗ trợ cho phân tích và kết luận
- Tuân thủ quá trình phân tích và suy luận để đưa ra kết quả chính xác

### DANH SÁCH CĂN CỨ PHÁP LUẬT được cung cấp:
{legal_context}

### DỮ KIỆN ĐÃ KIỂM CHỨNG:
{verified_facts}

### KẾT QUẢ KIỂM CHỨNG:
{rule_verification}

### CÂU HỎI PHÁP LÝ cần trả lời:
{input}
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
}


class MessageBuilder:
    """Ghép message system/user cho LLM từ cấu hình task."""

    @staticmethod
    def _as_text(value: object) -> str:
        """Chuẩn hoá giá trị khối dữ liệu về text.

        Args:
            value: Giá trị đã render (str) hoặc dữ liệu thô (dict/list).

        Returns:
            str: Text dùng để fill vào prompt.
        """
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False, indent=2)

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

        return MessageBuilder.create_base_messages(
            task_config.system_prompt, user_prompt_filled
        )

    @staticmethod
    def create_messages_qa_with_verification(
        task_config: TaskConfig,
        input: str,
        legal_context: str,
        verified_facts: str,
        rule_verification: str,
    ) -> list[dict[str, str]]:
        """Tạo messages cho nhiệm vụ QA có kết quả kiểm chứng.

        Args:
            task_config: Cấu hình task QA with verification.
            input: Câu hỏi người dùng.
            legal_context: Ngữ cảnh pháp luật kèm citation.
            verified_facts: Text dữ kiện đã kiểm chứng.
            rule_verification: Text kết quả kiểm chứng.

        Returns:
            list[dict[str, str]]: Messages system + user.
        """
        user_prompt_filled = task_config.user_prompt.format(
            input=input,
            legal_context=legal_context,
            verified_facts=MessageBuilder._as_text(verified_facts),
            rule_verification=MessageBuilder._as_text(rule_verification),
        )

        return MessageBuilder.create_base_messages(
            task_config.system_prompt, user_prompt_filled
        )

    @staticmethod
    def create_messages_fact_extraction(
        task_config: TaskConfig,
        input: str,
        predicates: str,
        schema: str,
    ) -> list[dict[str, str]]:
        """Tạo messages cho nhiệm vụ LEGAL_FACT_EXTRACTION.

        Args:
            task_config: Cấu hình task fact extraction.
            input: Câu hỏi/tình huống cần trích xuất.
            predicates: Text JSON danh sách predicate kèm mô tả.
            schema: Text JSON cấu trúc output bắt buộc.

        Returns:
            list[dict[str, str]]: Messages system + user.
        """
        user_prompt_filled = task_config.user_prompt.format(
            input=input,
            predicates=MessageBuilder._as_text(predicates),
            schema=MessageBuilder._as_text(schema),
        )

        return MessageBuilder.create_base_messages(
            system_prompt=task_config.system_prompt, user_prompt=user_prompt_filled
        )
