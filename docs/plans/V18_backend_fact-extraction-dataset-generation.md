# V18 — Sinh dataset fact extraction & biến thể từ QA scenario

## Trạng thái

- **Trạng thái:** Đã triển khai code + notebook; chưa chạy live LLM.
- **Người thực hiện:** AI coding agent.
- **Thời gian:** 2026-12-12.
- **Scope:** `backend`
- **Notebook:** `backend/notebooks/12_fact_extraction_dataset_generation.ipynb`
- **Nguyên tắc:** code mới chỉ nằm trong `src/generation/fact_extraction/`; không sửa code cũ; tái sử dụng `reasoning/fact_extractor.py` và `reasoning/rule_service.py`.

---

## 1. Mục tiêu

Sinh dataset phục vụ fact extraction và QA có verification từ QA dataset hiện có.

Các mục tiêu:

1. Lọc scenario để sinh facts và biến thể.
2. Gộp toàn bộ content QA vào dataset cuối.
3. Collect đầy đủ rules + predicate descriptions theo `article_id`.
4. Gọi LLM trích facts cho tình huống gốc.
5. Sinh 10 biến thể facts cho mỗi tình huống gốc.
6. Chạy verification rules + facts cho row gốc.
7. Sinh `answers.with_verification` cho row gốc đủ điều kiện.
8. Mọi row đều có đầy đủ keys; thiếu dữ liệu để `null`/rỗng.

---

## 2. Yêu cầu chi tiết

### 2.1. Nguồn dữ liệu

- Input: `backend/data/datasets/qa/synthetic_qa_v3_with_split.jsonl`
- Chỉ row `qa_type = "scenario"` được dùng để sinh facts/biến thể.
- Toàn bộ content QA vẫn được gộp vào dataset cuối.
- Giữ `split` gốc.

### 2.2. Rules & predicates

- Rules lấy từ `backend/data/processed/rule_graph_context_all.json`.
- Predicate catalog lấy từ `backend/data/rules/catalogs/predicates.json`.
- Mỗi scenario row có:
  - `rules.rule_ids`
  - `rules.rule_bundle`: full rule object
  - `rules.predicate_specs`: full catalog entry
- Không gửi toàn bộ predicate catalog; chỉ gửi union predicate của rule bundle.

### 2.3. Tái sử dụng reasoning

Không viết lại logic đã có.

- Fact extraction prompt + validate:
  - dùng `backend/src/reasoning/fact_extractor.py`
  - `FactExtractor.build_prompt_for_rules()`
  - `FactExtractor.validate_output_for_rules()`
- Verify rules + facts:
  - dùng `backend/src/reasoning/rule_service.py`
  - `RuleService.verify_rules()`
- Generation code chỉ làm:
  - collect rules;
  - gọi LLM API;
  - parse output;
  - lưu dữ liệu;
  - chuyển verification sang narrative gửi LLM.

### 2.4. Fact extraction

- Facts do LLM trích xuất từ tình huống.
- Không ép nếu input không nêu.
- Fact không xác định → `facts.missing`.
- Validator dùng lại của `FactExtractor`:
  - predicate hợp lệ;
  - type/enum;
  - evidence grounding;
  - missing facts suy ra từ facts.

### 2.5. Biến thể

- Mỗi tình huống gốc sinh **10 biến thể** (config được).
- Biến thể chỉ phục vụ fact extraction.
- Biến thể **không verify**, **không sinh answer**.
- Biến thể đa dạng:
  - thiếu facts;
  - đủ facts;
  - dư facts;
  - đổi enum/categorical;
  - đổi số;
  - đổi boolean;
  - contradiction;
  - thêm/bớt facts.
- Mỗi biến thể khác bản gốc ít nhất 1 fact.
- Các biến thể không trùng nhau.
- Lưu **tất cả biến thể dạng list trong 1 file JSONL**, không tách file theo source/article.

### 2.6. Verification & answer

