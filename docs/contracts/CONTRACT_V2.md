# CONTRACT_V2 — Input/Output từng bước và message kết quả của hỏi đáp QA, hợp động nội bộ của backend (FastAPI và model)

> Trạng thái: contract hiện hành V2 cho runtime QA.
> Đi kèm `FLOW_V2.md` (luồng hoạt động). `FLOW_V1.md` giữ nguyên làm snapshot lịch sử.
> Mọi agent/dev phải đọc file này trước khi sửa flow, dataset, prompt hoặc API V2.

## 1. Phạm vi

Contract quy định:

- API `/qa/ask` (stream) và `/qa/ask/sync` (sync).
- Input/output của từng bước trong flow.
- Schema message của 3 task.
- Cách khởi tạo message từ prompt.
- Schema verification và payload gửi LLM.
- Run record và dataset row.

Không quy định:

- Cài đặt nội bộ Neo4j/Qdrant.
- Hạ tầng, CI/CD, UI.
- Chi tiết thuật toán rerank.

## 2. Quy ước chung

- `contract_version = "2.0"`.
- Enum kỹ thuật dùng tiếng Anh, chỉ tồn tại trong run record/trace.
- LLM chỉ nhận tiếng Việt; cấm `rule_id`, `fact_id`, predicate name, enum, `status`, `result`.
- Trích dẫn pháp lý dùng `[n]` từ `LEGAL_CONTEXT`.
- HTTP status = `status_code` trong body.
- 5xx không lộ chi tiết nội bộ.

## 3. API

### 3.1. Request

```json
{
  "input": "Câu hỏi hoặc tình huống pháp lý",
  "mode": "content"
}
```

| Trường  | Kiểu                    | Bắt buộc | Ràng buộc          |
| ------- | ----------------------- | -------- | ------------------ |
| `input` | string                  | Có       | `min_length = 1`   |
| `mode`  | `content` \| `scenario` | Không    | Mặc định `content` |

### 3.2. Response thành công — sync

```json
{
  "success": true,
  "status_code": 200,
  "message": "Thành công",
  "result": {
    "run_id": "20261216_101500_ab12cd34",
    "input": "...",
    "mode": "content",
    "answer": "...",
    "relevant_laws": [],
    "relevant_documents": [],
    "citations": [],
    "usage": {
      "latency": 1.234,
      "latency_ms": 1234.0
    }
  }
}
```

### 3.3. Response lỗi

```json
{
  "success": false,
  "status_code": 400,
  "message": "Dữ liệu đầu vào không hợp lệ.",
  "path": "/api/v1/qa/ask/sync",
  "errors": ["input không được rỗng"]
}
```

### 3.4. Mã lỗi

```text
VALIDATION_ERROR
INVALID_MODE
RETRIEVAL_ERROR
RULE_RETRIEVAL_ERROR
FACT_EXTRACTION_FAILED
VERIFICATION_ERROR
LLM_PROVIDER_ERROR
LLM_TIMEOUT
CITATION_INVALID
FORMAT_INVALID
INTERNAL_ERROR
```

## 4. Bước 1 — Retrieval

### 4.1. Input

```python
retrieval_service.retrieve_mixed(
    query_text=normalize_text(input),
    top_k=config_data.retrieval_top_k,
    config_data=config_data,
)
```

### 4.2. Output

```json
{
  "input": "...",
  "relevant_laws": [],
  "relevant_documents": [],
  "final_relevant_laws": [],
  "flattened_with_descendants": [],
  "reranked_laws": []
}
```

| Key                          | Ý nghĩa                      | Consumer                       |
| ---------------------------- | ---------------------------- | ------------------------------ |
| `input`                      | Câu hỏi đã normalize         | trace                          |
| `relevant_laws`              | Điều gốc, chưa flat          | run record `raw_relevant_laws` |
| `final_relevant_laws`        | Kết quả cuối sau flat/rerank | RAG, rule retrieval            |
| `relevant_documents`         | Văn bản đã format            | client                         |
| `flattened_with_descendants` | Debug                        | run record                     |
| `reranked_laws`              | Debug                        | run record                     |

`final_relevant_laws` là nguồn duy nhất để build `LEGAL_CONTEXT`. Mỗi item có tối thiểu:

```json
{
  "node_id": "...",
  "citation": "Khoản 1 Điều 117 Bộ luật Dân sự 2015",
  "citation_id": 1,
  "content": "...",
  "relationships": []
}
```

### 4.3. `LEGAL_CONTEXT`

```python
format_legal_context(relevant_laws=final_relevant_laws)
```

Kết quả:

```text
[1] Khoản 1 Điều 117 Bộ luật Dân sự 2015
Nội dung: ...

[2] Điều 122 Bộ luật Dân sự 2015
Nội dung: ...
```

Quy tắc:

- Bỏ item thiếu `citation_id` hoặc `citation`.
- Không tự thêm căn cứ ngoài dữ liệu.
- `citation_id` là số nguyên, bắt đầu từ 1.

## 5. Bước 2 — Rule retrieval (scenario)

### 5.1. Input

```python
rule_service.retrieve_rules_with_stats(
    relevant_laws=final_relevant_laws,
)
```

### 5.2. Output

```python
(legal_rules: list[dict], stats: dict)
```

`stats`:

```json
{
  "relevant_law_count": 3,
  "article_count": 2,
  "rule_count": 5,
  "rule_ids": ["BLDS_D117_K1_01"],
  "truncated": false
}
```

Mỗi rule:

```json
{
  "id": "BLDS_D117_K1_01",
  "kind": "REQUIREMENT",
  "when": [],
  "unless": [],
  "then": [],
  "source": { "node_ids": [] },
  "extensions": { "article_label": "Khoản 1 Điều 117 Bộ luật Dân sự 2015" },
  "links": [],
  "meta": { "status": "VERIFIED" }
}
```

Quy tắc:

- `PENDING_REVIEW` vẫn dùng nhưng ghi vào `pending_rule_ids`.
- Không có rule → fallback QA thường.
- `truncated = true` phải ghi run record.

## 6. Bước 3 — Fact extraction (scenario)

