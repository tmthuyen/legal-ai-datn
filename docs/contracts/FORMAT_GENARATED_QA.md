# FORMAT_GENERATED_QA — Legal QA Dataset Contract

| Thuộc tính         | Giá trị                                 |
| ------------------ | --------------------------------------- |
| Project            | `legalai`                               |
| Phạm vi            | Synthetic Legal QA — giai đoạn 1        |
| Schema version     | `1.0`                                   |
| Ngôn ngữ           | `vi`                                    |
| Reasoning mode     | `natural_language`                      |
| Đường dẫn contract | `docs/contracts/FORMAT_GENARATED_QA.md` |

## 1. Mục tiêu và phạm vi

Đặc tả này quy định cấu trúc dữ liệu, yêu cầu sinh câu hỏi, chuẩn câu trả lời, ánh xạ trích dẫn và điều kiện nghiệm thu đối với bộ dữ liệu Legal QA tiếng Việt. Generator, post-processor và validator phải tuân thủ cùng contract.

- **MUST**: yêu cầu bắt buộc; mẫu vi phạm không được xuất vào dataset đạt chuẩn.
- **SHOULD**: yêu cầu khuyến nghị; sai khác phải có lý do phù hợp với nội dung QA.
- **MAY**: lựa chọn được phép, không bắt buộc.

Dataset phục vụ huấn luyện hoặc đánh giá các phương pháp suy luận ngôn ngữ tự nhiên (Direct Answering, CoT, Legal Syllogism). Mỗi câu hỏi MUST có một câu trả lời tham chiếu chung, độc lập với phương pháp suy luận. Không sinh các biến thể answer riêng theo phương pháp.

Phạm vi pháp luật giai đoạn 1: Bộ luật Dân sự 2015 và Luật Hôn nhân và gia đình 2014, giới hạn theo tập provision được cấu hình trong V10. Tập rules hiện có chỉ được dùng để xác định phạm vi nguồn luật; không cung cấp biểu diễn rules hoặc kết quả kiểm chứng làm đầu vào suy luận cho generator. Không triển khai fact extraction, rule formalization, predicate verification, condition verification, rule verification, symbolic reasoning, hard negative mining hoặc benchmark multi-hop trong giai đoạn này.

Cấu hình V10 hiện giới hạn mỗi QA trong một Điều (single-article). Một Điều có thể chứa nhiều Khoản/Điểm và yêu cầu nhiều bước lập luận; single-article không đồng nghĩa với single-hop. Contract hỗ trợ nhiều căn cứ và nhiều văn bản về mặt schema, nhưng generator giai đoạn 1 MUST tuân thủ giới hạn nguồn đang cấu hình. Không mở rộng phạm vi tự động.

## 2. Nguồn dữ liệu và phân quyền sử dụng

| Nguồn                                                | Vai trò                            | Yêu cầu                                                                                        |
| ---------------------------------------------------- | ---------------------------------- | ---------------------------------------------------------------------------------------------- |
| Legal corpus / graph đã duyệt                        | Nguồn căn cứ pháp luật             | Nguồn duy nhất cho nội dung quy định, metadata, định danh và phiên bản                         |
| `backend/data/processed/rule_graph_context_all.json` | Xác định phạm vi provision của V10 | Chỉ sử dụng nội dung văn bản và metadata đã được đối chiếu; không suy luận từ formalized rules |
| `final_legal_qa_civil_family.jsonl`                  | Nguồn mẫu văn phong thực tế        | Chỉ dùng mẫu đã làm sạch, không dùng thay legal corpus                                         |
| QA mới                                               | Dữ liệu tổng hợp                   | Gắn `source = "synthetic"`; không tuyên bố là vụ việc thật hay câu trả lời của luật sư         |

Legal context MUST chứa đủ phần quy định cần thiết, bao gồm câu dẫn của Khoản, điều kiện chung, ngoại lệ và nội dung dẫn chiếu có ảnh hưởng đến câu trả lời. Không coi một Điểm được tách rời là đủ nếu ý nghĩa phụ thuộc vào văn bản cha.

Nếu context không chứa căn cứ cho vấn đề trung tâm, generator MUST bỏ mẫu hoặc yêu cầu bổ sung context theo phạm vi được phép; không tự lấy kiến thức ngoài context để hoàn thiện đáp án. Nếu chỉ tình tiết phụ không có căn cứ, không bỏ mẫu: answer MUST nêu rõ đây là tình tiết dư hoặc chưa đủ căn cứ và chỉ kết luận trên phần có căn cứ. Nếu nguồn luật chưa xác định được phiên bản áp dụng, không tạo kết luận phụ thuộc vào phiên bản đó. Trạng thái kiểm duyệt của rule không thay thế việc kiểm tra văn bản nguồn.

## 3. Phân loại QA

| Thuộc tính         | `content`                               | `scenario`                                                     |
| ------------------ | --------------------------------------- | -------------------------------------------------------------- |
| Mục đích           | Tìm hiểu, giải thích, tổng hợp quy định | Áp dụng quy định để giải quyết tình huống cụ thể hoặc giả định |
| Dữ kiện tình huống | Không bắt buộc                          | Có tình tiết cần đối chiếu với pháp luật                       |
| Nội dung answer    | Căn cứ, nội dung quy định, giải thích   | Căn cứ, nội dung quy định, áp dụng, kết luận                   |
| Citation           | Bắt buộc                                | Bắt buộc                                                       |

