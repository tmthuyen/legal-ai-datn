# V15 — Rule Retrieval → Predicate → Fact Extraction → Verification → Explanation

> **Trạng thái**: Đã triển khai code + test offline. Chưa chạy live LLM end-to-end.
>
> **Người thực hiện**: AI agent.
>
> **Thời gian**: 2026-12-11.
>
> **Module liên quan**: `backend/src/reasoning/rule_service.py`, `backend/src/reasoning/fact_extractor.py`, `backend/src/rag/rag_service.py`, `backend/src/rag/task_registry.py`, `backend/src/common/container.py`, `backend/scripts/test_rule_fact_extraction.py` (mới).
>
> **Phạm vi**: Backend FastAPI, luồng `mode=scenario`. Không sửa rule JSON, không sửa frontend, không làm Phase 2 DB persistence, không auto-follow `links`.
>
> **Trạng thái AI**: **prompt-only, zero-shot**. Chưa có dataset train, chưa fine-tune, chưa thực nghiệm định lượng. Fact extraction và QA-with-verification chỉ là prompt + gọi LLM. Mọi “contract” trong plan này là contract prompt/JSON, không phải contract model đã train.
>
> **Quyết định đã chốt với user**:
>
> 1. Gom predicate của tất cả rule, gọi LLM **một lần** cho một object `{facts, missing_facts, evidence}`; validate/evaluate từng rule.
> 2. Retrieval dùng `top_k=2`; gom theo `article_id`; tối đa 5 Article, tối đa 12 rule.
> 3. Rule `PENDING_REVIEW` vẫn retrieve/evaluate để debug, gắn `rule_status`, nhưng không đưa vào context kết luận cuối.
> 4. Không auto-follow `links`.
> 5. Thêm method multi-rule trong `FactExtractor`, giữ nguyên schema extraction hiện có.
> 6. SSE chỉ trả summary; full prompt/raw response ghi log.
> 7. Có verified result → dùng prompt QA riêng `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`, bổ sung `VERIFIED_FACTS` + `RULE_VERIFICATION` (đã có explanation); không có → dùng prompt QA thường.
> 8. Chưa có dataset train / fine-tune / thực nghiệm; toàn bộ là prompt-only zero-shot.

---

## 1. Mục tiêu

Hoàn thiện luồng neuro-symbolic cho câu hỏi tình huống:

```text
relevant_laws
  → rules
  → predicate union
  → prompt extraction
  → LLM request/response
  → validate facts
  → evaluate từng rule
  → explanation
  → context cho câu trả lời cuối
```

Điều kiện bắt buộc:

- Chỉ chạy fact extraction khi `mode=scenario` **và** retrieval tìm được ít nhất một rule.
- Không có rule → bỏ qua `fact_extraction` và `verification`, trả lời như luồng content.
- `RuleService` deterministic, **không gọi LLM**.
- LLM extraction do `LegalRAGService` gọi.
- Không bịa schema extraction mới; giữ đúng:

```json
{
  "facts": {"predicate.name": "value"},
  "missing_facts": ["predicate.name"],
  "evidence": {"predicate.name": "trích dẫn ngắn từ input"}
}
```

- Mọi bước có log đủ để debug: input, rule ids, predicate names, prompt, raw response, validated output, verification result.

### 1.1. Trigger gate — điều kiện chạy fact extraction

Đây là điều kiện **bắt buộc trong code**, không chỉ là mô tả:

```python
if mode != "scenario":
    skip_rule_and_fact_extraction = True

rules = rule_service.retrieve_rules(relevant_laws=relevant_laws)

if not rules:
    skip_fact_extraction = True      # không có rule → không extract
elif not rule_service.collect_predicates(rules):
    skip_fact_extraction = True      # không có predicate đầu vào → không extract
else:
    run_fact_extraction = True       # chỉ đúng nhánh này mới gọi LLM extraction
```

Bảng quyết định:

| Điều kiện | Rule retrieval | Fact extraction | Verification |
|---|---|---|---|
| `mode=content` | Không | Không | Không |
| `mode=scenario`, `rules=[]` | Có, trả rỗng | Không | Không |
| `mode=scenario`, có rule, predicate rỗng | Có | Không | Có thể verify với `facts={}` |
| `mode=scenario`, có rule, predicate không rỗng | Có | **Có, 1 lần** | Có |
| Extraction lỗi | Có | Có nhưng failed | Không |

Không được gọi LLM extraction chỉ vì `mode=scenario`. Phải có rule thực tế từ `relevant_laws`.

---

## 2. Hiện trạng và lỗi phải sửa

| Vị trí | Hiện trạng | Ảnh hưởng |
|---|---|---|
| `RuleService.is_article` | nhận `label: list[str]`, nhưng `get_rule_by_law` truyền `law["label"]` là `str` | `"Article"` bị iterate từng ký tự → luôn `False` → không bao giờ lấy rule theo Article |
| `RuleService._load_rules` | gọi `source.get(...)` trước khi check `source` | `source=None` gây `AttributeError` thay vì lỗi nghiệp vụ |
| `RuleService._load_rules` | `_rule_by_article_id` append theo `node_id`, chưa dedupe rule | có thể trùng rule |
| `RuleService.retrieve_rules` | không dedupe, không giới hạn, không rank | nhiều law → prompt nổ, rule trùng |
| `RuleService.build_extraction_input` | truyền `rules: list[dict]` vào `FactExtractor.build_prompt(rule=...)` | `'list' object has no attribute 'get'` |
| `FactExtractor` | `build_prompt` / `validate_output` chỉ nhận 1 rule | không dùng được cho union predicate |
| `LegalRAGService.run_pipeline` | `top_k=1`, `legal_rules=[]` | thực tế không chạy rule/fact/verification |
| `LegalRAGService._run_fact_extraction` | trả `[]` | chưa có extraction thật |
| `LegalRAGService._run_verification` | trả `[]` | chưa gọi `evaluate_rule` |
| `container.py` | chưa có `RuleService` | RAG không có dependency rule |

