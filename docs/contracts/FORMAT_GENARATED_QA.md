Hiện tại chúng ta chỉ tập trung xây dựng **Legal QA Dataset phục vụ suy luận ngôn ngữ tự nhiên dựa trên căn cứ pháp luật**, chưa sử dụng structured facts, rules hay symbolic verification.

Dựa trên mẫu trả lời của chuyên gia pháp lý LuatVietnam mà bạn cung cấp, tôi đề xuất **giữ cách trả lời tự nhiên của chuyên gia**, không ép câu trả lời thành tam đoạn luận cứng nhắc, không bắt buộc chia từng điều luật thành một mục riêng.

# **1. Phân loại câu hỏi pháp luật**

Có hai nhóm câu hỏi chính.

| Đặc điểm            | Content QA                    | Scenario QA                                                  |
| ------------------- | ----------------------------- | ------------------------------------------------------------ |
| Mục đích            | Tìm hiểu quy định pháp luật   | Giải quyết tình huống pháp lý                                |
| Câu hỏi             | Pháp luật quy định gì?        | Với tình huống này, quyền, nghĩa vụ và hệ quả pháp lý là gì? |
| Tình tiết cụ thể    | Không bắt buộc                | Có                                                           |
| Xử lý               | Giải thích, tổng hợp quy định | Phân tích, đối chiếu và áp dụng quy định                     |
| Nhiều điều luật     | Có thể                        | Có thể                                                       |
| Multi-hop           | Có thể                        | Có thể                                                       |
| Ngoại lệ, dẫn chiếu | Có thể                        | Có thể                                                       |
| Inline citations    | Bắt buộc                      | Bắt buộc                                                     |

Ví dụ, câu hỏi về điều kiện kết hôn theo pháp luật là Content QA. Câu hỏi hai người có độ tuổi cụ thể có được kết hôn không là Scenario QA.

Không cần tách Single-hop và Multi-hop thành hai schema khác nhau. Đó là đặc điểm về độ phức tạp suy luận, không phải loại format câu trả lời.

# **2. Học cấu trúc trả lời từ chuyên gia pháp lý**

Trong mẫu LuatVietnam bạn gửi, chuyên gia trả lời theo trình tự:

| Thành phần                  | Nội dung trong câu trả lời gốc                            |
| --------------------------- | --------------------------------------------------------- |
| Căn cứ pháp luật            | Khoản 1 và khoản 2 Điều 466 BLDS                          |
| Nội dung quy định           | Nghĩa vụ trả tài sản vay và trường hợp được trả bằng tiền |
| Căn cứ hướng dẫn bổ sung    | Công văn số 250/TANDTC-PC                                 |
| Áp dụng tình huống          | Khoản vay bằng vàng nên xử lý nghĩa vụ trả vàng           |
| Ngoại lệ                    | Trường hợp có thỏa thuận khác                             |
| Giải quyết vấn đề tiếp theo | Quy đổi vàng để tính án phí và xử lý lãi chậm trả         |

Điểm đáng học ở đây là chuyên gia **tổ chức câu trả lời theo vấn đề pháp lý mà người dùng hỏi**, không phải theo số lượng điều luật.

Một đoạn lập luận có thể sử dụng nhiều căn cứ. Một căn cứ cũng có thể được sử dụng lại trong nhiều đoạn lập luận.

Do đó, chỉ cần thống nhất `answer` là một string chứa nội dung trả lời tự nhiên và inline citations.

# **3. Cấu trúc dataset chính thức đề xuất**

Chọn **A — Hai file riêng, mỗi row vẫn có&#x20;**`qa_type`.

```
dataset/
├── content_qa.jsonl
├── scenario_qa.jsonl
└── manifest.json
```

Cả hai file sử dụng cùng schema.

| Field                | Data type   | Bắt buộc | Ý nghĩa                             |
| -------------------- | ----------- | -------- | ----------------------------------- |
| `id`                 | String      | ✓        | ID duy nhất của mẫu QA              |
| `qa_type`            | Enum        | ✓        | `content` hoặc `scenario`           |
| `question`           | String      | ✓        | Câu hỏi pháp luật                   |
| `answer`             | String      | ✓        | Gold Answer có inline citations     |
| `relevant_documents` | Array       | ✓        | Các văn bản được sử dụng            |
| `relevant_laws`      | Array       | ✓        | Nội dung pháp luật làm căn cứ       |
| `category`           | String      | ✓        | Chủ đề pháp luật                    |
| `source`             | String      | ✓        | Nguồn dữ liệu                       |
| `url`                | String/null | —        | URL nguồn câu hỏi, câu trả lời      |
| `title`              | String      | —        | Tiêu đề                             |
| `collected_at_utc`   | String/null | —        | Thời điểm thu thập                  |
| `raw_answer`         | String      | —        | Câu trả lời gốc trước khi chuẩn hóa |