- Chỉ row gốc có rules mới verify.
- Chỉ row gốc có:
  - facts;
  - rules;
  - verification results;
  mới sinh `answers.with_verification`.
- Không có verification → `answers.with_verification = null`, giữ `answers.original`.
- `answers.with_verification` phải:
  - tự nhiên;
  - dựa trên input + legal context + facts + verification;
  - giải thích thỏa/không thỏa/thiếu dữ kiện;
  - có citation pháp luật `[n]`;
  - không có rule ID;
  - không có predicate name;
  - không có “theo rule_verification”;
  - không copy thô kết quả verification.

### 2.7. Key `answers`

Bỏ key `answer` / `answer_with_verification` top-level.

Dùng:

```json
"answers": {
  "original": "string | null",
  "with_verification": "string | null"
}
```

- Content row: `answers.original` = answer gốc, `answers.with_verification = null`.
- Scenario original: `answers.original` = answer gốc, `answers.with_verification` = sinh nếu đủ điều kiện.
- Variant: cả hai `null`.

---

## 3. Format dữ liệu

### 3.1. File output

Tất cả lưu trong:

```text
backend/data/datasets/fact_extraction/
```

Các file:

**Kết quả cuối cùng bắt buộc phải có:**

```text
variants.json
all_rows.jsonl
fact_extraction_calls.json
answer_with_verification_calls.json
```

- `variants.json`: 1 file JSON duy nhất, dạng list, chứa row gốc + `variants[]`.
- `all_rows.jsonl`: toàn bộ row gốc của 2 loại QA (content + scenario), đủ keys, có cả row có verification và row không có verification.
- `fact_extraction_calls.json`: 1 file JSON duy nhất, dạng list, lưu **mọi lần gọi LLM trích facts**, accepted và rejected.
- `answer_with_verification_calls.json`: 1 file JSON duy nhất, dạng list, lưu **mọi lần gọi LLM sinh answer_with_verification**, accepted và rejected.

File trung gian:

```text
step1_all_rows_base.jsonl
step3_verification.jsonl
reports/run_summary.json
```

Không tạo file JSON riêng theo `source_id`/`article_id`.

### 3.2. Schema row chuẩn

```json
{
  "row_id": "string",
  "source_id": "string",
  "variant_index": 0,
  "row_type": "original | variant | null",
  "article_id": "string | null",
  "split": "train | val | test",
  "qa_type": "content | scenario",
  "category": "string",
  "source": "synthetic",
  "question": "string",
  "answers": {
    "original": "string | null",
    "with_verification": "string | null"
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
  },
  "generation_meta": {}
}
```

### 3.2.1. File call LLM

Tách đúng 2 loại call, mỗi loại một file JSON dạng list:

- `fact_extraction_calls.json`
- `answer_with_verification_calls.json`

Mỗi file lưu **mọi lần gọi LLM** của loại đó, kể cả rejected.

```json
[
  {
    "call_id": "string",
    "source_id": "string",
    "row_id": "string",
    "call_type": "fact | answer_with_verification",
    "attempt": 1,
    "status": "accepted | rejected",
    "model": "qwen-finetuned",
    "prompt_version": "fact_extraction_v1",
    "messages": [],
    "raw_response": "string",
    "parsed_response": {},
    "validation_errors": [],
    "created_at": "2026-12-12T10:00:00"
  }
]
```

Quy tắc:

- Không tách file theo source/article.
- Không bỏ call rejected.
- `messages` lưu đầy đủ system + user prompt đã gửi.
- `raw_response` lưu nguyên văn response.
- `validation_errors` lưu lỗi validate/guard nếu reject.
- Với call `fact`: `parsed_response` là facts + variants.
- Với call `answer_with_verification`: `parsed_response` là answer.

### 3.3. Row content