---

## 3. Kiến trúc luồng sau khi sửa

```mermaid
flowchart TD
    Q["input + mode"] --> R["RetrievalService.retrieve_hybrid_and_graph(top_k=2)"]
    R --> L["relevant_laws (raw)"]
    L -->|mode=content| A["Question answering"]
    L -->|mode=scenario| RS["RuleService.retrieve_rules()"]
    RS -->|0 rule| A
    RS -->|có rule| P["RuleService.collect_predicates()"]
    P --> PR["FactExtractor.build_prompt_for_rules()"]
    PR --> LLM["LegalRAGService gọi LLM (stream=False)"]
    LLM --> RAW["raw JSON"]
    RAW --> V["FactExtractor.validate_output_for_rules()"]
    V --> E["evaluate_rule() từng rule"]
    E --> X["explanation + rule_status"]
    X --> C{"có verified result?"}
    C -->|có| A2["QA with verification prompt"]
    C -->|không| A1["QA thường"]
    A1 --> S["SSE delta/done"]
    A2 --> S
```

Thứ tự bắt buộc trong `run_pipeline`:

1. Retrieval.
2. **Retrieve rules trên `relevant_laws` raw trước khi format**, vì `RAGUtil.format_relevant_laws` có mutate `law` (pop `full_text`).
3. Format `relevant_laws` cho answer.
4. Scenario + có rule + có predicate → extraction → validation → verification.
5. Có verified result → answer bằng prompt with verification; ngược lại answer bằng prompt thường.

---

## 4. Contract chi tiết từng bước

### 4.1. Bước 1 — Retrieval

**File**: `backend/src/rag/rag_service.py`

Đổi:

```python
retrieval = self._retrieval_service.retrieve_hybrid_and_graph(
    query_text=input,
    top_k=2,
)
```

**Output**: `dict` với các key hiện có:

```json
{
  "input": "...",
  "relevant_laws": [
    {
      "node_id": "BLDS_2015_D117",
      "label": "Article",
      "score": 0.87,
      "rank": 1,
      "citation": "Điều 117 Bộ luật Dân sự 2015",
      "full_text": "...",
      "document_id": "BLDS_2015",
      "relationships": []
    }
  ],
  "relevant_documents": [],
  "flattened_with_descendants": []
}
```

Không đổi shape retrieval. Không dùng `flattened_with_descendants` cho rule retrieval.

---

### 4.2. Bước 2 — Rule retrieval

**File**: `backend/src/reasoning/rule_service.py`

#### 4.2.1. Sửa constructor

Thứ tự khởi tạo:

```python
self._predicate_catalogs: dict[str, dict] = self._load_rule_predicates_raw()
self._fact_extractor = FactExtractor(predicates_catalog=self._predicate_catalogs)
self.rule_predicates = self._load_rule_predicates()
self._load_rules()
```

Lý do: `_load_rules` cần `_fact_extractor` nếu sau này dùng `collect_rule_predicates`; hiện tại chỉ cần index nhưng vẫn nên tách đúng thứ tự.

#### 4.2.2. Sửa `is_article`

```python
def is_article(self, label: str | list[str]) -> bool:
    """Kiểm tra label có phải Article."""
    labels = [label] if isinstance(label, str) else label
    return LegalHierarchyLabels.Article in labels
```

#### 4.2.3. Sửa `_load_rules`

Check `source` trước khi `.get`:

```python
for rule in rules:
    rule_id = rule.get("id")
    if not rule_id:
        raise CustomException(...)

    source = rule.get("source")
    if not source:
        raise CustomException(...)

    node_ids = source.get("node_ids", [])
    if not node_ids:
        raise CustomException(...)

    self._rule_by_id[rule_id] = rule

    seen_articles: set[str] = set()
    for node_id in node_ids:
        self._rule_by_node_id[node_id].append(rule_id)
        article_id = extract_article_id(node_id)
        if article_id not in seen_articles:
            self._rule_by_article_id[article_id].append(rule_id)
            seen_articles.add(article_id)
```

Không gọi `validate_rule(...)` trong constructor vì một số node HNGĐ có thể chưa có trong graph/nodes hiện tại; validation offline giữ ở script.

#### 4.2.4. `retrieve_rules`

**Signature**:

```python
def retrieve_rules(
    self,
    relevant_laws: list[dict],
    max_articles: int = 5,
    max_rules: int = 12,
) -> list[dict]:
```

**Input**: `relevant_laws` raw, mỗi item cần `node_id`, `label`; optional `score`, `rank`.

**Thuật toán**:

1. Bỏ item thiếu `node_id`.
2. `article_id = extract_article_id(node_id)`.
3. Gom theo `article_id`, lưu:
   - `score`: max `law.get("score", 0)`
   - `rank`: min `law.get("rank", 10**9)`
   - `laws`: list law gốc
4. Sort group theo `score` giảm dần, `rank` tăng dần.
5. Lấy tối đa `max_articles` group.
6. Trong mỗi group:
   - pass 1: law có `label != "Article"` → `get_rule_by_law(law)` (exact node ưu tiên).
   - pass 2: law `label == "Article"` → `get_rule_by_law(law)`.
7. Dedupe theo `rule["id"]`, giữ thứ tự xuất hiện.
8. Cắt tối đa `max_rules`.

**Output**: `list[dict]`, mỗi item là rule object đầy đủ:

```json
{
  "schema_version": "1.0",
  "id": "BLDS_D117_K1_01",
  "source": {
    "node_ids": ["BLDS_2015_D117_K1"],
    "document_version": "ORIGINAL"
  },
  "kind": "REQUIREMENT",
  "when": {},
  "then": [],
  "unless": [],
  "links": [],
  "meta": {
    "status": "VERIFIED",
    "revision": 2,
    "description": "..."
  },
  "extensions": {}
}
```