Trong giai đoạn này **không đưa vào dataset** các trường `facts`, `rules`, `predicate_verification`, `condition_verification` hay `rule_verification`.

## **Schema JSON mẫu**

```
{
  "id": "QA_000001",
  "qa_type": "content",
  "category": "Dân sự",
  "source": "synthetic",
  "question": "...",
  "answer": "... [1] ... [2]",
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
      "node_id": "BLDS_2015_D466_K1",
      "citation": "khoản 1 Điều 466 Bộ luật Dân sự 2015",
      "hierarchy": {
        "article": "466",
        "clause": "1",
        "point": null,
        "section": "4",
        "subsection": null,
        "part": "thứ ba",
        "chapter": "XVI"
      },
      "content": "..."
    }
  ]
}
```

Giữ nguyên cấu trúc `relevant_laws` hiện tại của bạn. Không cần tạo thêm `gold_citations` vì `citation_id` đã được ánh xạ trực tiếp với `node_id` trong `relevant_laws`.

# **4. Format Answer theo từng loại câu hỏi**

## **4.1. Content QA**

Mục tiêu là giải thích chính xác và đầy đủ nội dung quy định pháp luật.

Cấu trúc linh hoạt:

**Legal Basis**

Nêu rõ căn cứ pháp luật.

**Legal Explanation**

Trình bày nội dung quy định, điều kiện, quyền, nghĩa vụ và ngoại lệ có liên quan.

**Summary (Optional)**

Tổng hợp câu trả lời nếu cần thiết.

Không cần tạo tình huống giả định để thực hiện tam đoạn luận.

### **Mẫu Content QA 01 — Một quy định**

Question

**Pháp luật quy định như thế nào về nghĩa vụ trả nợ của bên vay tài sản?**

Answer

Theo khoản 1 Điều 466 Bộ luật Dân sự 2015, bên vay tài sản có nghĩa vụ trả nợ như sau: [1]

- Nếu tài sản vay là tiền, bên vay phải trả đủ tiền khi đến hạn.
- Nếu tài sản vay là vật, bên vay phải trả vật cùng loại, đúng số lượng và chất lượng, trừ trường hợp có thỏa thuận khác.

[1]

**Khoản 1 Điều 466 Bộ luật Dân sự 2015**

BLDS_2015_D466_K1

Xem nội dung điều luật&#x20;

### **Mẫu Content QA 02 — Nhiều quy định và ngoại lệ**

Question

**Bên vay tài sản là vật có được trả nợ bằng tiền thay vì trả lại vật đã vay không?**

Answer

Theo khoản 1 Điều 466 Bộ luật Dân sự 2015, nếu tài sản vay là vật thì bên vay phải trả vật cùng loại, đúng số lượng và chất lượng, trừ trường hợp có thỏa thuận khác. [1]

Tuy nhiên, khoản 2 Điều 466 quy định trường hợp bên vay không thể trả vật thì có thể trả bằng tiền nếu được bên cho vay đồng ý. Số tiền được xác định theo trị giá của vật đã vay tại địa điểm và thời điểm trả nợ. [2]

Như vậy, bên vay không thể tự ý thay thế nghĩa vụ trả vật bằng nghĩa vụ trả tiền nếu không đáp ứng các điều kiện nêu trên. [1][2]

Căn cứ pháp luật

[1]

**Khoản 1 Điều 466 Bộ luật Dân sự 2015**

BLDS_2015_D466_K1

[2]

**Khoản 2 Điều 466 Bộ luật Dân sự 2015**

BLDS_2015_D466_K2

## **4.2. Scenario QA**

Mục tiêu là giải quyết một hoặc nhiều vấn đề pháp lý phát sinh từ tình huống cụ thể.

**Legal Basis**

Xác định căn cứ và trình bày nội dung quy định liên quan.

**Legal Analysis & Application**