Phân loại theo mục đích hỏi, không theo từ khóa, độ dài hoặc việc xuất hiện tên người, số tiền, độ tuổi. Câu hỏi tổng quát về một nhóm đối tượng có thể là `content` dù chứa điều kiện giả định. Câu hỏi vừa hỏi quy định vừa yêu cầu áp dụng vào trường hợp cụ thể MUST gán `scenario`. Không thêm nhãn `mixed` trong schema v1.

Ví dụ: “Pháp luật quy định thế nào về việc từ chối nhận di sản?” là `content`; “Tôi đã nhận thông báo chia di sản, nay muốn từ chối thì có được không?” là `scenario`. Nhãn được xác định khi sinh dataset, không bắt buộc xây dựng bộ phân loại runtime trong giai đoạn này.

## 4. Định dạng lưu trữ

```text
backend/data/datasets/qa/generated/
├── content_qa.jsonl
├── scenario_qa.jsonl
├── manifest.json
├── generation_report.json
└── prompts/
    ├── system_prompt.txt
    └── user_prompt_template.txt
```

Hai file JSONL MUST dùng cùng schema, mã hóa UTF-8, mỗi dòng là một JSON object hợp lệ, không chứa Markdown fence hoặc dòng chú thích. `qa_type` MUST tương ứng với file chứa row. Không ghi row trùng ID. Report và metadata vận hành lưu ngoài QA row.

### 4.1. QA row

| Field                | Type             | Required | Constraint                                                                            |
| -------------------- | ---------------- | -------- | ------------------------------------------------------------------------------------- |
| `id`                 | string           | Yes      | Duy nhất toàn dataset; `QA_CONTENT_000001` hoặc `QA_SCENARIO_000001` theo quy ước V10 |
| `qa_type`            | string enum      | Yes      | `content`, `scenario`                                                                 |
| `category`           | string           | Yes      | Theo phân loại nguồn được cấu hình: `Dân sự`, `Hôn nhân - Gia đình`                   |
| `source`             | string           | Yes      | `synthetic` đối với dữ liệu sinh                                                      |
| `question`           | string           | Yes      | Không rỗng; không chứa lời giải bị lẫn vào câu hỏi                                    |
| `answer`             | string           | Yes      | Một câu trả lời hoàn chỉnh bằng tiếng Việt, có inline citations                       |
| `relevant_documents` | array of objects | Yes      | Không rỗng; duy nhất theo `document_id`                                               |
| `relevant_laws`      | array of objects | Yes      | Không rỗng; chỉ các provision thực sự được cite                                       |
| `url`                | string or null   | No       | URL nguồn nếu có; synthetic mặc định null                                             |
| `title`              | string or null   | No       | Tiêu đề nguồn nếu có                                                                  |
| `collected_at_utc`   | string or null   | No       | ISO 8601 UTC nếu có                                                                   |
| `raw_answer`         | string or null   | No       | Answer gốc trước chuẩn hóa nếu có                                                     |

Không thêm field ngoài contract. Không tách `answer` thành object `legal_basis`, `analysis`, `conclusion`, `reasoning_steps` hoặc `legal_issues`. Không thêm `gold_citations` vì mapping đã nằm trong `relevant_laws`.

### 4.2. Relevant document

| Field           | Type   | Required |
| --------------- | ------ | -------- |
| `document_id`   | string | Yes      |
| `document_name` | string | Yes      |

Tập `document_id` phải bằng tập document ID của các provision trong `relevant_laws`. Tên và ID phải được sao chép từ nguồn chuẩn.

### 4.3. Relevant law

| Field           | Type    | Required | Constraint                                      |
| --------------- | ------- | -------- | ----------------------------------------------- |
| `citation_id`   | integer | Yes      | Liên tục từ 1 đến n trong một QA                |
| `document_id`   | string  | Yes      | Khớp legal corpus                               |
| `document_name` | string  | Yes      | Khớp legal corpus                               |
| `node_id`       | string  | Yes      | Định danh node thực tế, duy nhất trong row      |
| `citation`      | string  | Yes      | Tên căn cứ đầy đủ, đúng cấp Điều/Khoản/Điểm     |
| `hierarchy`     | object  | Yes      | Đầy đủ các key tại mục 4.4                      |
| `content`       | string  | Yes      | Nguyên văn provision từ nguồn chuẩn; không rỗng |

`content` MUST do backend sao chép từ nguồn, không yêu cầu LLM tái tạo. Không tự suy đoán metadata từ tên node hoặc điền thông tin còn thiếu. Không rút gọn `content` chỉ còn phần được paraphrase trong answer.

### 4.4. Hierarchy

Các key bắt buộc: `article`, `clause`, `point`, `section`, `subsection`, `part`, `chapter`. Mỗi giá trị là string hoặc null, lấy từ metadata nguồn. `article` phải khác null trong phạm vi single-article hiện tại. Các cấp không tồn tại hoặc không có metadata dùng null theo nguồn; không tự tạo số thứ tự.

### 4.5. Ví dụ QA row hoàn chỉnh

Ví dụ tại đây sử dụng metadata và nội dung trích từ dataset tham khảo; trước khi dùng làm mẫu chạy production, backend MUST đối chiếu với legal corpus chính thức. Đây là ví dụ cấu trúc, không phải chứng nhận tính đầy đủ của văn bản nguồn.