**Log**:

```text
Rule retrieval: laws=2, articles=2, rules=3, truncated=false, rule_ids=[...]
```

**SSE**: `step=rule_retrieval`

```json
{
  "step": "rule_retrieval",
  "status": "completed",
  "data": {
    "relevant_law_count": 2,
    "article_count": 2,
    "rule_count": 3,
    "rule_ids": ["BLDS_D117_K1_01", "BLDS_D117_K2_01"],
    "pending_rule_ids": [],
    "truncated": false
  }
}
```

Nếu `rule_count=0`: chỉ emit event này, không emit `fact_extraction`/`verification`.

---

### 4.3. Bước 3 — Predicate union

**File**: `backend/src/reasoning/rule_service.py`

**Signature**:

```python
def collect_predicates(self, rules: list[dict]) -> list[str]:
```

**Input**: `list[rule]`.

**Xử lý**:

- Gọi `self._fact_extractor.collect_rule_predicates(rule)` cho từng rule.
- Dedupe, giữ thứ tự.
- Nếu predicate không có trong `self._predicate_catalogs` → raise `FactExtractionError`.
- Không lấy output predicate của `DERIVE`, `PERMIT`, `DENY_RECOGNITION` (đã đúng theo `collect_rule_predicates` hiện tại).

**Output**:

```json
[
  "transaction.is_civil_transaction",
  "transaction.participants_have_appropriate_capacity",
  "transaction.participants_voluntary"
]
```

**Log**:

```text
Predicate union: rules=3, predicates=5, names=[...]
```

---

### 4.4. Bước 4 — Build prompt extraction

**File**: `backend/src/reasoning/fact_extractor.py`

Thêm method mới, **giữ nguyên schema**:

```python
def build_prompt_for_rules(
    self,
    question: str,
    rules: list[Mapping[str, Any]],
) -> str:
```

**Xử lý**:

1. Validate `question` không rỗng.
2. Union predicate từ tất cả rule.
3. Lấy spec từ `self.predicates_catalog`.
4. Nếu predicate lạ → `FactExtractionError`.
5. Sinh prompt cùng format `build_prompt` hiện tại, chỉ đổi dòng rule id thành danh sách.

**Prompt contract**:

```text
Rule đang xét: BLDS_D117_K1_01, BLDS_D117_K2_01
Chỉ trích xuất dữ kiện thực tế. Không tự suy diễn kết luận pháp lý hay đánh giá đúng/sai.
Danh sách predicate được phép và mô tả:
{
  "transaction.is_civil_transaction": {
    "type": "boolean",
    "domain": "transaction",
    "description": "..."
  }
}

Schema JSON bắt buộc:
{
  "facts": {
    "transaction.is_civil_transaction": "<value theo type/enum>"
  },
  "missing_facts": [
    "<predicate chưa xác định>"
  ],
  "evidence": {
    "transaction.is_civil_transaction": "<trích dẫn ngắn từ input>"
  }
}

Tình huống cần phân tích:
<question>
```

Không thêm field nào ngoài `facts`, `missing_facts`, `evidence`.

**RuleService.build_extraction_input**:

```python
def build_extraction_input(self, input: str, rules: list[dict]) -> dict:
```

**Output**:

```json
{
  "input": "Người 14 tuổi gây thiệt hại...",
  "rule_ids": ["BLDS_D117_K1_01", "BLDS_D117_K2_01"],
  "predicate_names": ["transaction.is_civil_transaction", "..."],
  "prompt": "Rule đang xét: ..."
}
```

Đây là envelope nội bộ, không gửi nguyên object này cho LLM; chỉ gửi `prompt`.

---

### 4.5. Bước 5 — Gửi LLM extraction

**File**: `backend/src/rag/rag_service.py`

**Signature**:

```python
def _run_fact_extraction(
    self,
    input: str,
    legal_rules: list[dict],
) -> dict:
```

**Request**:

```python
task_cfg = TASK_REGISTRY[TaskId.LEGAL_FACT_EXTRACTION]

extraction_input = self._rule_service.build_extraction_input(
    input=input,
    rules=legal_rules,
)

messages = [
    {"role": "system", "content": task_cfg.system_prompt},
    {"role": "user", "content": extraction_input["prompt"]},
]

response = self._create_chat_completion(
    messages=messages,
    stream=False,
    params={
        "temperature": 0.0,
        "max_tokens": task_cfg.max_new_tokens,
    },
)
```

Lưu ý:

- `TaskConfig.stream=True` hiện tại **không dùng** cho extraction; phải override `stream=False` để lấy đủ JSON.
- Không dùng `MessageBuilder.create_messages_fact_extraction` vì prompt đó không chứa schema/predicate spec đầy đủ như `build_prompt_for_rules`.
- Không đổi `TaskConfig` của extraction.

**Response thô**:

```python
raw_content = response.choices[0].message.content
```

Có thể là:

- JSON thuần.
- JSON trong code fence ` ```json ... ``` `.
- Object đã parse (nếu client trả dict).

**Parse**: dùng `FactExtractor.parse_output(raw_content)` (thêm public method, delegate `_unwrap_model_output`).

**Log**:

```text
Fact extraction prompt (rule_ids=..., predicates=...):
<prompt>

Fact extraction raw response:
<raw_content>
```

Full prompt/raw chỉ ghi log, không đưa vào SSE.

**SSE**:

Running:

```json
{
  "step": "fact_extraction",
  "status": "running",
  "data": {
    "rule_ids": ["BLDS_D117_K1_01"],
    "predicate_count": 3
  }
}
```

Completed:

```json
{
  "step": "fact_extraction",
  "status": "completed",
  "data": {
    "rule_ids": ["BLDS_D117_K1_01"],
    "predicate_count": 3,
    "facts": {
      "transaction.is_civil_transaction": true
    },
    "missing_facts": [
      "transaction.participants_voluntary"
    ],
    "evidence_count": 1
  }
}
```

Failed (không làm sập SSE):

```json
{
  "step": "fact_extraction",
  "status": "failed",
  "data": {
    "error_code": "FACT_EXTRACTION_FAILED",
    "message": "Model trả về JSON không hợp lệ."
  }
}
```

Khi failed:

- Không chạy verification.
- Vẫn trả lời câu hỏi bằng legal context.
- Trong answer context ghi rõ chưa kiểm chứng được do thiếu dữ kiện trích xuất.

---

### 4.6. Bước 6 — Validate extraction output

**File**: `backend/src/reasoning/fact_extractor.py`

Thêm method mới:

```python
def validate_output_for_rules(
    self,
    output: Any,
    rules: list[Mapping[str, Any]],
) -> dict[str, Any]:
```

**Input**: output parse được từ LLM + toàn bộ rule.

**Union predicate**: giống `build_prompt_for_rules`.

**Validate**:

1. `output` phải là `dict`.
2. `facts` phải là `dict`.
3. Key trong `facts` phải thuộc union predicate; nếu không → lỗi.
4. Value `None` → bỏ qua.
5. Type/enum theo `predicates_catalog` (dùng lại `_validate_value`).
6. `missing_facts` phải là `list`, mọi item thuộc union.
7. Tự bổ sung predicate chưa có trong `facts` và chưa có trong `missing_facts` vào `missing_facts`.
8. `evidence` phải là `dict`; key phải nằm trong `normalized_facts`; value phải là `str`.
9. Evidence không bắt buộc là substring của input; nếu không phải substring → log warning, không fail.
10. Nếu có lỗi → raise `FactExtractionError` với message gộp, dedupe.

**Output** (đúng schema hiện có):

```json
{
  "facts": {
    "transaction.is_civil_transaction": true
  },
  "missing_facts": [
    "transaction.participants_voluntary"
  ],
  "evidence": {
    "transaction.is_civil_transaction": "người 14 tuổi gây thiệt hại"
  }
}
```

Refactor nhỏ:

- Tách logic chung của `validate_output` và `validate_output_for_rules` thành helper nhận `required_predicates`.
- Giữ `validate_output(output, rule)` nguyên behavior cho caller cũ.
- Thêm `parse_output(response) -> Any` public.

**RuleService.validate_extraction_output**:

```python
def validate_extraction_output(self, raw_output: Any, rules: list[dict]) -> dict:
```

Gọi `self._fact_extractor.parse_output` + `validate_output_for_rules`.

**Log**:

```text
Validated extraction: facts=2, missing=1, evidence=2, rules=3
```

Nếu lỗi:

```text
Fact extraction validation failed: <message>
```

---

### 4.7. Bước 7 — Verification từng rule

**File**: `backend/src/reasoning/rule_service.py`

**Signature**:

```python
def verify_rules(self, rules: list[dict], facts: dict) -> list[dict]:
```

**Xử lý**:

- Với mỗi rule, gọi:

```python
result = evaluate_rule(rule=rule, facts=facts)
result["rule_status"] = rule.get("meta", {}).get("status", "UNKNOWN")
```

- Giữ nguyên toàn bộ field của `evaluate_rule`.
- Thêm duy nhất field `rule_status` để phục vụ quyết định đã chốt.

**Output**:

```json
[
  {
    "rule_id": "BLDS_D117_K1_01",
    "rule_status": "VERIFIED",
    "applicability_status": "APPLICABLE",
    "compliance_status": "VIOLATED",
    "missing_facts": [],
    "derived_facts": {},
    "explanation": "Quy tắc [BLDS_D117_K1_01] có áp dụng nhưng tình huống vi phạm điều kiện/yêu cầu pháp lý bắt buộc (VIOLATED)."
  }
]
```

Không đổi output của `evaluate_rule` trong `evaluator.py`.

**SSE**: `step=verification`

```json
{
  "step": "verification",
  "status": "completed",
  "data": {
    "total_rules": 3,
    "evaluated_rules": 3,
    "pending_review_rules": 0,
    "applicability": {
      "APPLICABLE": 2,
      "NOT_APPLICABLE": 1,
      "INDETERMINATE": 0,
      "EXCEPTED": 0,
      "EXCEPTION_INDETERMINATE": 0
    },
    "compliance": {
      "VIOLATED": 1,
      "COMPLIANT": 1,
      "NOT_EVALUATED": 1,
      "INDETERMINATE": 0,
      "DERIVED": 0
    }
  }
}
```

Full verification result chỉ ghi log:

```text
Verification result:
<json>
```

---

### 4.8. Bước 8 — Lọc kết quả verification để đưa vào prompt

**File**: `backend/src/reasoning/rule_service.py`

**Signature**:

```python
def filter_verified_results(self, results: list[dict]) -> list[dict]:
```

**Lọc**:

- Chỉ lấy `rule_status == "VERIFIED"`.
- Bỏ `PENDING_REVIEW`, `DRAFT`, `DEPRECATED`.
- Giữ nguyên toàn bộ field của `evaluate_rule`, gồm `explanation`.

**Output**:

```json
[
  {
    "rule_id": "BLDS_D117_K1_01",
    "rule_status": "VERIFIED",
    "applicability_status": "APPLICABLE",
    "compliance_status": "VIOLATED",
    "missing_facts": [],
    "derived_facts": {},
    "explanation": "Quy tắc [BLDS_D117_K1_01] có áp dụng nhưng tình huống vi phạm điều kiện/yêu cầu pháp lý bắt buộc (VIOLATED)."
  }
]
```