Đối chiếu tình tiết với quy định, giải thích quyền, nghĩa vụ, điều kiện và ngoại lệ.

**Legal Conclusion**

Trả lời trực tiếp vấn đề người dùng hỏi.

Nếu có nhiều vấn đề pháp lý, có thể lặp lại quá trình trên cho từng vấn đề. Không bắt buộc mỗi thành phần phải trở thành một heading riêng.

### **Mẫu Scenario QA 01 — Áp dụng trực tiếp**

Question

**Anh A cho anh B vay 10 cây vàng. Khi đến hạn trả nợ, anh B muốn trả bằng tiền nhưng anh A không đồng ý. Hai bên không có thỏa thuận khác về phương thức trả nợ. Anh B có được trả bằng tiền không?**

Answer

Theo khoản 1 Điều 466 Bộ luật Dân sự 2015, trường hợp tài sản vay là vật thì bên vay phải trả vật cùng loại, đúng số lượng và chất lượng, trừ trường hợp có thỏa thuận khác. [1]

Khoản 2 Điều 466 của Bộ luật này quy định trường hợp bên vay không thể trả vật thì có thể trả bằng tiền theo trị giá của vật đã vay tại địa điểm và thời điểm trả nợ, nếu được bên cho vay đồng ý. [2]

Trong tình huống trên, tài sản anh B vay là vàng, hai bên không có thỏa thuận khác về phương thức trả nợ và anh A không đồng ý nhận tiền thay cho vàng.

Do đó, anh B không thể tự ý quy đổi vàng thành tiền để thực hiện nghĩa vụ trả nợ mà phải trả vàng cùng loại, đúng số lượng và chất lượng theo quy định nêu trên. [1][2]

### **Mẫu Scenario QA 02 — Thiếu thông tin và kết luận có điều kiện**

Question

**Chị A cho chị B vay 5 cây vàng. Đến hạn trả nợ, chị B không thể trả vàng và muốn thanh toán bằng tiền. Pháp luật giải quyết trường hợp này như thế nào?**

Answer

Theo khoản 1 Điều 466 Bộ luật Dân sự 2015, bên vay tài sản là vật phải trả vật cùng loại, đúng số lượng và chất lượng, trừ trường hợp có thỏa thuận khác. [1]

Theo khoản 2 Điều 466, trường hợp bên vay không thể trả vật thì có thể trả bằng tiền theo trị giá của vật đã vay tại địa điểm và thời điểm trả nợ, nếu được bên cho vay đồng ý. [2]

Trong trường hợp của chị B, do chị B không thể trả vàng nên có thể xem xét việc thanh toán bằng tiền. Tuy nhiên, tình huống chưa cho biết chị A có đồng ý với phương thức trả nợ này hay không.

Nếu chị A đồng ý, chị B có thể trả bằng tiền theo trị giá của 5 cây vàng tại địa điểm và thời điểm trả nợ. [2]

Nếu chị A không đồng ý và không có thỏa thuận khác, chị B vẫn có nghĩa vụ trả vàng theo quy định tại khoản 1 Điều 466 Bộ luật Dân sự 2015. [1][2]

Vì vậy, chưa đủ thông tin để khẳng định chị B được thanh toán khoản vay bằng tiền.

Bốn mẫu trên được tôi xây dựng từ hai khoản luật trong dữ liệu bạn cung cấp, không phải các QA độc lập được thu thập từ chuyên gia.

# **5. Phát hiện vấn đề trong mẫu dataset LuatVietnam của bạn**

Mẫu bạn gửi có một lỗi quan trọng cần xử lý trước khi sinh dataset hàng loạt.

Trong `answer` có sử dụng ba căn cứ:

| Căn cứ được sử dụng                      | Có trong relevant_laws |
| ---------------------------------------- | ---------------------- |
| Khoản 1 Điều 466 BLDS 2015               | ✓                      |
| Khoản 2 Điều 466 BLDS 2015               | ✓                      |
| Công văn số 250/TANDTC-PC ngày 28/4/2026 | ✗                      |

Các nhận định về việc quy đổi vàng thành tiền để tính án phí và nghĩa vụ trả lãi chậm thực hiện nghĩa vụ đang dựa vào Công văn được nhắc đến trong câu trả lời gốc.

Nhưng Công văn này không có trong `relevant_documents` và `relevant_laws`.