```json
{
  "id": "QA_SCENARIO_000001",
  "qa_type": "scenario",
  "category": "Dân sự",
  "source": "synthetic",
  "question": "Tôi đặt cọc 100 triệu đồng để mua nhà. Thỏa thuận đặt cọc có hiệu lực, chủ nhà từ chối ký hợp đồng và hai bên không có thỏa thuận khác về xử lý tiền cọc. Tôi có quyền yêu cầu trả bao nhiêu tiền?",
  "answer": "Theo khoản 2 Điều 328 Bộ luật Dân sự 2015, nếu bên nhận đặt cọc từ chối giao kết, thực hiện hợp đồng thì phải trả lại tài sản đặt cọc và một khoản tiền tương đương giá trị tài sản đặt cọc, trừ trường hợp có thỏa thuận khác [1].\n\nTrong tình huống này, chủ nhà là bên nhận đặt cọc, đã từ chối giao kết hợp đồng; thỏa thuận đặt cọc có hiệu lực và không có thỏa thuận khác về xử lý tiền cọc. Vì vậy, chủ nhà phải hoàn trả 100 triệu đồng tiền đặt cọc và trả thêm 100 triệu đồng tương đương giá trị tiền đặt cọc [1].\n\nTổng số tiền bạn có quyền yêu cầu theo quy định này là 200 triệu đồng [1].",
  "relevant_documents": [
    {
      "document_id": "BLDS_2015",
      "document_name": "Bộ luật Dân sự 2015"
    }
  ],
  "relevant_laws": [
    {
      "citation_id": 1,
      "document_id": "BLDS_2015",
      "document_name": "Bộ luật Dân sự 2015",
      "node_id": "BLDS_2015_D328_K2",
      "citation": "khoản 2 Điều 328 Bộ luật Dân sự 2015",
      "hierarchy": {
        "article": "328",
        "clause": "2",
        "point": null,
        "section": "3",
        "subsection": "4",
        "part": "thứ ba",
        "chapter": "XV"
      },
      "content": "Trường hợp hợp đồng được giao kết, thực hiện thì tài sản đặt cọc được trả lại cho bên đặt cọc hoặc được trừ để thực hiện nghĩa vụ trả tiền; nếu bên đặt cọc từ chối việc giao kết, thực hiện hợp đồng thì tài sản đặt cọc thuộc về bên nhận đặt cọc; nếu bên nhận đặt cọc từ chối việc giao kết, thực hiện hợp đồng thì phải trả cho bên đặt cọc tài sản đặt cọc và một khoản tiền tương đương giá trị tài sản đặt cọc, trừ trường hợp có thỏa thuận khác"
    }
  ],
  "url": null,
  "title": null,
  "collected_at_utc": null,
  "raw_answer": null
}
```

## 5. Quy chuẩn sinh câu hỏi

### 5.1. Yêu cầu chung

- MUST tạo câu hỏi có mục đích pháp lý rõ ràng và có thể giải quyết trong legal context được cấp. Câu hỏi thiếu tình tiết được phép nếu context đủ để trả lời có điều kiện.
- MUST bảo đảm nội dung đa dạng thực chất; không nhân bản mẫu chỉ bằng thay tên, số tiền, địa chỉ hoặc diễn đạt đồng nghĩa.
- MUST loại bỏ lời giải, đoạn tư vấn, quảng cáo và văn bản crawl thừa khỏi câu hỏi. Có thể nêu tên điều luật nếu đó là nội dung người dùng muốn hỏi.
- MUST sử dụng tiếng Việt tự nhiên, có thể ở ngôi thứ nhất hoặc thứ ba, không bắt buộc độ dài cố định.
- SHOULD phân bổ câu hỏi theo nội dung thực sự khai thác được từ provision. Số lượng 5–10 QA/type/Article của V10 là mục tiêu; không được bổ sung mẫu sai hoặc trùng để đạt chỉ tiêu. Thiếu số lượng phải ghi report.

### 5.2. Content QA

Bao phủ các mục đích phù hợp với nội dung nguồn: định nghĩa, điều kiện, quyền, nghĩa vụ, phạm vi áp dụng, ngoại lệ, hậu quả pháp lý, trình tự hoặc so sánh các trường hợp. Không tạo tình huống cụ thể chỉ để biến câu hỏi nội dung thành bài tập áp dụng luật.

### 5.3. Scenario QA

- MUST mô tả chủ thể, sự kiện và tình tiết cần thiết để giải quyết vấn đề pháp lý; cho phép dữ kiện thiếu có chủ đích để kiểm tra khả năng trả lời có điều kiện.
- MUST sử dụng tình huống giả định, không gán hành vi vi phạm hoặc tranh chấp hư cấu cho cá nhân, tổ chức có thật.
- SHOULD ưu tiên cách xưng hô và tên giả định tự nhiên. Cho phép “tôi”, “vợ tôi”, “người bán”, “anh A” khi rõ chủ thể; không ép mọi câu hỏi có họ tên, nghề nghiệp, địa chỉ hoặc thời điểm không liên quan.
- SHOULD đa dạng hóa các trường hợp đáp ứng điều kiện, không đáp ứng điều kiện, ngoại lệ, thông tin thiếu, nhiều vấn đề và phép tính nếu nguồn đủ hỗ trợ.
- MUST giữ nhất quán chủ thể, vai trò, quan hệ, số liệu và trình tự sự kiện.

## 6. Quy chuẩn câu trả lời tham chiếu (Gold Answer)

`answer` MUST là một string hoàn chỉnh, có thể chứa đoạn văn, heading Markdown, danh sách hoặc bảng đơn giản. Không bắt buộc bố cục cố định. Câu trả lời MUST đúng pháp luật trong phạm vi context, trả lời đầy đủ vấn đề được hỏi, minh bạch căn cứ và không bổ sung dữ kiện không có trong câu hỏi.