Không gắn citation_id mới cho rule. Citation của câu trả lời vẫn lấy từ `relevant_laws` và `LEGAL_CONTEXT`.

Không append trực tiếp verification vào `LEGAL_CONTEXT`. Verification là **nguồn dữ liệu riêng**, phải đi vào một prompt QA riêng để LLM biết rõ đâu là căn cứ pháp luật, đâu là kết quả kiểm chứng nội bộ.

`build_verification_context(results) -> str` chỉ dùng để log/debug, không đưa vào prompt.

---

### 4.9. Bước 9 — Question answering with verification prompt

**File**: `backend/src/rag/task_registry.py`

Hiện tại `LEGAL_QUESTION_ANSWERING` chỉ có `{input}` + `{legal_context}`. Bổ sung task `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION` (đã có enum nhưng config còn sơ sài) với prompt tương tự QA thường, thêm 2 khối dữ liệu:

- `VERIFIED_FACTS`: output extraction đã validate.
- `RULE_VERIFICATION`: kết quả `evaluate_rule` đã lọc `rule_status=VERIFIED`, kèm `explanation`.

#### 4.9.1. TaskConfig mới

Giữ nguyên system prompt của `LEGAL_QUESTION_ANSWERING`.

User prompt:

```text
TASK: LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION

Nhiệm vụ:
- Trả lời QUESTION dựa trên LEGAL_CONTEXT.
- Sử dụng VERIFIED_FACTS như dữ kiện thực tế đã được trích xuất và kiểm tra.
- Sử dụng RULE_VERIFICATION như kết quả đối chiếu rule đã có sẵn giải thích.
- Không tự bổ sung tình tiết ngoài QUESTION và VERIFIED_FACTS.
- Không tự tạo kết luận pháp lý ngoài RULE_VERIFICATION và LEGAL_CONTEXT.
- Nếu VERIFIED_FACTS thiếu dữ kiện, hoặc RULE_VERIFICATION có missing_facts, phải nêu rõ giới hạn kết luận.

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
   - rule nào áp dụng / không áp dụng;
   - trạng thái tuân thủ / vi phạm / chưa đủ dữ kiện;
   - giải thích đã có sẵn;
   - dữ kiện còn thiếu.
4. Trả lời trực tiếp câu hỏi, nêu rõ phần chưa đủ căn cứ xác định.

QUESTION: {input}
LEGAL_CONTEXT: {legal_context}
VERIFIED_FACTS: {verified_facts}
RULE_VERIFICATION: {rule_verification}
```

Config:

```python
TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION: TaskConfig(
    task_id=TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION,
    system_prompt=TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING].system_prompt,
    user_prompt="""...""",
    thinking=False,
    max_new_tokens=4096,
    max_seq_length=8192,
    output_format="text",
    stream=True,
    params=TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING].params,
)
```

#### 4.9.2. MessageBuilder

Thêm:

```python
@staticmethod
def create_messages_qa_with_verification(
    task_config: TaskConfig,
    input: str,
    legal_context: str,
    verified_facts: dict,
    rule_verification: list[dict],
) -> list[dict[str, str]]:
```

Fill prompt bằng:

```python
task_config.user_prompt.format(
    input=input,
    legal_context=legal_context,
    verified_facts=json.dumps(verified_facts, ensure_ascii=False, indent=2),
    rule_verification=json.dumps(rule_verification, ensure_ascii=False, indent=2),
)
```

#### 4.9.3. Dữ liệu đưa vào prompt

`VERIFIED_FACTS` giữ đúng schema extraction:

```json
{
  "facts": {
    "transaction.is_civil_transaction": true
  },
  "missing_facts": [
    "transaction.participants_voluntary"
  ],
  "evidence": {
    "transaction.is_civil_transaction": "người 14 tuổi gây thiệt hại"
  }
}
```

`RULE_VERIFICATION` là list kết quả đã lọc:

```json
[
  {
    "rule_id": "BLDS_D117_K1_01",
    "rule_status": "VERIFIED",
    "applicability_status": "APPLICABLE",
    "compliance_status": "VIOLATED",
    "missing_facts": [],
    "derived_facts": {},
    "explanation": "Quy tắc [BLDS_D117_K1_01] có áp dụng nhưng tình huống vi phạm điều kiện/yêu cầu pháp lý bắt buộc (VIOLATED)."
  }
]
```

Quy tắc lọc:

- Chỉ `rule_status == "VERIFIED"`.
- Bỏ `PENDING_REVIEW`, `DRAFT`, `DEPRECATED`.
- Không đưa raw rule JSON vào prompt; chỉ đưa kết quả verification + explanation.

#### 4.9.4. Chọn nhánh QA

**File**: `backend/src/rag/rag_service.py`

```python
verified_rule_results = self._rule_service.filter_verified_results(
    results=verification_results
)

if verified_rule_results:
    answer_result = self._run_question_answering_with_verification(
        input=input,
        relevant_laws=formatted_relevant_laws,
        verified_facts=facts,
        verification_results=verified_rule_results,
    )
else:
    answer_result = self._run_question_answering(
        input=input,
        relevant_laws=formatted_relevant_laws,
    )
```

Điều kiện:

- Có ít nhất 1 result `rule_status=VERIFIED` → dùng prompt with verification.
- Không có verified result → dùng prompt QA thường.
- `mode=content` → luôn dùng prompt QA thường.
- Có rule nhưng extraction failed → dùng prompt QA thường, kèm giới hạn “chưa kiểm chứng”.

#### 4.9.5. `_run_question_answering_with_verification`

```python
def _run_question_answering_with_verification(
    self,
    input: str,
    relevant_laws: list[dict],
    verified_facts: dict,
    verification_results: list[dict],
):
```

Xử lý:

1. `legal_context = format_legal_context(...)`.
2. `task_cfg = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION]`.
3. `messages = MessageBuilder.create_messages_qa_with_verification(...)`.
4. Gọi `_create_chat_completion(messages=messages, stream=task_cfg.stream, params=task_cfg.params)`.
5. Trả string hoặc iterator giống `_run_question_answering`.

Log:

```text
QA with verification: rules=2, facts=3, missing=1
```

Không thay đổi `done` event.

---

## 5. SSE contract tổng thể

### `mode=content`

```text
meta
step retrieval completed
delta...
done
```

Không có `rule_retrieval`, `fact_extraction`, `verification`.

### `mode=scenario`, không có rule

```text
meta
step retrieval completed
step rule_retrieval completed (rule_count=0)
delta...
done
```

### `mode=scenario`, có rule, extraction thành công

```text
meta
step retrieval completed
step rule_retrieval completed
step fact_extraction running
step fact_extraction completed
step verification running
step verification completed
delta...
done
```

### `mode=scenario`, có rule, extraction lỗi

```text
meta
step retrieval completed
step rule_retrieval completed
step fact_extraction running
step fact_extraction failed
delta...
done
```

Không emit `verification`.

`done` giữ nguyên contract hiện tại:

```json
{
  "answer": "...",
  "citations": [],
  "relevant_laws": [],
  "relevant_documents": [],
  "usage": {}
}
```

Không thêm facts/verification vào `done` ở plan này.

---

## 6. Thay đổi file chi tiết

### 6.1. `backend/src/reasoning/rule_service.py`

- Sửa `is_article` nhận `str | list[str]`.
- Sửa `_load_rules`:
  - check `source` trước `.get`;
  - dedupe article;
  - `-> None`;
  - không validate node existence trong constructor.
- Sửa `retrieve_rules`:
  - thêm `max_articles=5`, `max_rules=12`;
  - gom theo Article, rank, exact-node ưu tiên;
  - dedupe.
- Thêm:
  - `collect_predicates(rules) -> list[str]`
  - `build_extraction_input(input, rules) -> dict`
  - `validate_extraction_output(raw_output, rules) -> dict`
  - `verify_rules(rules, facts) -> list[dict]`
  - `filter_verified_results(results) -> list[dict]`
  - `build_verification_context(results) -> str` (chỉ log/debug)
- Giữ `collect_rule_predicates(rule)` cho backward compatibility.
- `_rule_by_id: dict[str, dict]`, `_rule_by_*: defaultdict[str, list[str]]`.
- Import `evaluate_rule`, `FactExtractionError`.

### 6.2. `backend/src/reasoning/fact_extractor.py`

- Thêm `collect_rules_predicates(rules) -> list[str]` (union, dedupe, validate catalog).
- Thêm `build_prompt_for_rules(question, rules) -> str`.
- Thêm `validate_output_for_rules(output, rules) -> dict`.
- Thêm `parse_output(response) -> Any` public.
- Refactor helper validate dùng chung; giữ `build_prompt` / `validate_output` cũ.
- Không đổi schema output.

### 6.3. `backend/src/rag/rag_service.py`

- `run_pipeline`:
  - `top_k=2`;
  - `legal_rules = self._rule_service.retrieve_rules(...)` trước `format_relevant_laws`;
  - emit `rule_retrieval`;
  - scenario + rule → extraction → verification;
  - truyền `verification_results` vào answer.
- `_run_fact_extraction`:
  - build prompt qua `RuleService`;
  - gọi LLM `stream=False`;
  - parse + validate;
  - trả `{facts, missing_facts, evidence}`.
- `_run_verification`:
  - gọi `RuleService.verify_rules`.
- `_run_question_answering`:
  - giữ nguyên cho content / không có verified result.
- `_run_question_answering_with_verification`:
  - dùng `TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`;
  - nhận `verified_facts` + `verification_results` đã lọc `VERIFIED`;
  - gọi `MessageBuilder.create_messages_qa_with_verification`.
- Thêm helper `_summarize_verification` (private) để tạo SSE summary.
- Bắt `FactExtractionError`, emit step failed, tiếp tục answer.

### 6.3.1. `backend/src/rag/task_registry.py`

- Cập nhật `TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`:
  - system prompt giống `LEGAL_QUESTION_ANSWERING`;
  - user prompt có thêm `{verified_facts}` và `{rule_verification}`;
  - giữ `stream=True`, `max_new_tokens=4096`, `max_seq_length=8192`;
  - params giống QA thường.
- Thêm `MessageBuilder.create_messages_qa_with_verification(...)`.
- Không đổi prompt `LEGAL_FACT_EXTRACTION` ngoài việc dùng `build_prompt_for_rules`.
- Không đổi prompt `LEGAL_QUESTION_ANSWERING`.

### 6.4. `backend/src/common/container.py`

- Import `RuleService`.
- `AppServices` thêm:

```python
rule_service: RuleService
```

- Khởi tạo:

```python
rule_service = RuleService()
legal_rag_service = LegalRAGService(
    retrieval_service=retrieval_service,
    rule_service=rule_service,
)
```

- Trả `rule_service` trong `AppServices`.
- Cập nhật docstring `AppServices`.

### 6.5. `backend/scripts/test_rule_fact_extraction.py` (mới)

Script thủ công, không phải pytest:

- Load `backend/scripts/test_retrieval_result.json` → `relevant_laws`.
- `RuleService.retrieve_rules(...)` → in rule ids, status, article ids.
- `collect_predicates` → in predicate names.
- `build_extraction_input` → in prompt.
- Optional `--live`:
  - gọi `LegalRAGService._run_fact_extraction` với OpenAI client;
  - in facts/missing/evidence;
  - `verify_rules` → in verification.
- Optional `--rules-only`: chỉ chạy rule retrieval, không gọi LLM.

Mục đích: debug contract trước khi chạy API.