Nếu đem dữ liệu này đi train hoặc đánh giá, mô hình sẽ nhận hai khoản Điều 466 nhưng Gold Answer lại yêu cầu trả lời những nội dung không được cung cấp đầy đủ trong context.

**Đây là lỗi Grounding của dataset.**

Có hai cách xử lý hợp lệ:

| Phương án               | Xử lý                                                                                                 |
| ----------------------- | ----------------------------------------------------------------------------------------------------- |
| Bổ sung căn cứ          | Thu thập và xác minh nội dung Công văn, thêm citation `[3]` tương ứng                                 |
| Giới hạn phạm vi corpus | Loại mẫu khỏi tập QA chuẩn hoặc biên tập lại cả câu hỏi và câu trả lời để chỉ sử dụng hai khoản đã có |

Không được tự gắn `[1]` hoặc `[2]` cho các nhận định về án phí và lãi chậm trả chỉ để đảm bảo mỗi đoạn văn có citation.

Tôi chưa xác minh độc lập nội dung hoặc sự tồn tại của Công văn được nhắc trong mẫu. Vì vậy, chưa thể xem mẫu này là một QA đã được kiểm chứng đầy đủ.

# **6. Quy định về Citation ID**

Đây là quy tắc bắt buộc khi sinh cả hai loại QA.

| Quy tắc                                | Ví dụ                                           |
| -------------------------------------- | ----------------------------------------------- |
| Mỗi căn cứ có một citation ID          | `[1]`                                           |
| Nhiều căn cứ cùng hỗ trợ một nhận định | `[1][2]`                                        |
| Sử dụng lại căn cứ                     | Dùng lại ID cũ                                  |
| Trích dẫn đúng cấp độ                  | Khoản 1 Điều 466, không chỉ Điều 466            |
| Citation ID phải tồn tại               | Không được sinh `[3]` nếu context không có ID 3 |
| Trích dẫn phải hỗ trợ nội dung         | Không gắn citation tùy tiện                     |
| Không bỏ sót căn cứ ngoài corpus       | Bổ sung hoặc đánh dấu mẫu chưa hợp lệ           |

Khi render UI, chỉ cần ánh xạ:

```
[1]
  → relevant_laws[citation_id = 1]
  → citation
  → content
  → node_id
```

Khi đánh giá retrieval hoặc citation giữa các phương pháp, nên so sánh bằng `node_id`, không chỉ bằng số citation, bởi citation ID có thể khác nhau khi thứ tự context thay đổi.

# **7. Quy tắc sinh câu trả lời chung**

| Yêu cầu                                     | Content QA | Scenario QA |
| ------------------------------------------- | ---------- | ----------- |
| Nêu rõ điều, khoản, điểm và văn bản         | ✓          | ✓           |
| Trình bày nội dung quy định liên quan       | ✓          | ✓           |
| Inline citations                            | ✓          | ✓           |
| Giải thích quy định                         | ✓          | ✓           |
| Áp dụng vào tình tiết                       | —          | ✓           |
| Xử lý ngoại lệ liên quan                    | ✓          | ✓           |
| Không tự bổ sung tình tiết                  | ✓          | ✓           |
| Kết luận có điều kiện khi thiếu thông tin   | Khi cần    | Khi cần     |
| Bắt buộc tam đoạn luận                      | —          | —           |
| Bắt buộc chia từng điều luật thành từng mục | —          | —           |

Không cần sao chép toàn văn điều luật vào answer nếu chỉ một phần quy định liên quan đến câu hỏi. Tuy nhiên, `relevant_laws.content` phải giữ nguyên nội dung pháp luật ở đúng cấp độ trích dẫn.

# **8. Prompt sinh dataset**

Đây là prompt chung có thể sử dụng cho cả Content QA và Scenario QA.

# Legal QA Dataset Generation

Bạn là chuyên gia pháp luật Việt Nam, có nhiệm vụ tạo dữ liệu Question–Answer dựa trên các căn cứ pháp luật được cung cấp.

## Input

- `qa_type`: content hoặc scenario.
- `legal_context`: Danh sách các quy định pháp luật, nội dung nguyên văn, document_id, node_id và citation_id.
- `examples`: Các mẫu QA tham khảo cách viết câu hỏi và câu trả lời.

## Question Generation

Nếu `qa_type = content`:

- Tạo câu hỏi tìm hiểu, giải thích hoặc tổng hợp nội dung quy định pháp luật.
- Câu hỏi có thể liên quan đến quyền, nghĩa vụ, điều kiện, thủ tục, ngoại lệ hoặc hậu quả pháp lý.

Nếu `qa_type = scenario`:

- Tạo câu hỏi tình huống thực tế, có chủ thể và tình tiết cụ thể.
- Câu hỏi yêu cầu xác định quyền, nghĩa vụ, hành vi vi phạm, khả năng áp dụng quy định hoặc hậu quả pháp lý.
- Có thể yêu cầu giải quyết nhiều vấn đề pháp lý trong cùng một tình huống.
- Không tự bổ sung các tình tiết chưa được nêu khi trả lời.

## Answer Generation

- Viết câu trả lời tự nhiên, chuyên nghiệp, theo phong cách tư vấn của chuyên gia pháp luật.
- Nêu rõ căn cứ pháp luật gồm điều, khoản, điểm và tên văn bản.
- Trình bày nội dung quy định liên quan đến câu hỏi.
- Đối với Scenario QA, phân tích và đối chiếu tình tiết với quy định để đưa ra kết luận pháp lý.
- Xem xét các điều kiện, ngoại lệ và quy định dẫn chiếu nếu có liên quan.
- Nếu có nhiều vấn đề pháp lý, giải quyết lần lượt theo trình tự logic.
- Nếu thiếu thông tin, trình bày kết luận có điều kiện hoặc nêu rõ chưa đủ căn cứ kết luận.
- Không bịa đặt quy định pháp luật, tình tiết hoặc căn cứ ngoài legal_context.
- Không bắt buộc sử dụng các heading hoặc cấu trúc tam đoạn luận cố định.

## Citation Requirements

- Mọi nhận định dựa trên quy định pháp luật phải có citation tương ứng dưới dạng [1], [2],...
- Sử dụng đúng citation_id được cung cấp.
- Có thể sử dụng nhiều citations cho cùng một nhận định.
- Không tạo citation_id không tồn tại.
- Không trích dẫn quy định không hỗ trợ nhận định.
- Không sử dụng căn cứ pháp luật ngoài legal_context.

## Output

Trả về JSON hợp lệ gồm:

- id
- qa_type
- category
- question
- answer
- relevant_documents
- relevant_laws

Giữ nguyên document_id, node_id, hierarchy và nội dung nguyên văn của các quy định pháp luật được sử dụng.

Không sinh structured facts, formalized rules hoặc verification results.

# **9. Manifest**

```
{
  "dataset_name": "Vietnamese Legal QA",
  "version": "1.0",
  "language": "vi",
  "schema_version": "1.0",
  "qa_types": [
    "content",
    "scenario"
  ],
  "files": {
    "content_qa": "content_qa.jsonl",
    "scenario_qa": "scenario_qa.jsonl"
  },
  "citation_format": "[n]",
  "reasoning_mode": "natural_language"
}
```

# **10. Sử dụng dataset để thực nghiệm sau này**

Cả Content QA và Scenario QA đều sử dụng chung input/output.

**Content QA**

Hiểu và giải thích pháp luật

**Scenario QA**

Suy luận và áp dụng pháp luật

Question + Context Laws

LLM

Natural Language Reasoning

Answer + Inline Citations

Sau này khi nghiên cứu phương pháp Facts + Rules + Verification, có thể xây dựng annotation bổ sung trên tập Scenario QA mà không cần thay đổi toàn bộ dataset hiện tại.

**Chốt lại:** Hai file dataset, một schema chung, một câu trả lời chuẩn cho mỗi câu hỏi, trích dẫn `[1]...[n]` và ánh xạ tới căn cứ pháp luật cụ thể. Câu trả lời theo phong cách chuyên gia pháp lý, linh hoạt về bố cục nhưng chặt chẽ về nội dung, căn cứ và việc áp dụng luật.

Giới hạn hiện tại là chúng ta mới phân tích một mẫu QA thực tế do bạn cung cấp. Trước khi sinh hàng loạt, nên đối chiếu thêm các mẫu chuyên gia thuộc nhiều dạng như nhiều vấn đề pháp lý, nhiều văn bản, ngoại lệ và thiếu thông tin để bảo đảm prompt không bị thiên lệch theo một kiểu câu trả lời duy nhất.