### 6A. V2 — Fact extraction lịch sử (không dùng runtime)

### 6.1. Input cho bước

```json
{
  "input": "...",
  "rules": [],
  "predicate_names": []
}
```

`predicate_names` = `RuleService.collect_predicates(legal_rules)` (hợp của `when`, `unless`, `then`).

### 6.2. Input cho LLM

Khởi tạo message:

```python
task_cfg = TASK_REGISTRY[TaskId.LEGAL_FACT_EXTRACTION]
blocks = rule_service.render_extraction_schema(rules=legal_rules)
messages = MessageBuilder.create_messages_fact_extraction(
    task_config=task_cfg,
    input=input,
    predicates=blocks["predicates"],
    schema=blocks["schema"],
)
```

`RuleService.render_extraction_schema` uỷ quyền cho `FactExtractor.render_schema`.
`render_schema` trả hai khối text JSON (`predicates`, `schema`) theo union predicate
của các rule.

```python
{
    "predicates": json.dumps(predicate_specs, ensure_ascii=False, indent=2),
    "schema": json.dumps(schema, ensure_ascii=False, indent=2),
}
```

```python
predicate_specs = {
    name: {
        "type": spec["type"],
        "domain": spec["domain"],
        "description": spec["description"],
        "allowed_values": spec["allowed_values"],
    }
    for name in predicate_names
}
schema = {
    "facts": {name: "<value theo type/enum>" for name in predicate_names},
    "missing_facts": ["<predicate chưa xác định>"],
    "evidence": {name: "<trích dẫn ngắn từ input>" for name in predicate_names},
}
```

Quy tắc:

- `{predicates}` và `{schema}` là **text JSON** đã render, không phải dict.
- `MessageBuilder` gọi
  `.format(input=..., predicates=..., schema=..., few_shot=...)`.
- V2 lịch sử tách few-shot bên ngoài; runtime hiện hành nhúng few-shot trong `TaskConfig.user_prompt` (xem §9.3B).
- Không dùng `str.replace`, không `json.dumps` tại nơi gọi.
- Không có dòng `Rule đang xét`.

Thứ tự prompt: guidance → few-shot → PREDICATE → schema → INPUT.

Cấu trúc user prompt (nguyên văn template):

```text
TASK: LEGAL_FACT_EXTRACTION

Trích xuất dữ kiện thực tế từ INPUT theo PREDICATE.

- Chỉ sử dụng predicate được định nghĩa trong PREDICATE.
- Giá trị phải phù hợp với kiểu dữ liệu và miền giá trị.
- Chỉ trích xuất dữ kiện có căn cứ trong INPUT.
- Không giả định hoặc tự điền dữ kiện còn thiếu.
- Không suy diễn kết luận pháp lý.
- Không biến điều kiện pháp luật thành dữ kiện thực tế.
- Không xem một câu hỏi là sự xác nhận một dữ kiện.
- Evidence phải là đoạn văn bản trong INPUT thực sự
  hỗ trợ giá trị của predicate.
- Dữ kiện không xác định phải đưa vào missing_facts.

{few_shot}

Danh sách predicate được phép và mô tả (PREDICATE):
{predicates}

Schema JSON bắt buộc:
{schema}

INPUT:
{input}
```

V2 lịch sử: `{few_shot}` là few-shot cũ; runtime hiện hành không còn tách hằng số này.

### 6.3. Output LLM (raw)

```json
{
  "facts": { "predicate.name": true },
  "missing_facts": ["predicate.name"],
  "evidence": { "predicate.name": "đoạn bằng chứng trong INPUT" }
}
```

### 6.4. Output đã validate

```json
{
  "facts": { "predicate.name": true },
  "missing_facts": ["predicate.name"],
  "evidence": { "predicate.name": "đoạn bằng chứng trong INPUT" }
}
```

Quy tắc validate:

- Predicate phải nằm trong danh sách gửi đi.
- Value phải đúng kiểu của predicate.
- Evidence phải grounded trong input.
- Predicate vi phạm → chuyển sang `missing_facts`, không tự sửa thành fact.
- Predicate có evidence không grounded → loại khỏi `facts` và ghi vào
  `grounding_dropped`.
- Lỗi toàn bộ → `extraction_status = "failed"`, `facts = {}`.

Output đã validate bổ sung `grounding_dropped`:

```json
{
  "facts": { "predicate.name": true },
  "missing_facts": ["predicate.name"],
  "evidence": { "predicate.name": "đoạn bằng chứng trong INPUT" },
  "grounding_dropped": ["predicate.name"]
}
```

### 6.5. Ghi run record

```json
{
  "rule_ids": [],
  "predicate_names": [],
  "facts": {},
  "missing_facts": [],
  "evidence": {},
  "grounding_dropped": [],
  "prompt": "...",
  "raw_response": "...",
  "response_format": "...",
  "response_model": "...",
  "response_schema": {},
  "attempts": 1
}
```

`prompt` là prompt thực tế đã gửi, không phải template.

### 6B. V3 — Fact extraction mới (array + grounding chặt)

#### 6B.1. Mục tiêu / khác biệt V2

- V2 dùng `facts` object với đủ key predicate và `evidence` object riêng, dễ ép LLM điền đủ giá trị dù INPUT không nêu.
- V3 dùng `facts` dạng **array** các fact thực sự trích được; `[]` là hợp lệ.
- V3 không để LLM tự trả `missing_facts`; code tự tính sau validate.
- V3 kiểm tra evidence phải grounded trong INPUT và value phải đúng kiểu JSON native theo predicate catalog.
- Output đã normalize của V3 giữ tương thích hoàn toàn với format validated của V2 để verification, run record, SSE/API và prompt QA không phải đổi.

#### 6B.2. Response model V3

Model sinh động theo union predicate của rule:

```python
class ExtractedFact(BaseModel):
    predicate: Literal[tuple(predicate_names)]
    value: StrictBool | StrictInt | StrictFloat | StrictStr
    evidence: str

class FactExtractionResult(BaseModel):
    facts: list[ExtractedFact]
```

Quy tắc:

- `facts` là `list`, được phép rỗng `[]`; không có `min_length`.
- Không sinh field cho từng predicate trong `facts`; predicate chỉ là enum trong từng item.
- Mỗi item chỉ gồm `predicate`, `value`, `evidence`.
- `value` giữ kiểu JSON native đúng theo `type`/`allowed_values` trong predicate catalog:
  boolean là `true`/`false`, integer là số nguyên, number là số, string/enum là chuỗi.
  Không bọc boolean hoặc số thành string.
- Không dùng `response_model` cũ `FactExtractionResult` dạng object cho V3.

Ví dụ output raw V3:

```json
{
  "facts": [
    {
      "predicate": "marriage.is_marriage_registration",
      "value": true,
      "evidence": "Tôi và cô ấy đăng ký kết hôn"
    }
  ]
}
```

Ví dụ không có dữ kiện:

```json
{
  "facts": []
}
```

#### 6B.3. Message / prompt V3

Khởi tạo message cùng cơ chế V2:

```python
task_cfg = TASK_REGISTRY[TaskId.LEGAL_FACT_EXTRACTION]
blocks = rule_service.render_extraction_schema(rules=legal_rules)
messages = MessageBuilder.create_messages_fact_extraction(
    task_config=task_cfg,
    input=input,
    predicates=blocks["predicates"],
    schema=blocks["schema"],
)
```

Quy tắc:

- `{predicates}` và `{schema}` là text JSON đã render, không phải dict.
- Schema V3 là:

```json
{
  "facts": [
    {
      "predicate": "<predicate trong PREDICATE>",
      "value": "<giá trị JSON đúng kiểu native theo type/enum>",
      "evidence": "<đoạn nguyên văn trong INPUT>"
    }
  ]
}
```

- Few-shot được nhúng trong `TaskConfig.user_prompt` cùng toàn bộ prompt; không tách hằng số few-shot bên ngoài.
- Thứ tự prompt: guidance → few-shot → PREDICATE → schema → INPUT.
- Không dùng `str.replace`, không `json.dumps` tại nơi gọi.
- Guidance V3 nêu:
  - Chỉ thêm item khi INPUT nói trực tiếp dữ kiện.
  - Không suy diễn từ việc INPUT không nhắc tới; không mặc định boolean `true`/`false`.
  - Chỉ dùng predicate trong PREDICATE, value đúng kiểu JSON native/miền giá trị; không bọc boolean hoặc số thành chuỗi.
  - Evidence phải là đoạn nguyên văn trong INPUT, không lấy câu hỏi làm evidence.
  - Không biến điều kiện pháp luật thành dữ kiện thực tế.
  - Không đưa ra kết luận pháp lý.
  - Không trả `missing_facts`; code tự tính.
  - Không có dữ kiện phù hợp → trả `facts: []`.

#### 6B.4. Validate V3

Thực hiện trong `FactExtractor.validate_output` / `FactExtractor.validate_output_for_rules` / `_validate_output_list`:

1. Kiểm tra output là object có đúng key `facts` dạng list; thiếu/sai kiểu → lỗi schema.
2. Với từng item:
   - Phải có đủ 3 key `predicate`, `value`, `evidence`, không key lạ.
   - `predicate` phải thuộc `required_predicates`; không trùng predicate trong cùng output (nếu trùng → drop item sau).
   - `evidence` phải là string không rỗng, không phải câu hỏi (`?`).
   - Chuẩn hoá text evidence và kiểm tra là substring của INPUT; không grounded → drop và ghi `grounding_dropped`.
   - Validate `value` trực tiếp bằng `_validate_value` theo catalog, không parse string và không ép kiểu:
     - `boolean`: `type(value) is bool`;
     - `integer`: `type(value) is int`;
     - `number`: `int`/`float` và không phải `bool`;
     - `string`: `isinstance(value, str)`;
     - `enum`: `value` thuộc `allowed_values`.
   - Value sai kiểu/miền giá trị → drop khỏi `facts`, ghi lý do vào `grounding_dropped`.
3. Không tự sửa value bịa thành value khác; không nhận `str` cho boolean/integer/number.
4. Retry tối đa 3 lần: nếu có item bị drop do evidence/value không hợp lệ, gửi lại feedback liệt kê predicate lỗi; hết retry vẫn giữ kết quả đã drop (không nhận item sai).
5. `missing_facts` do code tính:

```text
missing_facts = [p for p in required_predicates if p not in normalized_facts]
```

6. Nếu output sai schema hoàn toàn sau retry → raise `FactExtractionError`; pipeline ghi `extraction_status = "failed"`, `facts = {}`.

#### 6B.5. Normalize kết quả V3

Sau validate, normalize về format tương thích V2:

```json
{
  "facts": {
    "marriage.is_marriage_registration": true
  },
  "missing_facts": [
    "person.male_age",
    "person.female_age"
  ],
  "evidence": {
    "marriage.is_marriage_registration": "Tôi và cô ấy đăng ký kết hôn"
  },
  "grounding_dropped": [
    "person.male_age: giá trị sai kiểu hoặc bằng chứng không hợp lệ"
  ]
}
```

Quy tắc normalize:

- `facts`: dict `predicate -> value` giữ đúng kiểu JSON native theo catalog.
- `evidence`: dict `predicate -> evidence` của các fact giữ lại.
- `missing_facts`: mọi predicate required không có trong `facts`, kể cả predicate bị drop.
- `grounding_dropped`: danh sách `"<predicate>: <lý do>"`.
- Không đổi key/kiểu của 4 key trên để `RuleService.verify_rules_with_state`, `render_verified_facts`, run record và answer prompt dùng tiếp như V2.

#### 6B.6. Run record V3

Bổ sung các key hiện có của `fact_extraction` trong run record:

```json
{
  "extraction_contract_version": "v3",
  "rule_ids": [],
  "predicate_names": [],
  "facts": {},
  "missing_facts": [],
  "evidence": {},
  "grounding_dropped": [],
  "prompt": "...",
  "raw_response": "{\"facts\": [...]}",
  "response_format": "json_schema",
  "response_model": "FactExtractionResult",
  "response_schema": {},
  "attempts": 1
}
```

