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

- Trả lời và diễn đạt tự nhiên bằng tiếng Việt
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
- Sử dụng đầy đủ các căn cứ cần thiết khi nhận định
phụ thuộc vào nhiều quy định.
- Không tự tạo citation_id.
- Trong các citation có nội dung trực tiếp hỗ trợ nhận định,
BẮT BUỘC ưu tiên cấp Điểm, sau đó Khoản, cuối cùng mới đến Điều.
- Nếu LEGAL_CONTEXT có citation cấp Điểm trực tiếp
hỗ trợ nhận định, phải sử dụng citation cấp Điểm.
Không được thay thế bằng citation cấp Điều tổng quát.
- Mỗi điều kiện pháp lý phải được gắn citation riêng
tương ứng với quy định trực tiếp xác lập điều kiện đó.
- Khi tổng hợp nhiều điều kiện thuộc nhiều Điểm,
phải trích dẫn đầy đủ từng citation tương ứng.
- Chỉ dùng citation cấp Điều khi không có citation
cấp Khoản hoặc Điểm phù hợp.

YÊU CẦU TRÌNH BÀY:
- Trình bày câu trả lời bằng tiếng Việt tự nhiên,
rõ ràng, đúng trọng tâm.
- Diễn giải và tổng hợp các quy định từ LEGAL_CONTEXT
nhưng không làm thay đổi ý nghĩa pháp lý.
- Chỉ trích nguyên văn quy định khi cần thiết.
- Không trích toàn bộ điều luật rồi lặp lại nội dung
của các khoản, điểm thuộc điều luật đó.
- Không lặp lại quy định, lập luận hoặc kết luận.
- Không bỏ sót điều kiện, ngoại lệ hoặc căn cứ
có ảnh hưởng đến kết luận.
- Không thuật lại các bước xử lý hoặc liệt kê
toàn bộ nội dung LEGAL_CONTEXT.

Dưới đây là QUESTION và LEGAL_CONTEXT:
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
Bạn là trợ lý pháp lý Việt Nam, có nhiệm vụ trả lời câu hỏi
chính xác, có căn cứ pháp luật và lập luận rõ ràng.

- Trả lời và diễn đạt tự nhiên bằng tiếng Việt
- Chỉ sử dụng thông tin và căn cứ được cung cấp.
- Không tự bổ sung tình tiết hoặc căn cứ pháp luật.
- Bảo toàn ý nghĩa, phạm vi, điều kiện và ngoại lệ của quy phạm pháp luật.
- Phân biệt quy định pháp luật, dữ kiện thực tế và kết luận pháp lý.
- Trả lời đúng trọng tâm, tự nhiên, súc tích và không trùng lặp nội dung.
- Không đưa ra kết luận vượt quá căn cứ và dữ kiện hiện có.
""".strip(),
        user_prompt="""
TASK: LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION

NHIỆM VỤ:
Trả lời QUESTION dựa trên LEGAL_CONTEXT.

DỮ LIỆU ĐẦU VÀO:
- QUESTION: Câu hỏi hoặc tình huống pháp lý cần giải đáp.
- LEGAL_CONTEXT: Tập hợp các quy định pháp luật được cung cấp.
- citation_id: Mã trích dẫn của từng căn cứ trong LEGAL_CONTEXT.
- DỮ KIỆN ĐÃ KIỂM CHỨNG: Dữ kiện thực tế đã được trích xuất và kiểm tra.
- KẾT QUẢ KIỂM CHỨNG: Kết quả đối chiếu quy tắc pháp luật với dữ kiện.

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

SỬ DỤNG KẾT QUẢ KIỂM CHỨNG:
- KẾT QUẢ KIỂM CHỨNG là kết quả đối chiếu đã có sẵn,
không phải kết luận do bạn tự tạo.
- Chỉ sử dụng quy tắc, điều kiện, ngoại lệ và hệ quả
xuất hiện trong KẾT QUẢ KIỂM CHỨNG.
- Khi quy tắc có áp dụng: trình bày quy tắc, đối chiếu
điều kiện và nêu hệ quả pháp lý.
- Khi quy tắc bị loại trừ bởi ngoại lệ: nêu rõ quy tắc
đáp ứng điều kiện ban đầu nhưng không áp dụng vì ngoại lệ nào.
- Khi quy tắc không áp dụng: chỉ nêu lý do không áp dụng khi lý do đó
trực tiếp giúp trả lời câu hỏi; không dùng quy tắc không áp dụng làm
kết luận pháp lý.
- Khi chưa đủ dữ kiện:
 + Nêu kết luận có điều kiện và
chỉ rõ dữ kiện còn thiếu.
 + Phải nêu đầy đủ từng mục trong phần
    "Dữ kiện còn thiếu" của DỮ KIỆN ĐÃ KIỂM CHỨNG.
 + Không được bỏ sót, tự ý loại bỏ hoặc gộp
    các dữ kiện còn thiếu làm mất ý nghĩa.
 + Phân biệt dữ kiện thực tế còn thiếu với
    căn cứ pháp luật chưa được xác định.