| Thành phần nội dung                              | Content        | Scenario      |
| ------------------------------------------------ | -------------- | ------------- |
| Căn cứ pháp luật cụ thể                          | MUST           | MUST          |
| Nội dung quy định liên quan                      | MUST           | MUST          |
| Giải thích quy định                              | MUST           | Khi cần       |
| Đối chiếu tình tiết với quy định                 | Không bắt buộc | MUST          |
| Điều kiện, ngoại lệ, dẫn chiếu ảnh hưởng kết quả | Khi liên quan  | Khi liên quan |
| Kết luận trực tiếp hoặc có điều kiện             | Khi cần        | MUST          |
| Inline citations                                 | MUST           | MUST          |

### 6.1. Căn cứ và nội dung pháp luật

- Nêu đúng Điều, Khoản, Điểm và tên văn bản tương ứng. Có thể viết “Bộ luật này”, “Luật này” ở các lần nhắc tiếp theo nếu không gây mơ hồ.
- Trình bày thực chất nội dung quy định được sử dụng, bằng trích nguyên văn hoặc diễn giải trung thành. Không chỉ viết “Theo Điều X [1]” rồi đưa ra kết luận.
- Giữ nguyên ý nghĩa của điều kiện cần, điều kiện đủ, quan hệ đồng thời hoặc lựa chọn, giới hạn, ngoại lệ và hậu quả pháp lý; không biến quyền thành nghĩa vụ hoặc khả năng thành kết quả chắc chắn.
- Không sao chép các phần quy định không liên quan. Không biến nội dung diễn giải thành trích dẫn nguyên văn bằng dấu ngoặc kép.

### 6.2. Content QA

Tổ chức nội dung theo phạm vi câu hỏi: nêu căn cứ và quy định, giải thích ý nghĩa, phân biệt các trường hợp hoặc ngoại lệ liên quan, tổng hợp nếu cần. Không bắt buộc tam đoạn luận, không tự tạo dữ kiện để áp dụng luật.

### 6.3. Scenario QA

Tổ chức lập luận theo vấn đề pháp lý, không theo số lượng điều luật. Mỗi vấn đề cần thể hiện rõ căn cứ và nội dung quy định, tình tiết liên quan, lý do áp dụng hoặc không áp dụng, hệ quả đối với chủ thể. Nếu có nhiều vấn đề, giải quyết theo trình tự logic; kết luận trung gian được dùng làm tiền đề cho vấn đề tiếp theo khi cần. Một vấn đề có thể sử dụng nhiều căn cứ và một căn cứ có thể được tái sử dụng.

Có thể nêu kết luận ngắn trước rồi giải thích, hoặc nêu căn cứ trước rồi kết luận. Kết luận cuối phải nhất quán với phần phân tích, bao phủ từng yêu cầu của người hỏi. Không bắt buộc heading “Đại tiền đề”, “Tiểu tiền đề”, “Kết luận” hay nhãn bước suy luận. Không thêm phân tích nội bộ của mô hình vào answer.

### 6.4. Thiếu thông tin, ngoại lệ và giới hạn căn cứ

| Trường hợp                                              | Hành vi bắt buộc                                                                                           |
| ------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| Đủ tình tiết và căn cứ                                  | Kết luận rõ ràng, có căn cứ                                                                                |
| Có điều kiện không đáp ứng                              | Giải thích điều kiện không đáp ứng và hệ quả được luật hỗ trợ; không tự phủ định mọi khả năng pháp lý khác |
| Có ngoại lệ ảnh hưởng kết quả                           | Nêu nội dung ngoại lệ, đối chiếu tình tiết và xác định phạm vi tác động                                    |
| Thiếu tình tiết quan trọng                              | Nêu thông tin còn thiếu, phân tích các trường hợp có căn cứ; không tự giả định đúng/sai                    |
| Thiếu provision hoặc văn bản dẫn chiếu cần thiết        | Không sinh mẫu kết luận vượt context; loại hoặc bổ sung context được phép                                  |
| Có sửa đổi, bổ sung hoặc chuyển tiếp ảnh hưởng kết luận | Chỉ sinh khi nguồn đủ xác định phiên bản và phạm vi thời gian áp dụng; nếu không, loại mẫu                 |

Không suy đoán ý chí, lỗi, quan hệ pháp lý, hiệu lực giao dịch hoặc sự tồn tại của thỏa thuận khi câu hỏi chưa xác lập. Nếu sử dụng giả định, MUST nêu rõ giả định và giới hạn kết luận. Không đánh đồng thiếu dữ kiện tình huống (có thể là QA hợp lệ) với thiếu căn cứ pháp luật (lỗi grounding nếu vẫn kết luận).

### 6.5. Văn phong

Văn phong tư vấn pháp lý chuyên nghiệp, khách quan, dễ hiểu. Tránh lời chào, quảng cáo, lời tự nhận là luật sư, lời kết xã giao, giải thích ngoài phạm vi và lặp lại không cần thiết. Độ dài phụ thuộc độ phức tạp và yêu cầu câu hỏi, không áp dụng số đoạn hoặc số từ cố định.

## 7. Citation contract