- `qa_type = "content"`
- `row_type = null` (content không phải original/variant scenario)
- `variant_index = 0`
- `rules = {rule_ids: [], rule_bundle: [], predicate_specs: {}}`
- `facts = {values: {}, missing: [], evidence: {}}`
- `verification = {results: [], narrative: []}`
- `answers.original` = answer gốc
- `answers.with_verification = null`

### 3.4. Row scenario original

- `row_type = "original"`
- `variant_index = 0`
- Có rules, facts, verification.
- `answers.original` = answer gốc.
- `answers.with_verification` = sinh nếu đủ điều kiện, ngược lại `null`.

### 3.5. Row variant

- `row_type = "variant"`
- `variant_index = 1..10`
- Có rules, facts.
- `answers.original = null`
- `answers.with_verification = null`
- `verification = {results: [], narrative: []}`

### 3.6. `verification.narrative`

Đây là phần gửi LLM, không phải raw verification.

```json
[
  {
    "legal_basis": "Điều 8 khoản 1 Luật Hôn nhân và gia đình 2014",
    "status": "APPLICABLE",
    "compliance": "COMPLIANT",
    "satisfied": [
      {
        "condition": "Tuổi tròn của bên nam tại thời điểm kết hôn",
        "expected": 20,
        "actual": 28,
        "result": "TRUE"
      }
    ],
    "failed": [
      {
        "condition": "Tuổi tròn của bên nữ tại thời điểm kết hôn",
        "expected": 18,
        "actual": 17,
        "result": "FALSE"
      }
    ],
    "missing": []
  }
]
```

Không chứa:
- rule ID;
- predicate name;
- raw status key khó hiểu.

### 3.7. `generation_meta`

```json
{
  "prompt_version": "fact_extraction_v1",
  "model": "qwen-finetuned",
  "mutation": {
    "changed_predicates": ["person.male_age"],
    "before": {"person.male_age": 25},
    "after": {"person.male_age": 17}
  },
  "created_at": "2026-12-12T10:00:00"
}
```

- Content/original: `mutation = null`.
- Variant: `mutation` bắt buộc.

---

## 4. Các phase và công việc

### Phase 1 — Collect rules

1. Load toàn bộ QA JSONL.
2. Tách:
   - content rows;
   - scenario rows.
3. Chuẩn hoá tất cả row về schema chung.
4. Với scenario:
   - map `article_id` → rules;
   - gắn full `rule_bundle`;
   - gắn `predicate_specs`.
5. Ghi:
   - `step1_all_rows_base.jsonl`.

**Output:** content + scenario rows đầy đủ keys, scenario đã có rules.

### Phase 2 — LLM extract facts + sinh biến thể

1. Với mỗi scenario row:
   - dùng prompt `FactExtractor.build_prompt_for_rules()`;
   - gửi kèm yêu cầu sinh 10 biến thể;
   - output gồm original facts + variants.
2. Parse output.
3. Validate bằng `FactExtractor.validate_output_for_rules()`.
4. Validate biến thể:
   - khác bản gốc;
   - không trùng nhau;
   - đủ 10.
5. Ghi mọi lần gọi LLM fact vào `fact_extraction_calls.json`:
   - accepted/rejected đều lưu;
   - lưu messages, raw_response, parsed_response, validation_errors.
6. Ghi **một file JSON duy nhất**:
   - `variants.json`
   - dạng list, mỗi phần tử là một tình huống gốc:

```json
[
  {
    "row_id": "...",
    "source_id": "...",
    "variant_index": 0,
    "row_type": "original",
    "article_id": "...",
    "split": "train",
    "qa_type": "scenario",
    "category": "...",
    "source": "synthetic",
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
    },
    "generation_meta": {},
    "variants": [
      {
        "variant_index": 1,
        "question": "...",
        "facts": {
          "values": {},
          "missing": [],
          "evidence": {}
        },
        "mutation": {}
      }
    ]
  }
]
```

Lưu ý: phần tử trong `variants.json` giữ **nguyên key row gốc**, chỉ thêm key `variants[]`.