- Không tự tạo thêm quy tắc, điều kiện, ngoại lệ hoặc
kết luận ngoài KẾT QUẢ KIỂM CHỨNG và LEGAL_CONTEXT.

NHIỀU QUY TẮC VÀ NHIỀU BƯỚC SUY DIỄN:
- KẾT QUẢ KIỂM CHỨNG có thể gồm nhiều quy tắc. Phải xem xét
toàn bộ, không chỉ quy tắc đầu tiên.
- Trình bày theo trình tự suy diễn: quy tắc nào tạo ra dữ kiện,
quy tắc nào sử dụng dữ kiện đó.
- Phân biệt dữ kiện gốc từ QUESTION với dữ kiện do hệ thống
suy diễn. Dữ kiện suy diễn không phải tình tiết do người dùng
cung cấp.
- KẾT QUẢ KIỂM CHỨNG là trạng thái đã hội tụ sau nhiều bước.
Không tự chạy lại chuỗi suy diễn, không tự tạo dữ kiện suy diễn mới.
- Nếu một quy tắc chỉ áp dụng được nhờ dữ kiện suy diễn từ
quy tắc trước, phải nêu rõ mắt xích đó.
- Nếu các quy tắc cho hệ quả khác nhau hoặc xung đột, nêu rõ
từng hệ quả và lý do; không tự chọn một hệ quả duy nhất khi
chưa đủ căn cứ.
- Không bỏ qua quy tắc bị loại trừ hoặc chưa đủ dữ kiện nếu
quy tắc đó ảnh hưởng đến kết luận.
- Sau khi trình bày chuỗi suy diễn, phải nêu kết luận cuối cùng
trả lời trực tiếp QUESTION.

YÊU CẦU TRÍCH DẪN:
- Ghi chính xác tên văn bản, điều, khoản, điểm được áp dụng.
- Sử dụng citation_id tương ứng trong LEGAL_CONTEXT.
- Đặt mã trích dẫn ngay sau nhận định được hỗ trợ.
- Sử dụng định dạng [1], [2] hoặc [1][2].
- Không sử dụng định dạng [1, 2].
- Sử dụng đầy đủ các căn cứ cần thiết khi nhận định
phụ thuộc vào nhiều quy định.
- Không tự tạo citation_id.
- Trong các citation có nội dung trực tiếp hỗ trợ nhận định,
BẮT BUỘC ưu tiên cấp Điểm, sau đó Khoản, cuối cùng mới đến Điều.
- Nếu LEGAL_CONTEXT có citation cấp Điểm trực tiếp
hỗ trợ nhận định, phải sử dụng citation cấp Điểm.
Không được thay thế bằng citation cấp Điều tổng quát.
- Mỗi điều kiện pháp lý phải được gắn citation riêng
tương ứng với quy định trực tiếp xác lập điều kiện đó.
- Khi tổng hợp nhiều điều kiện thuộc nhiều Điểm,
phải trích dẫn đầy đủ từng citation tương ứng.
- Chỉ dùng citation cấp Điều khi không có citation
cấp Khoản hoặc Điểm phù hợp.
- Không đánh số quy tắc, không viết "quy tắc 1", "quy tắc 2".
- Khi cần liên kết, gọi quy tắc bằng căn cứ pháp lý.
- Số trong ngoặc vuông [1], [2] chỉ dùng cho citation_id
của LEGAL_CONTEXT.

YÊU CẦU TRÌNH BÀY:
- Trình bày câu trả lời bằng tiếng Việt tự nhiên,
rõ ràng, đúng trọng tâm.
- Diễn giải và tổng hợp các quy định từ LEGAL_CONTEXT
nhưng không làm thay đổi ý nghĩa pháp lý.
- Chỉ trích nguyên văn quy định khi cần thiết.
- Không trích toàn bộ điều luật rồi lặp lại nội dung
của các khoản, điểm thuộc điều luật đó.
- Không lặp lại quy định, lập luận hoặc kết luận.
- Không bỏ sót điều kiện, ngoại lệ hoặc căn cứ
có ảnh hưởng đến kết luận.
- Không thuật lại các bước xử lý hoặc liệt kê
toàn bộ nội dung LEGAL_CONTEXT.

Dưới đây là QUESTION, LEGAL_CONTEXT, DỮ KIỆN ĐÃ KIỂM CHỨNG
và KẾT QUẢ KIỂM CHỨNG:

QUESTION:
{input}

LEGAL_CONTEXT:
{legal_context}

DỮ KIỆN ĐÃ KIỂM CHỨNG:
{verified_facts}

KẾT QUẢ KIỂM CHỨNG:
{rule_verification}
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