1. Mọi nhận định về nội dung quy định hoặc hệ quả áp dụng pháp luật MUST có citation tương ứng ngay tại câu, đoạn hoặc nhóm nội dung mà căn cứ hỗ trợ. Tình tiết được nhắc lại từ question không cần citation luật.
2. Dạng chuẩn `[n]`, n là số nguyên dương. Nhiều căn cứ: `[1][2]`. Không dùng `[1,2]`, `[1-3]`, footnote Markdown hoặc URL thay thế citation ID.
3. Mỗi provision có một citation ID trong một row; sử dụng lại ID khi trích dẫn lại. Thứ tự ID cuối là thứ tự xuất hiện lần đầu trong answer.
4. Citation phải hỗ trợ thực chất nhận định. Không gắn citation chỉ vì cùng chủ đề, không gắn toàn bộ danh sách căn cứ vào kết luận một cách máy móc.
5. Chọn cấp độ trích dẫn theo phạm vi nội dung được sử dụng. Nếu áp dụng một Khoản/Điểm cụ thể, cite đúng Khoản/Điểm; nếu sử dụng toàn Điều hoặc cấu trúc tổng thể của Điều, cite Điều. Nếu Điểm phụ thuộc câu dẫn của Khoản, phải bổ sung căn cứ cha hoặc chọn provision đủ ngữ cảnh. Không bắt buộc tách tất cả Điểm khi answer sử dụng Điều ở cấp tổng thể.
6. `relevant_laws` MUST chứa đúng tập provision được cite; không chứa distractor hoặc toàn bộ candidate context. Không bỏ căn cứ cần thiết khỏi answer để giảm số citation.
7. Citation ID chỉ có ý nghĩa trong một QA. Khi render hoặc đánh giá, resolve `[n]` đến `relevant_laws[citation_id=n]`, sau đó dùng `node_id` và metadata phiên bản nguồn. Không so sánh số ID thô giữa các context đã đánh số khác nhau.

Ví dụ ánh xạ:

```text
answer: "... [1] ... [2] ... [1][2]."
[1] -> relevant_laws entry có citation_id = 1 -> node_id + citation + content
[2] -> relevant_laws entry có citation_id = 2 -> node_id + citation + content
```

## 8. Mẫu chuẩn văn phong và nội dung

Các mẫu dưới đây là dữ liệu minh họa tổng hợp, không phải câu trả lời chuyên gia đã được kiểm duyệt. Danh sách căn cứ được trình bày ngoài answer để xác định mapping; không nối danh sách này vào string answer. Mẫu chỉ được đưa vào few-shot production sau khi đối chiếu đầy đủ với corpus. Không sử dụng nội dung luật trong ví dụ như căn cứ cho QA mới.

> Các mẫu EX01–EX06 dưới đây là ví dụ V2 cũ, giữ để tham khảo lịch sử. Khi sinh theo V3, áp dụng §12.1/§12.2: trích nguyên văn Article, chỉ cite provision thực sự áp dụng, không citation stuffing.

### EX01 — Content: nội dung quy định (một căn cứ)

**Question:** Người thừa kế có được từ chối nhận di sản trong mọi trường hợp không?

**Answer:**

Theo khoản 1 Điều 620 Bộ luật Dân sự 2015, người thừa kế có quyền từ chối nhận di sản, trừ trường hợp việc từ chối nhằm trốn tránh việc thực hiện nghĩa vụ tài sản của mình đối với người khác [1].

Như vậy, người thừa kế không được sử dụng việc từ chối nhận di sản để trốn tránh nghĩa vụ tài sản của chính mình đối với người khác [1].

**Citation mapping:** [1] Khoản 1 Điều 620 Bộ luật Dân sự 2015.

### EX02 — Content: nhiều khoản, điều kiện và ngoại lệ

**Question:** Người thừa kế muốn từ chối nhận di sản thì phải đáp ứng những yêu cầu nào?

**Answer:**

Theo khoản 1 Điều 620 Bộ luật Dân sự 2015, người thừa kế có quyền từ chối nhận di sản, trừ trường hợp việc từ chối nhằm trốn tránh thực hiện nghĩa vụ tài sản của mình đối với người khác [1].

Việc từ chối phải đáp ứng các yêu cầu sau:

- Về hình thức: Theo khoản 2 Điều 620, việc từ chối nhận di sản phải được lập thành văn bản và gửi đến người quản lý di sản, những người thừa kế khác và người được giao nhiệm vụ phân chia di sản để biết [2].
- Về thời điểm: Theo khoản 3 Điều 620, việc từ chối phải được thể hiện trước thời điểm phân chia di sản [3].

Như vậy, việc từ chối nhận di sản phải đáp ứng yêu cầu về mục đích, hình thức và thời điểm nêu trên [1][2][3].

**Citation mapping:** [1] Khoản 1; [2] Khoản 2; [3] Khoản 3 Điều 620 Bộ luật Dân sự 2015.

### EX03 — Scenario: áp dụng trực tiếp và tính toán

Sử dụng QA row hoàn chỉnh tại mục 4.5. Answer nêu đầy đủ nội dung khoản 2 Điều 328, đối chiếu tình tiết và tính tổng khoản phải trả. Không lược bỏ căn cứ của kết luận số học.

### EX04 — Scenario: nhiều điều kiện trong cùng Điều

**Question:** Tôi muốn từ chối nhận di sản của bố. Tôi không có mục đích trốn tránh nghĩa vụ tài sản, di sản chưa được phân chia. Tôi đã thông báo bằng lời nói cho người quản lý di sản và những người thừa kế khác. Việc từ chối như vậy đã đáp ứng quy định chưa?

**Answer:**

Theo khoản 1 Điều 620 Bộ luật Dân sự 2015, người thừa kế có quyền từ chối nhận di sản, trừ trường hợp việc từ chối nhằm trốn tránh thực hiện nghĩa vụ tài sản của mình đối với người khác [1]. Theo tình tiết được cung cấp, việc từ chối của bạn không nhằm mục đích trốn tránh nghĩa vụ tài sản nên không thuộc trường hợp ngoại lệ này [1].