---

## 7. Logging và debug

Dùng `setup_logger` hiện có, không `import logging`.

Các log bắt buộc:

| Bước | Nội dung |
|---|---|
| Rule load | `Loaded N rules; articles=M; nodes=K` |
| Rule retrieval | input law ids, article ids, rule ids, truncated |
| Predicate | rule count, predicate count, names |
| Prompt | full prompt ở `DEBUG` |
| Raw response | full raw ở `DEBUG` |
| Validated output | facts count, missing count, evidence count |
| Verification | full results ở `DEBUG`, summary ở `INFO` |
| Answer context | độ dài context, số rule đưa vào context |

Không log:

- API key.
- Authorization header.
- Toàn bộ tài liệu nếu quá dài (chỉ log prompt extraction, vốn đã giới hạn).

---

## 8. Error handling

| Tình huống | Hành vi |
|---|---|
| `relevant_laws` rỗng | Không rule, không extraction, trả lời content |
| Không có rule | Emit `rule_retrieval` với `rule_count=0`, bỏ qua extraction |
| Rule thiếu `source`/`node_ids` | Raise `CustomException` lúc load |
| Predicate lạ trong rule | Raise `FactExtractionError` khi build prompt |
| LLM trả JSON lỗi | Emit `fact_extraction failed`, bỏ verification, tiếp tục answer |
| LLM trả predicate lạ | Raise `FactExtractionError`, same as above |
| `facts` sai type/enum | Raise `FactExtractionError`, same as above |
| `missing_facts` rỗng | Hợp lệ; evaluator tự trả `INDETERMINATE` nếu thiếu |
| Rule `PENDING_REVIEW` | Vẫn evaluate, gắn `rule_status`, không đưa vào answer context |
| Retrieval lỗi | Giữ behavior hiện tại của `RetrievalService` |

Nguyên tắc: lỗi extraction **không** làm mất câu trả lời; nhưng câu trả lời phải nêu rõ chưa kiểm chứng được.

---

## 9. Test plan

### 9.1. Offline, không cần LLM

1. **Article-level match**
   - Input law: `BLDS_2015_D117` label `Article`.
   - Kỳ vọng: `retrieve_rules` trả `BLDS_D117_K1_01`, `BLDS_D117_K2_01`.
   - Đây là test bắt lỗi `is_article`.

2. **Clause-level exact match**
   - Input law: `BLDS_2015_D117_K1` label `Clause`.
   - Kỳ vọng: rule `BLDS_D117_K1_01`; không cần Article fallback.

3. **Dedupe**
   - Input gồm cả `BLDS_2015_D117` và `BLDS_2015_D117_K1`.
   - Kỳ vọng: không trùng rule id.

4. **Cap**
   - Input nhiều law.
   - Kỳ vọng: `article_count <= 5`, `rule_count <= 12`, `truncated=true` nếu bị cắt.

5. **No rule**
   - Input law không map rule.
   - Kỳ vọng: `rules=[]`, không lỗi.

6. **Pending rule**
   - Input law map `HNGD_D74_01`.
   - Kỳ vọng: rule có trong retrieval, `rule_status=PENDING_REVIEW`, không có trong verification context.

7. **Predicate union**
   - 2 rule khác nhau, có predicate trùng.
   - Kỳ vọng: predicate list không trùng, đúng catalog.

8. **Prompt schema**
   - Prompt chứa đúng 3 key `facts`, `missing_facts`, `evidence`.
   - Không có key lạ.

### 9.2. Validation, không cần LLM

9. **Output hợp lệ**
   - `{facts, missing_facts, evidence}` đúng type.
   - Kỳ vọng: pass, missing được bổ sung nếu thiếu.

10. **Predicate lạ**
    - `facts` có key ngoài union.
    - Kỳ vọng: `FactExtractionError`.

11. **Sai type**
    - Boolean nhận string.
    - Kỳ vọng: `FactExtractionError`.

12. **Enum sai**
    - Giá trị ngoài `allowed_values`.
    - Kỳ vọng: `FactExtractionError`.

13. **Evidence sai**
    - `evidence` không phải dict.
    - Kỳ vọng: `FactExtractionError`.

### 9.3. Verification, không cần LLM

14. **Violated**
    - Rule D117 K1, facts cho thấy không tự nguyện.
    - Kỳ vọng: `applicability=APPLICABLE`, `compliance=VIOLATED`.

15. **Indeterminate**
    - Thiếu predicate trong `when`.
    - Kỳ vọng: `applicability=INDETERMINATE`, `missing_facts` đúng.

16. **Not applicable**
    - `when` FALSE.
    - Kỳ vọng: `NOT_APPLICABLE`.

### 9.4. Live LLM

17. **Scenario D117**
    - Query: giao dịch dân sự do người chưa thành niên xác lập.
    - Kỳ vọng: có rule, có extraction, verification, answer có citation.
    - Kiểm tra SSE đúng thứ tự event.

18. **Content**
    - `mode=content`.
    - Kỳ vọng: không có `rule_retrieval`/`fact_extraction`/`verification`.

19. **Extraction lỗi**
    - Giả lập raw response `"not json"`.
    - Kỳ vọng: step failed, vẫn có answer, không crash.

20. **QA with verification prompt**
    - Có verified rule result.
    - Kỳ vọng: `_run_question_answering_with_verification` được gọi; prompt chứa `VERIFIED_FACTS` và `RULE_VERIFICATION`; không chứa rule `PENDING_REVIEW`.

21. **QA thường**
    - `mode=content` hoặc không có verified result.
    - Kỳ vọng: dùng `LEGAL_QUESTION_ANSWERING`, prompt không có `VERIFIED_FACTS`/`RULE_VERIFICATION`.

22. **Chỉ có pending rule**
    - Verification chỉ trả `PENDING_REVIEW`.
    - Kỳ vọng: dùng QA thường, không dùng prompt with verification.