- `raw_response` là raw V3 dạng array.
- `facts`, `missing_facts`, `evidence`, `grounding_dropped` là kết quả đã normalize theo §6B.5.
- Các field khác của run record giữ nguyên như V2.

#### 6B.7. Tương thích và fallback

- V2 vẫn giữ nguyên trong contract/code để tham chiếu; V3 là contract trích xuất runtime mới.
- Downstream chỉ nhận output normalized §6B.5, không nhận raw array V3.
- Nếu V3 lỗi schema sau retry: `extraction_status = "failed"`, `facts = {}`, `missing_facts = required_predicates`, pipeline đi nhánh QA thường kèm `answer_note` như hiện có.

## 7. Bước 4 — Verification (scenario)

### 7.1. Input

```python
state = rule_service.verify_rules_with_state(
    rules=legal_rules,
    facts=validated_facts,
)
# state = {"results": [...], "working_facts": {...}}
```

`verify_rules` giữ nguyên chữ ký cũ và trả `state["results"]` để không phá
consumer hiện có. Runtime dùng `verify_rules_with_state` để lấy
`working_facts`.

### 7.2. Multi-hop

- `working_facts = dict(facts)`.
- Lặp tối đa `len(rules) + 1` lượt.
- Mỗi lượt: `evaluate_rule(rule, working_facts)`.
- Rule `APPLICABLE` → nạp `derived_facts` vào `working_facts` nếu chưa có.
- Không lượt nào thêm fact mới → hội tụ, dừng.
- `facts` gốc không bị thay đổi.
- Kết quả trả về là trạng thái tại lượt hội tụ.

### 7.3. Output raw

```json
{
  "rule_id": "BLDS_D117_K1_01",
  "applicability_status": "APPLICABLE",
  "compliance_status": "VIOLATED",
  "missing_facts": [],
  "derived_facts": {},
  "explanation": "...",
  "rule_status": "VERIFIED"
}
```

Enum:

```text
applicability_status: APPLICABLE | NOT_APPLICABLE | INDETERMINATE | EXCEPTED | EXCEPTION_INDETERMINATE
compliance_status:    COMPLIANT | VIOLATED | DERIVED | INDETERMINATE | NOT_EVALUATED
rule_status:          VERIFIED | PENDING_REVIEW | DRAFT
```

### 7.4. Chọn kết quả đưa vào prompt

```python
rule_service.select_answerable_results(results=verification_results)
```

- Chỉ loại kết quả có `rule_status != VERIFIED` (`PENDING_REVIEW`, `DRAFT`, ...).
- Giữ toàn bộ kết quả của rule `VERIFIED` bất kể `applicability_status` và
  `compliance_status`, gồm cả `NOT_APPLICABLE`, `INDETERMINATE`, `EXCEPTED`,
  `EXCEPTION_INDETERMINATE` và `APPLICABLE` + `INDETERMINATE`.
- Row không còn kết quả `VERIFIED` nào → fallback QA thường.

### 7.5. Narrative (dữ liệu trung gian)

Mục tiêu: đủ dữ kiện để render payload tiếng Việt, không chứa ID/predicate.

```json
{
  "legal_basis": "Khoản 1 Điều 117 Bộ luật Dân sự 2015",
  "rule_kind": "REQUIREMENT",
  "applicability": "APPLICABLE",
  "compliance": "VIOLATED",
  "activation": [
    {
      "condition": "Giao dịch là giao dịch dân sự",
      "actual": true,
      "result": "TRUE"
    }
  ],
  "exceptions": [{ "condition": "...", "actual": null, "result": "UNKNOWN" }],
  "requirements": [
    {
      "condition": "Người tham gia có năng lực hành vi dân sự phù hợp",
      "actual": false,
      "result": "FALSE"
    }
  ],
  "derived_facts": [{ "condition": "Giao dịch dân sự vô hiệu", "value": true }],
  "missing_facts": [
    { "condition": "...", "actual": null, "result": "UNKNOWN" }
  ],
  "uses_derived_from": ["Khoản 1 Điều 117 Bộ luật Dân sự 2015"]
}
```

Quy tắc:

- `condition` là `description` từ `predicate_specs`.
- Không fallback về predicate name; thiếu spec thì dùng nhãn trung tính.
- `activation` = `when`; `exceptions` = `unless`; `requirements` = `then` với effect `REQUIRE`/`PROHIBIT`.
- `derived_facts` = `then` với effect `DERIVE`/`DENY_RECOGNITION`/`PERMIT`.
- Eval điều kiện phải dùng `working_facts` cuối, không dùng `facts` gốc.
- `uses_derived_from` suy ra bằng cách so `derived_facts` của rule trước với predicate của rule sau.
- Thứ tự narrative = thứ tự suy diễn.

Hiện trạng: `verification_runner.py` mới render `legal_basis`, `status`,
`compliance`, `satisfied`, `failed`, `missing`; chưa có `activation`,
`exceptions`, `derived_facts`, `uses_derived_from`; và eval điều kiện trên
`facts` gốc. Phần này là đường dataset; runtime không dùng narrative.

Phân vai:

| Thành phần                            | Trách nhiệm                                     |
| ------------------------------------- | ----------------------------------------------- |
| `RuleService.verify_rules_with_state` | Multi-hop, trả `results` + `working_facts`      |
| `RuleService.render_verification`     | Render kết quả kiểm chứng thành text tiếng Việt |
| `RuleService.render_verified_facts`   | Render dữ kiện đã kiểm chứng thành text         |
| `FactExtractor.describe_predicate`    | Map predicate → mô tả tiếng Việt                |
| `MessageBuilder`                      | Ghép message, gọi `.format`                     |
| `rag_service`                         | Điều phối, truyền text đã render                |

### 7.6. Render verification (runtime)

```python
verified_facts_text = rule_service.render_verified_facts(facts=validated_facts)
rule_verification_text = rule_service.render_verification(
    results=answerable_results,
    rules=legal_rules,
    facts=validated_facts,
    working_facts=state["working_facts"],
)
```

Quy tắc:

- `results` là kết quả đã qua `select_answerable_results` (chỉ giữ rule
  `VERIFIED`).
- Đánh giá `when`/`unless`/`then` dùng `working_facts`, không dùng `facts` gốc.
- Bằng chứng lấy từ `validated_facts["evidence"]`.
- Không fallback về predicate name: thiếu mô tả thì dùng nhãn trung tính.
- Không trả về JSON, không chứa `rule_id`, enum hay predicate thô.
- Kết luận do engine sinh theo mục 8.5, LLM không tự đổi.

## 8. Bước 5 — Payload kiểm chứng gửi LLM

### 8.1. Nguyên tắc

- Text tiếng Việt.
- Không JSON, không `rule_id`, không predicate, không enum, không `status`, không `result`.
- Không đánh số "Quy tắc N"; định danh bằng `Căn cứ pháp lý`.
- Mỗi rule một block, cách nhau `---`.
- Thứ tự block theo thứ tự suy diễn.

Nguồn dữ liệu:

- `verified_facts` = `RuleService.render_verified_facts(facts)`.
- `rule_verification` = `RuleService.render_verification(...)`.
- `MessageBuilder.create_messages_qa_with_verification` nhận hai tham số
  này là `str` đã render, chỉ gọi `.format`, không `json.dumps`.

### 8.2. Dữ kiện đã kiểm chứng

```text
- Giao dịch là giao dịch dân sự: Có
- Người tham gia có năng lực hành vi dân sự phù hợp: Không
- Người tham gia hoàn toàn tự nguyện: Có

Dữ kiện còn thiếu:
- Không

Bằng chứng:
- Người tham gia có năng lực hành vi dân sự phù hợp: "Anh A bị Tòa án tuyên bố mất năng lực hành vi dân sự"
```

### 8.3. Kết quả kiểm chứng

```text
Căn cứ pháp lý: Khoản 1 Điều 117 Bộ luật Dân sự 2015
Loại quy tắc: Quy tắc bắt buộc
Trạng thái áp dụng: Có áp dụng
Mức độ tuân thủ: Vi phạm
Kết luận: Không đáp ứng yêu cầu

Điều kiện kích hoạt:
- Giao dịch là giao dịch dân sự: Có

Ngoại lệ:
- Không có

Điều kiện bắt buộc:
- Người tham gia có năng lực hành vi dân sự phù hợp: Không
  Bằng chứng: Anh A bị Tòa án tuyên bố mất năng lực hành vi dân sự

Hệ quả suy diễn:
- Không có

Dữ kiện còn thiếu:
- Không

---

Căn cứ pháp lý: Điều 122 Bộ luật Dân sự 2015
Loại quy tắc: Quy tắc suy diễn hệ quả
Trạng thái áp dụng: Có áp dụng
Mức độ tuân thủ: Suy diễn hệ quả
Kết luận: Giao dịch dân sự vô hiệu

Điều kiện kích hoạt:
- Giao dịch không có đủ điều kiện có hiệu lực: Có

Ngoại lệ:
- Không có

Điều kiện bắt buộc:
- Không có

Hệ quả suy diễn:
- Giao dịch dân sự vô hiệu: Có

Liên kết suy diễn:
- Sử dụng hệ quả từ quy tắc tại Khoản 1 Điều 117 Bộ luật Dân sự 2015

Dữ kiện còn thiếu:
- Không
```

### 8.4. Mapping enum

| Raw                       | Gửi LLM                      |
| ------------------------- | ---------------------------- |
| `APPLICABLE`              | Có áp dụng                   |
| `NOT_APPLICABLE`          | Không áp dụng                |
| `INDETERMINATE`           | Chưa đủ dữ kiện xác định     |
| `EXCEPTED`                | Bị loại trừ bởi ngoại lệ     |
| `EXCEPTION_INDETERMINATE` | Chưa đủ dữ kiện xét ngoại lệ |
| `COMPLIANT`               | Tuân thủ                     |
| `VIOLATED`                | Vi phạm                      |
| `DERIVED`                 | Suy diễn hệ quả              |
| `NOT_EVALUATED`           | Không đánh giá               |
| `REQUIREMENT`             | Quy tắc bắt buộc             |
| `PROHIBITION`             | Quy tắc cấm                  |
| `PERMISSION`              | Quy tắc cho phép             |
| `NON_RECOGNITION`         | Quy tắc không công nhận      |
| `LIABILITY`               | Quy tắc trách nhiệm          |
| `DERIVATION`              | Quy tắc suy diễn hệ quả      |
| `TRUE`                    | Có                           |
| `FALSE`                   | Không                        |
| `UNKNOWN`                 | Chưa xác định                |

### 8.5. Kết luận do engine sinh

| `applicability_status`    | `compliance_status` | Kết luận                                                |
| ------------------------- | ------------------- | ------------------------------------------------------- |
| `APPLICABLE`              | `COMPLIANT`         | Đáp ứng yêu cầu                                         |
| `APPLICABLE`              | `VIOLATED`          | Không đáp ứng yêu cầu                                   |
| `APPLICABLE`              | `DERIVED`           | <hệ quả suy diễn>                                       |
| `APPLICABLE`              | `INDETERMINATE`     | Chưa đủ dữ kiện kết luận                                |
| `NOT_APPLICABLE`          | `NOT_EVALUATED`     | Quy tắc không áp dụng vì điều kiện kích hoạt không thỏa |
| `INDETERMINATE`           | `NOT_EVALUATED`     | Chưa đủ dữ kiện xác định quy tắc có áp dụng             |
| `EXCEPTED`                | `NOT_EVALUATED`     | Không áp dụng do ngoại lệ                               |
| `EXCEPTION_INDETERMINATE` | `NOT_EVALUATED`     | Chưa đủ dữ kiện xét ngoại lệ                            |

LLM chỉ diễn giải, không tự đổi kết luận.

## 9. Bước 6 — Message cho LLM

### 9.1. Cấu trúc chung

```json
[
  { "role": "system", "content": "<system_prompt>" },
  { "role": "user", "content": "<user_prompt đã fill>" }
]
```

Khởi tạo:

```python
MessageBuilder.create_base_messages(system_prompt, user_prompt)
```

Không thêm message khác. Không append quy tắc vào system prompt. Chỉ
`MessageBuilder` gọi `.format`; caller truyền dữ liệu đã render, không tự ghép
chuỗi prompt. Hướng dẫn nghiệp vụ nằm trong `TaskConfig.user_prompt`.

### 9.2. Task `LEGAL_QUESTION_ANSWERING`

Dùng khi `mode = content`, hoặc scenario fallback.

Khởi tạo:

```python
task_cfg = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING]
user_prompt = task_cfg.user_prompt.format(
    input=input,
    legal_context=legal_context,
)
messages = MessageBuilder.create_base_messages(
    task_cfg.system_prompt, user_prompt
)
```

System prompt (nguyên văn):

```text
Bạn là trợ lý pháp lý Việt Nam, có nhiệm vụ trả lời câu hỏi
chính xác, có căn cứ pháp luật và lập luận rõ ràng.

- Chỉ sử dụng thông tin và căn cứ được cung cấp.
- Không tự bổ sung tình tiết hoặc căn cứ pháp luật.
- Bảo toàn ý nghĩa, phạm vi, điều kiện và ngoại lệ của quy phạm pháp luật.
- Phân biệt quy định pháp luật, dữ kiện thực tế và kết luận pháp lý.
- Trả lời đúng trọng tâm, tự nhiên, súc tích và không trùng lặp nội dung.
- Không đưa ra kết luận vượt quá căn cứ và dữ kiện hiện có.
```

User prompt (nguyên văn):

```text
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

Dưới đây là QUESTION và LEGAL_CONTEXT:
QUESTION:
{input}

LEGAL_CONTEXT:
{legal_context}
```

Ghi chú: code hiện có typo `QUESION`; contract chuẩn hoá thành `QUESTION`.

### 9.3A. Task `LEGAL_FACT_EXTRACTION` — V2 (lịch sử)

Khởi tạo:

```python
task_cfg = TASK_REGISTRY[TaskId.LEGAL_FACT_EXTRACTION]
blocks = rule_service.render_extraction_schema(rules=legal_rules)
messages = MessageBuilder.create_messages_fact_extraction(
    task_config=task_cfg,
    input=input,
    predicates=blocks["predicates"],
    schema=blocks["schema"],
)
```

- `render_schema` trả `{predicates, schema}` là text JSON đã render.
- V2 lịch sử dùng few-shot tách rời; runtime hiện hành nhúng few-shot trong `TaskConfig.user_prompt` (§9.3B).
- Không thêm field `few_shot` vào `TaskConfig`.
- Không dùng `replace`, không `json.dumps` tại nơi gọi.
- Thứ tự prompt: guidance → few-shot → PREDICATE → schema → INPUT.

System prompt:

```text
Bạn là một chuyên gia trích xuất thông tin pháp lý, giúp người dùng trích xuất các dữ kiện (FACTS) từ văn bản pháp lý.
```

User prompt:

```text
TASK: LEGAL_FACT_EXTRACTION

Trích xuất dữ kiện thực tế từ INPUT theo PREDICATE.

- Chỉ sử dụng predicate được định nghĩa trong PREDICATE.
- Giá trị phải phù hợp với kiểu dữ liệu và miền giá trị.
- Chỉ trích xuất dữ kiện có căn cứ trong INPUT.
- Không giả định hoặc tự điền dữ kiện còn thiếu.
- Không suy diễn kết luận pháp lý.
- Không biến điều kiện pháp luật thành dữ kiện thực tế.
- Không xem một câu hỏi là sự xác nhận một dữ kiện.
- Evidence phải là đoạn văn bản trong INPUT thực sự
  hỗ trợ giá trị của predicate.
- Dữ kiện không xác định phải đưa vào missing_facts.

{few_shot}

Danh sách predicate được phép và mô tả (PREDICATE):
{predicates}

Schema JSON bắt buộc:
{schema}

INPUT:
{input}
```

V2 lịch sử: `{few_shot}` là few-shot cũ (nguyên văn):

```text
Ví dụ minh họa (predicate chỉ là ví dụ):
Ví dụ 1 - INPUT không nêu dữ kiện:
INPUT: "Tôi muốn hỏi điều kiện kết hôn."
PREDICATE: ["person.male_age", "person.female_age"]
OUTPUT:
{
  "facts": {},
  "missing_facts": ["person.male_age", "person.female_age"],
  "evidence": {}
}

Ví dụ 2 - INPUT nêu rõ dữ kiện:
INPUT: "Anh A 28 tuổi, chị B 23 tuổi."
PREDICATE: ["person.male_age", "person.female_age"]
OUTPUT:
{
  "facts": {
    "person.male_age": 28,
    "person.female_age": 23
  },
  "missing_facts": [],
  "evidence": {
    "person.male_age": "Anh A 28 tuổi",
    "person.female_age": "chị B 23 tuổi"
  }
}

Chỉ trích nguyên văn evidence từ INPUT. Không dùng nguyên câu hỏi làm evidence.
```

### 9.3B. Task `LEGAL_FACT_EXTRACTION` — V3 (hiện hành)

Khởi tạo:

```python
task_cfg = TASK_REGISTRY[TaskId.LEGAL_FACT_EXTRACTION]
blocks = rule_service.render_extraction_schema(rules=legal_rules)
messages = MessageBuilder.create_messages_fact_extraction(
    task_config=task_cfg,
    input=input,
    predicates=blocks["predicates"],
    schema=blocks["schema"],
)
```

- `render_extraction_schema` trả `{predicates, schema}` là text JSON đã render.
- Prompt đầy đủ (gồm hướng dẫn, few-shot, vị trí PREDICATE và schema) nằm trong `TaskConfig.user_prompt`; không tách hằng số few-shot hay ghép mảnh prompt.
- Không thêm field `few_shot` vào `TaskConfig`.
- Không dùng `replace`, không `json.dumps` tại nơi gọi.
- Thứ tự prompt: guidance → few-shot → PREDICATE → schema → INPUT.

System prompt:

```text
Bạn là chuyên gia trích xuất dữ kiện pháp lý từ câu hỏi hoặc tình huống người dùng.

INPUT có thể là câu hỏi; câu hỏi vẫn có thể chứa dữ kiện được nêu trực tiếp.
Chỉ trích xuất dữ kiện được INPUT hỗ trợ. Được phép chuẩn hóa cách diễn đạt
sang giá trị enum đã định nghĩa trong PREDICATE, nhưng evidence phải trích
nguyên văn từ INPUT.

Không tự điền dữ kiện còn thiếu hoặc mặc định giá trị true/false.
Không biến kết luận pháp lý mà người dùng đang hỏi thành dữ kiện.
Chỉ sử dụng predicate được cung cấp và trả về JSON đúng schema.
```

User prompt:

```text
TASK: LEGAL_FACT_EXTRACTION

Trích xuất dữ kiện thực tế từ INPUT theo PREDICATE.

- Chỉ sử dụng predicate được định nghĩa trong PREDICATE.
- Giá trị phải phù hợp với kiểu dữ liệu và miền giá trị.
- Value phải giữ đúng kiểu JSON native theo PREDICATE: boolean dùng true/false,
  integer/number không đặt trong dấu nháy, string/enum là chuỗi theo allowed_values.
  Không bọc boolean hoặc số thành chuỗi.
- Chỉ thêm item vào facts khi INPUT nói trực tiếp dữ kiện đó.
- Không suy diễn từ việc INPUT không nhắc tới; không mặc định boolean true/false.
- Không giả định hoặc tự điền dữ kiện còn thiếu.
- Không suy diễn kết luận pháp lý.
- Không biến điều kiện pháp luật thành dữ kiện thực tế.
- Không xem một câu hỏi là sự xác nhận một dữ kiện.
- Evidence phải là đoạn văn bản trong INPUT thực sự
  hỗ trợ trực tiếp giá trị của predicate.
- Không có dữ kiện phù hợp thì trả facts rỗng: [].
- Không trả missing_facts; hệ thống tự tính.

Ví dụ minh họa (predicate chỉ là ví dụ):
Ví dụ 1 - INPUT nêu đủ dữ kiện:
INPUT: "Anh A và chị B tự nguyện kết hôn, anh A 28 tuổi, chị B 23 tuổi."

PREDICATE:
{
  "person.male_age": {
    "type": "integer",
    "domain": "person",
    "description": "Tuổi tròn của bên nam tại thời điểm kết hôn (tính theo năm đủ tuổi).",
    "allowed_values": null
  },
  "person.female_age": {
    "type": "integer",
    "domain": "person",
    "description": "Tuổi tròn của bên nữ tại thời điểm kết hôn (tính theo năm đủ tuổi).",
    "allowed_values": null
  },
  "marriage.couple_type": {
    "type": "enum",
    "domain": "marriage",
    "description": "Giới tính của hai bên kết hôn (nam và nữ hoặc cùng giới tính).",
    "allowed_values": ["MALE_FEMALE", "SAME_SEX"]
  },
  "marriage.is_voluntary": {
    "type": "boolean",
    "domain": "marriage",
    "description": "Việc kết hôn do hai bên tự nguyện quyết định.",
    "allowed_values": null
  }
}

OUTPUT:
{
  "facts": [
    {
      "predicate": "person.male_age",
      "value": 28,
      "evidence": "anh A 28 tuổi"
    },
    {
      "predicate": "person.female_age",
      "value": 23,
      "evidence": "chị B 23 tuổi"
    },
    {
      "predicate": "marriage.couple_type",
      "value": "MALE_FEMALE",
      "evidence": "Anh A và chị B"
    },
    {
      "predicate": "marriage.is_voluntary",
      "value": true,
      "evidence": "tự nguyện kết hôn"
    }
  ]
}

Ví dụ 2 - INPUT thiếu 2 điều kiện:
INPUT: "Anh A và chị B tự nguyện kết hôn."

PREDICATE:
{
  "person.male_age": {
    "type": "integer",
    "domain": "person",
    "description": "Tuổi tròn của bên nam tại thời điểm kết hôn (tính theo năm đủ tuổi).",
    "allowed_values": null
  },
  "person.female_age": {
    "type": "integer",
    "domain": "person",
    "description": "Tuổi tròn của bên nữ tại thời điểm kết hôn (tính theo năm đủ tuổi).",
    "allowed_values": null
  },
  "marriage.couple_type": {
    "type": "enum",
    "domain": "marriage",
    "description": "Giới tính của hai bên kết hôn (nam và nữ hoặc cùng giới tính).",
    "allowed_values": ["MALE_FEMALE", "SAME_SEX"]
  },
  "marriage.is_voluntary": {
    "type": "boolean",
    "domain": "marriage",
    "description": "Việc kết hôn do hai bên tự nguyện quyết định.",
    "allowed_values": null
  }
}

OUTPUT:
{
  "facts": [
    {
      "predicate": "marriage.couple_type",
      "value": "MALE_FEMALE",
      "evidence": "Anh A và chị B"
    },
    {
      "predicate": "marriage.is_voluntary",
      "value": true,
      "evidence": "tự nguyện kết hôn"
    }
  ]
}

Chỉ thêm item khi INPUT có dữ kiện trực tiếp. Evidence phải là nguyên văn
trong INPUT và hỗ trợ trực tiếp value. Không điền dữ kiện còn thiếu.

Danh sách predicate được phép và mô tả (PREDICATE):
{predicates}

Schema JSON bắt buộc:
{schema}

INPUT:
{input}
```

Schema V3:

```json
{
  "facts": [
    {
      "predicate": "<predicate trong PREDICATE>",
      "value": "<giá trị JSON đúng kiểu native theo type/enum>",
      "evidence": "<đoạn nguyên văn trong INPUT>"
    }
  ]
}
```

Quy tắc output/validate: xem §6B.2, §6B.4, §6B.5. `value` là kiểu native
(`true`, `28`, `"MALE_FEMALE"`), không bọc boolean/số thành string.

### 9.4. Task `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`

Dùng khi scenario có verified result.

Cấu tạo:

```text
system = LEGAL_QUESTION_ANSWERING.system (nguyên văn, không thêm)
user   = LEGAL_QUESTION_ANSWERING.user
         + 2 dòng mô tả dữ liệu kiểm chứng
         + mục SỬ DỤNG KẾT QUẢ KIỂM CHỨNG
         + mục NHIỀU QUY TẮC VÀ NHIỀU BƯỚC SUY DIỄN
         + 3 quy tắc không đánh số quy tắc trong YÊU CẦU TRÍCH DẪN
         + 2 khối dữ liệu ở cuối
```

Khởi tạo:

```python
task_cfg = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION]
messages = MessageBuilder.create_messages_qa_with_verification(
    task_config=task_cfg,
    input=input,
    legal_context=legal_context,
    verified_facts=rule_service.render_verified_facts(facts=validated_facts),
    rule_verification=rule_service.render_verification(
        results=answerable_results,
        rules=legal_rules,
        facts=validated_facts,
        working_facts=working_facts,
    ),
)
```

`verified_facts` và `rule_verification` là **text đã render**, không phải JSON.
`MessageBuilder` chỉ gọi `.format`, không `json.dumps`.

System prompt: giống hệt `LEGAL_QUESTION_ANSWERING`.

User prompt đầy đủ:

```text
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
- Khi chưa đủ dữ kiện: nêu kết luận có điều kiện và
chỉ rõ dữ kiện còn thiếu.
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
- Nếu cùng một quy định xuất hiện ở nhiều cấp điều,
khoản, điểm, ưu tiên citation_id của cấp cụ thể nhất
có đủ nội dung hỗ trợ nhận định.
- Sử dụng đầy đủ các căn cứ cần thiết khi nhận định
phụ thuộc vào nhiều quy định.
- Không tự tạo citation_id.
- Không đánh số quy tắc, không viết "quy tắc 1", "quy tắc 2".
- Khi cần liên kết, gọi quy tắc bằng căn cứ pháp lý.
- Số trong ngoặc vuông [1], [2] chỉ dùng cho citation_id
của LEGAL_CONTEXT.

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
```

## 10. Bước 7 — Answer và citation

### 10.1. Answer

- QA thường: answer tự do theo prompt.
- QA with verification: trình bày chuỗi suy diễn + kết luận cuối.
- Không lộ rule_id/predicate/enum.

### 10.2. Citation

```python
citation_ids = set(extract_citation_ids(answer))
citations = [
    law for law in final_relevant_laws
    if law.get("citation_id") in citation_ids
]
```

Quy tắc:

- Chỉ nhận `[n]` và `[n][m]`.
- Không nhận `[n, m]`.
- `citation_id` không tồn tại → `CITATION_INVALID` (nếu bật strict) hoặc ghi nhận.

## 11. Bước 8 — Run record

```json
{
  "contract_version": "2.0",
  "run_id": "...",
  "created_at": "...",
  "input": "...",
  "mode": "content",
  "status": "success",
  "stream": false,
  "extraction_status": "skipped",
  "retrieval": {
    "relevant_laws": [],
    "final_relevant_laws": [],
    "raw_relevant_laws": [],
    "flattened_with_descendants": [],
    "reranked_laws": [],
    "relevant_documents": []
  },
  "rule_retrieval": {
    "relevant_law_count": 0,
    "article_count": 0,
    "rule_count": 0,
    "rule_ids": [],
    "pending_rule_ids": [],
    "truncated": false
  },
  "rules": [
    {
      "id": "...",
      "kind": "...",
      "status": "...",
      "source_node_ids": []
    }
  ],
  "fact_extraction": {
    "rule_ids": [],
    "predicate_names": [],
    "facts": {},
    "missing_facts": [],
    "evidence": {},
    "prompt": null,
    "raw_response": null,
    "response_format": null,
    "response_model": null,
    "response_schema": null,
    "attempts": 0
  },
  "verification": {
    "results": [],
    "verified_results": []
  },
  "answer": "...",
  "citations": [],
  "latency_ms": 0.0,
  "extraction_error": null
}
```

Quy tắc:

- Không lưu API key/secret.
- Không có `steps[]`, `events[]`, `delta`.
- Lỗi: `status = "error"`, ghi `error`, không trả answer dở dang.

## 12. Dataset row

```json
{
  "row_id": "...",
  "source_id": "...",
  "variant_index": 0,
  "qa_type": "scenario",
  "article_id": "...",
  "split": "train",
  "question": "...",
  "answers": {
    "original": "...",
    "with_verification": null
  },
  "relevant_documents": [],
  "relevant_laws": [],
  "rules": {
    "rule_ids": [],
    "rule_bundle": [],
    "predicate_specs": {}
  },
  "facts": {
    "values": {},
    "missing": [],
    "evidence": {}
  },
  "verification": {
    "results": [],
    "narrative": []
  }
}
```

Dataset train cuối cùng bổ sung thêm:

```json
{
  "task_id": "LEGAL_FACT_EXTRACTION",
  "messages": [],
  "target": "..."
}
```

Quy tắc:

- `rule_bundle` gom rule từ toàn bộ `relevant_laws`, không chỉ `article_id`.
  Hiện tại `rule_collector.py` mới lấy theo `article_id`; phải sửa theo contract.
- `predicate_specs` phủ hết predicate của `rule_bundle`.
- `messages` là nguồn train chính; `target` là bản sao answer.
- `source_id` dùng chia split, chống leak.

## 13. Provider LLM

```text
LLMClient
├─ OpenAICompatibleClient  (Ollama / OpenAI)
└─ GradioColabClient       (adapter phụ)
```

Quy tắc:

- Một provider mỗi request.
- Không fallback ngầm.
- Lỗi phải ghi `provider`, `base_url`, `model` trong run record.

## 14. Versioning

- `contract_version = "2.0"`.
- Thay đổi breaking phải cập nhật contract.
- Không đổi field public nếu chưa cập nhật contract.
- `FLOW_V1.md` giữ nguyên.
- `FLOW_V2.md` + `CONTRACT_V2.md` là nguồn truth hiện hành.