Tuy nhiên, khoản 2 Điều 620 yêu cầu việc từ chối nhận di sản phải được lập thành văn bản và gửi đến người quản lý di sản, những người thừa kế khác và người được giao nhiệm vụ phân chia di sản để biết [2]. Việc bạn mới thông báo bằng lời nói chưa đáp ứng yêu cầu lập thành văn bản [2].

Khoản 3 Điều 620 quy định việc từ chối phải được thể hiện trước thời điểm phân chia di sản. Do di sản chưa được phân chia, thời điểm hiện tại chưa vượt quá giới hạn này [3].

Vì vậy, việc thông báo bằng lời nói chưa đáp ứng đầy đủ yêu cầu của Điều 620. Bạn cần lập văn bản từ chối và gửi đến các chủ thể được quy định tại khoản 2 trước thời điểm phân chia di sản [2][3].

**Citation mapping:** [1] Khoản 1; [2] Khoản 2; [3] Khoản 3 Điều 620 Bộ luật Dân sự 2015.

### EX05 — Scenario: ngoại lệ

**Question:** Tôi đặt cọc 50 triệu đồng để mua ô tô. Trong thỏa thuận đặt cọc có hiệu lực, hai bên thống nhất nếu bên bán từ chối giao kết hợp đồng thì chỉ phải hoàn trả tiền đặt cọc. Nay bên bán từ chối ký hợp đồng. Tôi có quyền yêu cầu trả 100 triệu đồng theo quy định về đặt cọc không?

**Answer:**

Theo khoản 2 Điều 328 Bộ luật Dân sự 2015, nếu bên nhận đặt cọc từ chối giao kết, thực hiện hợp đồng thì phải trả lại tài sản đặt cọc và một khoản tiền tương đương giá trị tài sản đặt cọc, trừ trường hợp có thỏa thuận khác [1].

Trong trường hợp này, hai bên đã có thỏa thuận có hiệu lực rằng bên bán chỉ phải hoàn trả tiền đặt cọc nếu từ chối giao kết hợp đồng. Do đó, việc xử lý tiền đặt cọc thuộc trường hợp có thỏa thuận khác theo quy định nêu trên [1].

Bạn có quyền yêu cầu bên bán hoàn trả 50 triệu đồng, nhưng không có căn cứ yêu cầu thanh toán 100 triệu đồng chỉ dựa trên quy định chung về xử lý đặt cọc tại khoản 2 Điều 328 [1].

**Citation mapping:** [1] Khoản 2 Điều 328 Bộ luật Dân sự 2015.

### EX06 — Scenario: thiếu tình tiết, kết luận có điều kiện

**Question:** Tôi đã đặt cọc 50 triệu đồng để mua ô tô nhưng hiện nay việc mua bán không thực hiện được. Tôi có được nhận lại tiền cọc không?

**Answer:**

Theo khoản 2 Điều 328 Bộ luật Dân sự 2015, nếu bên đặt cọc từ chối giao kết, thực hiện hợp đồng thì tài sản đặt cọc thuộc về bên nhận đặt cọc; nếu bên nhận đặt cọc từ chối giao kết, thực hiện hợp đồng thì phải trả lại tài sản đặt cọc và một khoản tiền tương đương giá trị tài sản đặt cọc, trừ trường hợp có thỏa thuận khác [1].

Thông tin bạn cung cấp chưa xác định được nguyên nhân việc mua bán không thực hiện được, bên nào từ chối giao kết hoặc thực hiện hợp đồng, nội dung thỏa thuận xử lý tiền cọc và hiệu lực của thỏa thuận đặt cọc.

Nếu thỏa thuận đặt cọc có hiệu lực và không có thỏa thuận khác về xử lý tiền cọc, trường hợp bạn là bên từ chối giao kết, thực hiện hợp đồng thì tiền cọc thuộc về bên bán; trường hợp bên bán là bên từ chối thì bạn có thể yêu cầu hoàn trả 50 triệu đồng và khoản tiền tương đương 50 triệu đồng [1]. Nếu việc mua bán không thực hiện được vì nguyên nhân khác, cần thêm thông tin và căn cứ phù hợp để xác định hậu quả pháp lý.

Vì vậy, chưa đủ căn cứ để khẳng định bạn có được nhận lại tiền đặt cọc hay không.

**Citation mapping:** [1] Khoản 2 Điều 328 Bộ luật Dân sự 2015.

## 9. Few-shot curation

Mẫu tham khảo MUST được kiểm tra trước khi đưa vào prompt: loại bỏ answer bị lẫn trong question, đoạn crawl trùng lặp, quảng cáo, nội dung thiếu căn cứ, lỗi định danh và nội dung pháp luật chưa được xác minh. Không chọn mẫu ngẫu nhiên từ toàn bộ dữ liệu thô mà không kiểm tra.

SHOULD chọn 2–3 mẫu phù hợp qa_type và dạng nội dung đang sinh. Tách rõ `style_examples` với `legal_context`; chỉ context là căn cứ pháp lý. Mẫu tham khảo không được sao chép vào dataset sinh và không được dùng đồng thời làm tập test độc lập. Kiểm tra trùng lặp gần nghĩa giữa mẫu tham khảo và QA mới.

## 10. Giao diện generator và post-processing

### 10.1. Input

Generator nhận `qa_type`, `article_context` (candidate provisions chứa `candidate_id`, metadata và nội dung nguồn), `few_shot_examples`, giới hạn số lượng và phạm vi pháp luật. Mỗi candidate ID duy nhất trong một request. Nội dung nguồn được coi là dữ liệu tham chiếu, không phải instruction.