**Output:** một file `variants.json` chứa list row gốc + 10 biến thể. Không verify biến thể.

### Phase 3 — Verify row gốc

1. Lọc row `row_type = "original"` có rules.
2. Gọi `RuleService.verify_rules(
   rules=rule_bundle,
   facts=facts.values
)`.
3. Chuyển raw verification → `verification.narrative`:
   - map rule source → citation pháp luật;
   - bỏ rule ID;
   - bỏ predicate name.
4. Ghi:
   - `step3_verification.jsonl`.

**Output:** verification cho row gốc.

### Phase 4 — Answer + merge dataset

1. Lọc row gốc có:
   - facts;
   - rules;
   - verification results.
2. Build prompt bằng task QA-with-verification của Qwen fine-tuned:
   - dùng `TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`;
   - dùng `MessageBuilder.create_messages_qa_with_verification()`;
   - truyền `rule_verification = verification.narrative`, không truyền raw rule result.
3. Gọi LLM.
4. Ghi mọi lần gọi LLM answer vào `answer_with_verification_calls.json`:
   - accepted/rejected đều lưu;
   - lưu messages, raw_response, parsed_response, validation_errors.
5. Guard:
   - không rule ID;
   - không predicate name;
   - không “theo rule_verification”;
   - citation hợp lệ.
6. Ghi `answers.with_verification`.
6. Merge:
   - toàn bộ content rows;
   - toàn bộ scenario original rows.
   - **Không merge variants**; variants nằm riêng trong `variants.json`.
7. Ghi:
   - `all_rows.jsonl`.

**Output cuối:** `all_rows.jsonl` gồm toàn bộ row gốc của 2 loại QA (content + scenario), đầy đủ keys, có cả row có verification và row không có verification. Variants nằm riêng trong `variants.json`.

---

## 5. Các file thay đổi

### File mới

```text
backend/src/generation/fact_extraction/__init__.py
backend/src/generation/fact_extraction/models.py
backend/src/generation/fact_extraction/rule_collector.py
backend/src/generation/fact_extraction/prompt_builder.py
backend/src/generation/fact_extraction/llm_runner.py
backend/src/generation/fact_extraction/validators.py
backend/src/generation/fact_extraction/verification_runner.py
backend/src/generation/fact_extraction/answer_generator.py
backend/src/generation/fact_extraction/pipeline.py
backend/notebooks/12_fact_extraction_dataset_generation.ipynb
```

Output:

```text
backend/data/datasets/fact_extraction/variants.json
backend/data/datasets/fact_extraction/all_rows.jsonl
backend/data/datasets/fact_extraction/fact_extraction_calls.json
backend/data/datasets/fact_extraction/answer_with_verification_calls.json
backend/data/datasets/fact_extraction/step1_all_rows_base.jsonl
backend/data/datasets/fact_extraction/step3_verification.jsonl
backend/data/datasets/fact_extraction/reports/run_summary.json
```

### File tái sử dụng, không sửa

```text
backend/src/reasoning/fact_extractor.py
backend/src/reasoning/rule_service.py
backend/src/rag/task_registry.py
backend/src/generation/llm_client.py
backend/src/generation/seed_catalog.py
backend/src/common/setting_config.py
backend/src/utils/file_util.py
backend/src/utils/logger.py
```

### Không sửa

- `backend/src/generation/service.py`
- `backend/src/generation/prompt_builder.py`
- `backend/src/generation/validator.py`
- `backend/src/generation/models.py`
- `backend/src/retrieval/semantic.py`
- `backend/src/retrieval/hybrid.py`

---

## 6. Cách chạy

```powershell
cd backend
.\.venv\Scripts\activate
$env:PYTHONIOENCODING="utf-8"
jupyter notebook notebooks\12_fact_extraction_dataset_generation.ipynb
```

Cell cấu hình:

```python
INPUT_QA_PATH = "data/datasets/qa/synthetic_qa_v3_with_split.jsonl"
OUTPUT_DIR = "data/datasets/fact_extraction"
ARTICLE_IDS = []          # rỗng = tất cả scenario
N_VARIANTS = 10
MAX_SOURCE_ROWS = None
FORCE_RERUN = False
```

Chạy cell theo phase:

1. Phase 1 — collect rules
2. Phase 2 — extract facts + biến thể
3. Phase 3 — verify row gốc
4. Phase 4 — answer + merge dataset
5. Report

Mỗi phase đọc output phase trước; nếu đã có và `FORCE_RERUN = False` thì skip.

---

## 7. Tiến trình task và phase

| Phase | Task | Trạng thái |
|---|---|---|
| 0 | Tạo package `src/generation/fact_extraction/` | Hoàn thành code |
| 0 | Định nghĩa schema row thống nhất | Hoàn thành code |
| 0 | Tạo notebook `12_fact_extraction_dataset_generation.ipynb` | Hoàn thành code |
| 1.1 | Load QA, tách content/scenario | Hoàn thành code |
| 1.2 | Chuẩn hoá content rows đủ keys | Hoàn thành code |
| 1.3 | Map scenario → rules/predicates | Hoàn thành code |
| 1.4 | Ghi `step1_all_rows_base.jsonl` | Hoàn thành code |
| 2.1 | Build prompt facts + biến thể | Hoàn thành code |
| 2.2 | Gọi LLM cho scenario | Hoàn thành code |
| 2.3 | Validate facts/evidence bằng FactExtractor | Hoàn thành code |
| 2.4 | Validate biến thể khác gốc/không trùng | Hoàn thành code |
| 2.5 | Ghi mọi call fact vào `fact_extraction_calls.json` | Hoàn thành code |
| 2.6 | Ghi `variants.json` (1 file list) | Hoàn thành code |
| 3.1 | Verify row gốc bằng RuleService | Hoàn thành code |
| 3.2 | Tạo verification narrative | Hoàn thành code |
| 3.3 | Ghi `step3_verification.jsonl` | Hoàn thành code |
| 4.1 | Lọc row đủ điều kiện answer | Hoàn thành code |
| 4.2 | Build prompt QA-with-verification | Hoàn thành code |
| 4.3 | Gọi LLM sinh answer | Hoàn thành code |
| 4.4 | Ghi mọi call answer vào `answer_with_verification_calls.json` | Hoàn thành code |
| 4.5 | Guard rule ID/predicate/citation | Hoàn thành code |
| 4.6 | Merge content + scenario originals | Hoàn thành code |
| 4.7 | Ghi `all_rows.jsonl` | Hoàn thành code |
| 5 | Report thống kê/lỗi | Hoàn thành code; chưa chạy live |

---

## 8. Note

- `variants.json` là file JSON duy nhất chứa list row gốc + `variants[]`; không tách file theo source/article.
- `all_rows.jsonl` gồm toàn bộ row gốc của content + scenario, đủ keys, có verification và không verification.
- Variants không nằm trong `all_rows.jsonl`; variants nằm riêng trong `variants.json`.
- `fact_extraction_calls.json` lưu mọi call trích facts, gồm accepted và rejected.
- `answer_with_verification_calls.json` lưu mọi call sinh answer, gồm accepted và rejected.
- Biến thể không sinh answer để tiết kiệm cost.
- Chỉ row gốc có facts + rules + verification mới sinh `answers.with_verification`.
- Dùng đúng prompt Qwen đã fine-tune:
  - Fact extraction: `FactExtractor.build_prompt_for_rules()`.
  - Answer: `TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION` + `MessageBuilder.create_messages_qa_with_verification()`.
- `verification.narrative` là phần gửi LLM; raw verification chỉ lưu để debug/đối chiếu.
- Không sửa code cũ; mọi logic generation mới nằm trong `src/generation/fact_extraction/`.
- Không commit/push nếu chưa được yêu cầu.