---

## 10. Acceptance criteria

- [ ] `RuleService()` load 45 rule không lỗi, index đúng.
- [ ] `BLDS_2015_D117` (Article) trả được rule D117.
- [ ] `relevant_laws` nhiều law → rule dedupe, tối đa 5 Article / 12 rule.
- [ ] `mode=content` không chạy rule/fact/verification.
- [ ] `mode=scenario` không có rule → không chạy extraction.
- [ ] `mode=scenario` có rule nhưng predicate rỗng → không gọi LLM extraction.
- [ ] `mode=scenario` có rule + predicate → đúng 1 LLM extraction call cho union predicate.
- [ ] LLM output đúng schema `{facts, missing_facts, evidence}`.
- [ ] Validate theo union, evaluate từng rule.
- [ ] `PENDING_REVIEW` có trong debug, không có trong context kết luận.
- [ ] Có verified result → dùng prompt `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`.
- [ ] Prompt with verification chứa đúng `VERIFIED_FACTS` + `RULE_VERIFICATION`, không chứa `PENDING_REVIEW`.
- [ ] Không có verified result → dùng prompt `LEGAL_QUESTION_ANSWERING` thường.
- [ ] SSE chỉ trả summary; full prompt/raw ở log.
- [ ] Extraction lỗi không làm mất answer.
- [ ] Không có dataset train / fine-tune / experiment trong plan này.
- [ ] `py_compile` pass các file sửa.
- [ ] Script `test_rule_fact_extraction.py` chạy được.

---

## 11. Thứ tự triển khai

### Phase 1 — RuleService index + retrieval

- [ ] Sửa `is_article`.
- [ ] Sửa `_load_rules`.
- [ ] Sửa `retrieve_rules` (dedupe, rank, cap).
- [ ] Chạy `test_neuro_symble_love.py` với `test_retrieval_result.json`.
- [ ] Kiểm tra Article-level D117.

### Phase 2 — FactExtractor multi-rule

- [ ] Thêm `collect_rules_predicates`.
- [ ] Thêm `build_prompt_for_rules`.
- [ ] Thêm `validate_output_for_rules`.
- [ ] Thêm `parse_output`.
- [ ] Refactor helper, giữ `validate_output` cũ.
- [ ] Test offline schema/type/enum.

### Phase 3 — RAG wiring

- [ ] `container.py` thêm `RuleService`.
- [ ] `LegalRAGService.__init__` nhận `rule_service`.
- [ ] `run_pipeline` `top_k=2`, retrieve rule trước format.
- [ ] `_run_fact_extraction` gọi LLM `stream=False`.
- [ ] `_run_verification` gọi `verify_rules`.
- [ ] Cập nhật prompt `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`.
- [ ] Thêm `MessageBuilder.create_messages_qa_with_verification`.
- [ ] `_run_question_answering_with_verification` cho nhánh có verified result.
- [ ] Fallback `_run_question_answering` cho content / không verified result.
- [ ] SSE step summary.

### Phase 4 — Debug script + test

- [ ] Tạo `backend/scripts/test_rule_fact_extraction.py`.
- [ ] Chạy offline.
- [ ] Chạy live với 1 câu D117.
- [ ] Kiểm tra log prompt/raw/validation/verification.

### Phase 5 — Dọn dẹp

- [ ] `black` line-length 88.
- [ ] `isort` profile black.
- [ ] Docstring đầy đủ cho method mới.
- [ ] Không thêm comment không cần thiết.
- [ ] Kiểm tra không dùng `os.getenv`, không `import logging`.

---

## 12. Ngoài phạm vi

- Không lưu DB, không làm Phase 2 `rag.sessions/messages/runs`.
- Không auto-follow `rule.links`.
- Không sửa rule JSON.
- Không sửa frontend.
- Không đổi schema `evaluate_rule`.
- Không thêm citation_id mới cho rule.
- Không validate node existence trong constructor (để tránh fail do HNGĐ thiếu node).
- Không thêm pytest suite; dùng script thủ công theo hiện trạng repo.
- **Không tạo dataset train, không fine-tune, không chạy thực nghiệm định lượng.** Fact extraction và QA-with-verification chỉ dùng prompt + LLM zero-shot.
- Không đánh giá chất lượng model extraction trong plan này; chỉ đảm bảo contract prompt/JSON và debug log.

---

## 13. Rủi ro và cách giảm

| Rủi ro | Giảm thiểu |
|---|---|
| `is_article` sai làm mất toàn bộ rule Article | Test D117 Article-level là gate bắt buộc |
| LLM trả JSON lỗi | Parse code fence + bắt `FactExtractionError`, emit step failed |
| Prompt quá dài do nhiều rule | Cap 5 Article / 12 rule, dedupe predicate |
| Rule PENDING_REVIEW lọt vào kết luận | Filter `rule_status=VERIFIED` khi build context |
| `format_relevant_laws` mutate `full_text` | Retrieve rule trước khi format |
| Evidence không phải trích dẫn thật | Chỉ warning, không hard-fail ở v1 |
| Trùng rule do nhiều law | Dedupe theo `rule["id"]` |
| Rule lạ predicate | Fail sớm khi build prompt, log rõ predicate |

---

## 14. Ghi chú plan index

- Plan này dùng index **15** theo `docs/plans/PLAN_INDEX.md` (max hiện tại 14).
- Tên file đề xuất khi chuyển sang thư mục repo: `docs/plans/V15_backend_rule-fact-extraction-pipeline.md`.
- Khi rời Plan mode cần:
  1. Copy file này vào `docs/plans/`.
  2. Cập nhật `docs/plans/PLAN_INDEX.md` (index 15, scope `backend`, task `rule-fact-extraction-pipeline`, trạng thái `Kế hoạch`).