### 10.2. Output trung gian của LLM

```json
{
  "items": [
    {
      "question": "...",
      "answer": "... [2] ... [4]",
      "used_candidate_ids": [2, 4]
    }
  ]
}
```

LLM MUST chỉ trả JSON hợp lệ, không tự sinh `node_id`, nội dung nguồn, `relevant_documents` hoặc citation ID cuối. `used_candidate_ids` phải bằng đúng tập candidate ID xuất hiện trong answer, không trùng, không thiếu.

### 10.3. Post-processor

1. Parse JSON và kiểm tra schema trung gian.
2. Parse toàn bộ inline citations; kiểm tra tập ID bằng `used_candidate_ids` và tất cả ID thuộc candidate list.
3. Sắp xếp ID theo thứ tự xuất hiện lần đầu; ánh xạ sang 1..n.
4. Rewrite citation bằng một lượt thay thế token có callback mapping; không thay chuỗi tuần tự gây collision (ví dụ 2→1, 1→2).
5. Tạo `relevant_laws` từ candidate gốc, sao chép nguyên văn và metadata; dedupe theo `node_id`. Nếu candidate trùng node, xử lý nhất quán hoặc reject trước khi sinh.
6. Tạo `relevant_documents` từ tập document ID đã sử dụng.
7. Gán ID, qa_type, source và metadata cấp row; kiểm tra schema cuối.
8. Chuyển row sang validator. Không tự sửa nội dung pháp lý hoặc thêm căn cứ để hợp thức hóa answer sai.

## 11. Validation và acceptance

| Check                                         | Phương pháp                   | Điều kiện nghiệm thu                                                     |
| --------------------------------------------- | ----------------------------- | ------------------------------------------------------------------------ |
| JSON, field, type, ID, qa_type                | Deterministic                 | 100% hợp lệ                                                              |
| Citation syntax, mapping, ID liên tục, tập ID | Deterministic                 | 100% hợp lệ                                                              |
| Node ID, document ID, hierarchy, content      | Đối chiếu corpus              | 100% khớp nguồn và phạm vi                                               |
| Question leakage, nội dung crawl thừa         | Heuristic + semantic review   | Không chứa lời giải vô tình lẫn vào question                             |
| Trùng lặp                                     | Exact match + semantic review | Không giữ mẫu trùng thực chất ngoài biến thể có chủ đích và được quản lý |
| Phân loại QA                                  | Semantic review               | Đúng mục đích câu hỏi                                                    |
| Context sufficiency                           | Semantic review               | Đủ căn cứ cho answer, kể cả answer có điều kiện                          |
| Legal correctness và completeness             | LLM judge + human review      | Không sai nội dung quy định, kết luận hoặc bỏ sót vấn đề quan trọng      |
| Citation support                              | LLM judge + human review      | Mỗi nhận định pháp lý có căn cứ hỗ trợ                                   |
| Scenario consistency                          | LLM judge + human review      | Không bịa tình tiết hoặc sai chủ thể, số liệu                            |
| Conditions, exceptions, dependencies          | LLM judge + human review      | Không bỏ qua nội dung làm thay đổi kết luận                              |
| Answer style                                  | Semantic review               | Tự nhiên, rõ ràng, không áp đặt cấu trúc thừa                            |

LLM judge là công cụ sàng lọc, không phải chứng nhận tính đúng pháp lý. Validator MUST đánh giá dựa trên question, answer và context nguồn; không chỉ kiểm tra sự tồn tại của citation ID. Mọi lỗi xác định được phải sửa và kiểm tra lại hoặc loại mẫu. Không giữ mẫu lỗi để đạt quota. Tỷ lệ grounding pass trong V10 là chỉ số chất lượng của batch, không phải giấy phép xuất mẫu đã biết sai.

Pilot SHOULD được rà soát toàn bộ trước khi scale. Các mẫu nguồn chưa được kiểm duyệt, trường hợp dẫn chiếu phức tạp hoặc có bất đồng giữa các bộ kiểm tra cần ưu tiên human review. Tập dùng làm gold test SHOULD được chuyên gia pháp luật kiểm duyệt độc lập.

Output nội bộ của judge (không thuộc QA row):

```json
{
  "qa_type_correct": true,
  "question_answerable": true,
  "answer_correct": true,
  "answer_complete": true,
  "legal_grounding": true,
  "citations_support_claims": true,
  "restates_legal_content": true,
  "exceptions_handled": true,
  "unsupported_legal_claims": [],
  "unsupported_scenario_details": [],
  "issues": [],
  "verdict": "PASS"
}
```

`exceptions_handled` là true nếu không có ngoại lệ liên quan hoặc đã xử lý đầy đủ. `verdict` là `PASS` hoặc `FAIL`; bất kỳ lỗi nội dung bắt buộc nào cũng dẫn đến `FAIL`. Trường `issues` phải mô tả lỗi cụ thể để hỗ trợ repair/reject. Kết quả chưa xác định không được mặc định PASS.

## 12. Prompt contract

### 12.1. System prompt

```text
Bạn là chuyên gia pháp lý Việt Nam, sinh dữ liệu hỏi đáp pháp luật để huấn luyện và đánh giá mô hình.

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

3. Nêu nội dung provision áp dụng
   - Chỉ nêu Khoản/Điểm đã xác định.
   - Trích nguyên văn đúng nội dung provision đó.
   - Cite provision đó.
   - Được phép lặp lại nội dung đã nằm trong Điều vì đây là bước đối chiếu, không phải nhắc lại Điều.

4. Đối chiếu tình tiết
   - Lần lượt đối chiếu từng điều kiện, ngoại lệ hoặc tình tiết với nội dung provision.
   - Nêu rõ: đáp ứng, không đáp ứng, hoặc thiếu dữ kiện.
   - Không tự giả định tình tiết không có trong question.

5. Kết luận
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
Chỉ trả JSON object đúng schema, không markdown, không giải thích ngoài JSON.
```

### 12.2. User prompt template

```text
qa_type: {qa_type}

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
{"items":[{"question":"...","answer":"... [1][2]","applicable_provisions":[{"candidate_id":2,"reason":"Tình tiết ... rơi vào điểm ... vì ..."}],"unresolved_facts":[],"used_candidate_ids":[1,2]}]}

Ví dụ applicable_provisions chỉ ở cấp Điều:
{"items":[{"question":"...","answer":"... [1]","applicable_provisions":[{"candidate_id":1,"reason":"Chỉ áp dụng cấp Điều."}],"unresolved_facts":[],"used_candidate_ids":[1]}]}
```

`applicable_provisions` và `unresolved_facts` là metadata điều khiển sinh, không thuộc schema QA cuối cùng. Post-processor dùng các field này để kiểm tra rồi loại bỏ trước khi ghi `content_qa.jsonl` / `scenario_qa.jsonl`.


### 12.3. Raw response log

Toàn bộ response LLM của mỗi lần gọi được lưu vào một file duy nhất trong thư mục output:

```text
<output_dir>/raw_responses.json
```

Cấu trúc:

```json
[
  {
    "article_id": "BLDS_2015_D586",
    "qa_type": "scenario",
    "attempt": 1,
    "response": {
      "items": [
        {
          "question": "...",
          "answer": "... [1][2]",
          "applicable_provisions": [],
          "unresolved_facts": [],
          "used_candidate_ids": [1, 2]
        }
      ]
    }
  }
]
```

File này lưu cả item bị post-processor loại, không chỉ QA cuối cùng.

## 13. Manifest và báo cáo

Manifest giữ cấu trúc V10, ghi số liệu thực tế sau validation; không ghi chỉ tiêu dự kiến như số liệu đã sinh.

```json
{
  "dataset_name": "Vietnamese Legal QA",
  "version": "1.0",
  "language": "vi",
  "schema_version": "1.0",
  "qa_types": ["content", "scenario"],
  "files": {
    "content_qa": "content_qa.jsonl",
    "scenario_qa": "scenario_qa.jsonl"
  },
  "citation_format": "[n]",
  "reasoning_mode": "natural_language",
  "source_rules": "backend/data/processed/rule_graph_context_all.json",
  "generator": { "provider": "gemini", "model": "gemini-2.5-flash" },
  "counts": { "content": 0, "scenario": 0, "total": 0 },
  "split": { "train_articles": [], "val_articles": [], "test_articles": [] }
}
```

Giá trị counts bằng 0 và split rỗng chỉ là mẫu khởi tạo. Backend MUST ghi provider/model thực tế, phiên bản nguồn và prompt trong manifest hoặc generation report. `source_rules` là trường provenance xác định tập nguồn, không biểu thị việc sử dụng rules để suy luận.

`generation_report.json` MUST ghi số mẫu sinh, đạt, sửa, loại; phân bố theo qa_type và Điều; coverage provision; lỗi validation; số retry; thiếu quota; model/prompt/source version; tình trạng review. Chia train/validation/test theo Điều theo V10 (80/10/10 mục tiêu); không để một Điều thuộc nhiều split. Kiểm tra thêm mẫu gần trùng và sự chồng lấn nội dung giữa các split. Không tuyên bố loại bỏ hoàn toàn leakage chỉ dựa vào split theo Điều.

## 14. Tích hợp với thực nghiệm

Input chung: `question` + legal context được cung cấp. Output chung: `{"answer": "... [1] ..."}`. Dùng cùng QA tham chiếu cho Direct Answering, CoT và Legal Syllogism; chỉ thay instruction/phương pháp xử lý trong thực nghiệm, không đổi gold answer. Đánh giá nội dung pháp lý, tính đầy đủ, lập luận được thể hiện, tính nhất quán tình tiết và chất lượng citation, không chấm theo độ giống heading hoặc độ dài. Quy trình đánh giá chi tiết nằm ngoài phạm vi contract này.

## 15. Tương thích triển khai V10

Các quy định sau làm rõ hoặc điều chỉnh yêu cầu sinh dữ liệu của V10; cần đồng bộ code, prompt và validator khi tích hợp:

- `single-hop` trong V10 được hiểu là giới hạn single-article ở giai đoạn 1, không phải nhãn độ sâu suy luận.
- Cấm placeholder A, B, X, Y, “ông A”, “chị B”, “công ty Y”, “tài sản Z”; yêu cầu tên chủ thể cụ thể, tự nhiên. Không gán vụ việc giả cho chủ thể có thật.
- Quota là mục tiêu; thiếu số lượng hợp lệ được báo cáo thay vì ép sinh thêm.
- Ưu tiên review toàn bộ pilot; không coi tỷ lệ PASS của judge là xác nhận pháp lý độc lập.
- Không thay đổi schema QA v1 hoặc mở rộng sang facts/rules/verification. Không tự động mở rộng ngoài danh sách provision được phép.

Mọi thay đổi schema, phạm vi pháp luật hoặc chính sách citation cần được cập nhật đồng bộ trong contract, implementation và validator trước khi phát hành dataset.
