# Đặc tả: Tổng hợp dữ liệu rải rác thành dataset Multi-task V5

- **Trạng thái:** Draft — chờ duyệt
- **Ngày tạo:** 2026-12-30
- **Người thực hiện:** Agent (Plan mode)
- **Phạm vi:** Mô tả cơ chế gom dữ liệu từ nhiều nguồn, chuẩn hoá key và ánh xạ giữa nhóm có kiểm chứng / không kiểm chứng để tạo `data/datasets/multitask/v5`.
- **Không thuộc phạm vi:** Đánh giá chất lượng ngữ nghĩa, huấn luyện model, sửa dữ liệu nguồn, thay đổi prompt/model sinh dữ liệu.

---

## 1. Mục tiêu

Chuẩn hoá các dataset được sinh ở nhiều thời điểm, nhiều schema khác nhau thành một dataset thống nhất cho 3 task:

| Task | `task_id` | Số row v5 |
| --- | --- | ---: |
| Hỏi đáp pháp luật | `LEGAL_QUESTION_ANSWERING` | 2.588 |
| Trích xuất fact | `LEGAL_FACT_EXTRACTION` | 3.535 |
| Hỏi đáp có kiểm chứng | `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION` | 316 |

Tổng archive: **6.439 row**.

### 1.1. Nguyên tắc

1. Mọi row sau khi gom phải có đủ **23 key archive** theo thứ tự cố định.
2. Row dùng để train chỉ giữ **20 key train**, bỏ `rules`, `facts`, `verification`.
3. Thông tin rule/fact/verification phải được render vào `messages` trước khi bỏ khỏi row train.
4. Không tự bịa/đổi nội dung câu hỏi, câu trả lời, citation hay fact; chỉ ánh xạ key, gán metadata và lọc row lỗi theo quy tắc.
5. `assistant.content` trong `messages` phải khớp `output`.

---

## 2. Nguồn đầu vào

Notebook thực thi: `backend/notebooks/11_MultiTask_SyntheticData_EDA.ipynb`.

| Nguồn | Đường dẫn (tính từ `backend/`) | Dữ liệu lấy vào |
| --- | --- | --- |
| QA v3 base | `data/datasets/fact_extraction/geminiflash-v1/step1_all_rows_base.jsonl` | Chỉ row `qa_type == "content"` |
| Fact variants | `data/datasets/fact_extraction/geminiflash-v1/variants.json` | 323 source; chọn tối đa 10 biến thể/source |
| QA verification | `data/datasets/qa/verification/geminiflash-v2/answers_with_verification.jsonl` | Chỉ row có `answers.with_verification` khác rỗng |
| Scenario regen | `data/datasets/qa/v2/generated_gemini_v1_regen/scenario_qa.jsonl` | Row `status != "failed"` |
| Scenario ref/exception | `data/datasets/qa/v2/generated_ref_exception_articles/scenario_qa.jsonl` | Row `status != "failed"` |

### 2.1. Số lượng theo nguồn

| Nguồn | Tổng nguồn | Bị loại | Vào v5 |
| --- | ---: | ---: | ---: |
| QA content v3 | 342 content (trong 677 row base) | 335 scenario cũ | 342 |
| Fact extraction | 323 original + 3.212 biến thể | 12 scenario không có trong variants | 3.535 |
| QA verification | 323 input | 7 skipped / không có answer | 316 |
| Scenario regen | 2.325 | 515 failed | 1.810 |
| Scenario ref_exc | 451 | 15 failed | 436 |

---

## 3. Schema chung

### 3.1. Archive keys (23 key)

Thứ tự cố định:

```text
task_id, row_id, source_id, variant_index, row_type, article_id, split,
qa_type, category, source, question, answers, relevant_documents,
relevant_laws, rules, facts, verification, generation_meta,
input, legal_context, output, output_format, messages
```

Mỗi row khi đưa vào archive phải đi qua `ensure_archive_row(row)`:

- Tạo đủ 23 key, key thiếu nhận `None`.
- Chuẩn hoá `answers`, `rules`, `facts`, `verification` về cấu trúc con cố định.

### 3.2. Train keys (20 key)

Bỏ 3 key khỏi archive:

```text
rules, facts, verification
```

Giữ lại:

```text
task_id, row_id, source_id, variant_index, row_type, article_id, split,
qa_type, category, source, question, answers, relevant_documents,
relevant_laws, generation_meta, input, legal_context, output,
output_format, messages
```

---

## 4. Chuẩn hoá cấu trúc con

### 4.1. `answers`

```json
{
  "original": "...",
  "with_verification": "... hoặc null"
}
```

Quy tắc `normalize_answers(raw)`:

- Nếu `raw` không phải dict: trả về `{"original": null, "with_verification": null}`.
- Ngược lại: giữ đúng 2 key `original`, `with_verification`; key thiếu thành `null`.

Ánh xạ nguồn mới:

```text
answer -> answers.original
answers.with_verification = null
```

### 4.2. `rules`

```json
{
  "rule_ids": null,
  "rule_bundle": null,
  "predicate_specs": null
}
```

Quy tắc `normalize_rules(raw)`:

- Không phải dict: `null`.
- Ngược lại: giữ đúng 3 key `rule_ids`, `rule_bundle`, `predicate_specs`.

### 4.3. `facts`

```json
{
  "facts": null,
  "missing_facts": null,
  "evidence": null
}
```

Quy tắc `normalize_facts(raw)`:

- Không phải dict: trả về 3 key với `null`.
- Nếu có `facts` hoặc `missing_facts`: giữ `facts`, `missing_facts`, `evidence`.
- Nếu không:
  - `values` -> `facts`
  - `missing` -> `missing_facts`
  - `evidence` -> `evidence`

### 4.4. `verification`

```json
{
  "results": null,
  "working_facts": null,
  "rendered": null,
  "narrative": null
}
```

Quy tắc `normalize_verification(raw)`:

- Không phải dict: trả về 4 key với `null`.
- Ngược lại: giữ đúng `results`, `working_facts`, `rendered`, `narrative`.
- Không ánh xạ qua lại giữa `rendered` và `narrative`; key không có nhận `null`.

---

## 5. Ánh xạ từng nguồn sang schema chung

### 5.1. Nhóm key giữ nguyên

Các key sau được giữ trực tiếp nếu có trong nguồn:

```text
article_id, split, qa_type, category, source,
question, relevant_documents, relevant_laws, generation_meta
```

### 5.2. QA content từ `step1_all_rows_base.jsonl`

- Lọc `qa_type == "content"`.
- `task_id = LEGAL_QUESTION_ANSWERING`.
- Giữ `row_id`, `source_id`, `variant_index`, `row_type`, `split`, `question`, `relevant_laws`, `relevant_documents`.
- `answers` chuẩn hoá từ nguồn (`original` giữ nguyên).
- `rules`, `facts`, `verification` chuẩn hoá theo mục 4.
- `output = answers.original`; `output_format = "text"`.

### 5.3. Fact extraction từ `variants.json`

`variants.json` gồm các item, mỗi item có `variants` là danh sách biến thể.

#### 5.3.1. Chọn biến thể

Hàm `select_diverse_variants(variants, n)`:

- `n = N_VARIANTS = 10`.
- Phân nhóm ưu tiên theo:

```text
missing, complete, enum_string, number, boolean, other
```

- Xoay vòng (round-robin) giữa các nhóm, không lấy trùng `variant_index`, sau đó fill từ danh sách còn lại nếu chưa đủ `n`.
- Kết quả thực tế: 3.212 biến thể từ 323 source, phân bố:
  - 316 source có 10 biến thể
  - 5 source có 9 biến thể
  - 1 source có 6 biến thể
  - 1 source có 1 biến thể

#### 5.3.2. Row original

```text
task_id   = LEGAL_FACT_EXTRACTION
row_id    = "{source_id}:fact_extraction"
row_type  = "original"
variant_index = 0
```

- `answers` chuẩn hoá từ item cha.
- `facts` chuẩn hoá từ item cha.
- `rules` chuẩn hoá từ item cha.
- Bỏ key `variants` khỏi row.

#### 5.3.3. Row variant

```text
task_id   = LEGAL_FACT_EXTRACTION
row_id    = "{source_id}:fact_extraction:variant:{variant_index}"
row_type  = "variant"
variant_index = variant_index của biến thể
question  = variant.question
facts     = normalize_facts(variant.facts)
answers   = {"original": null, "with_verification": null}
```

- `mutation` của biến thể bị bỏ khỏi row.
- Các metadata khác kế thừa từ item cha.

#### 5.3.4. Tổng số

- 323 original + 3.212 variant = **3.535 row**.
- Split kế thừa từ source cha (theo Article).

### 5.4. QA with verification từ `answers_with_verification.jsonl`

- Chỉ lấy row có `answers.with_verification` khác rỗng.
- Với mỗi row:

```text
task_id       = LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION
row_id        = "{source_id}:qa_with_verification"
row_type      = "original"
variant_index = 0
```

- `answers` chuẩn hoá từ nguồn; `answers.with_verification` là câu trả lời đích.
- `verification` chuẩn hoá theo mục 4.4.
- `facts`/`rules` chuẩn hoá theo mục 4.
- `output = answers.with_verification`; `output_format = "text"`.

Tổng: **316 row**.

### 5.5. Scenario regen / ref_exc từ `scenario_qa.jsonl`

- Bỏ row `status == "failed"`; giữ `ok` và `warning`.
- Prefix:
  - `regen` → `regen:`
  - `ref_exc` → `ref_exc:`
- Ánh xạ:

```text
id                  -> row_id = prefix + id
row_id              -> source_id
variant_type        -> row_type
qa_type             = "scenario"
task_id             = LEGAL_QUESTION_ANSWERING
category            = category
source              = "synthetic_v2"
question            = question
answer              -> answers.original
answers.with_verification = null
relevant_documents  = relevant_documents
relevant_laws       = relevant_laws (sort tăng theo citation_id)
rules               = null
facts               = null
verification        = null
```

- `variant_index`: đếm tăng dần theo khóa `(prefix, article_id, scenario_group_id)`.
- `generation_meta` gồm:

```text
variant_type, reasoning_type, scenario_group_id, status, attempt,
original_id, unresolved_facts, source_dataset
```

- `output = answers.original`; `output_format = "text"`.

Tổng: **1.810 regen + 436 ref_exc = 2.246 row**.

---

## 6. Chia split

### 6.1. Row kế thừa split

- QA content: theo split của `step1_all_rows_base`.
- Fact extraction: theo split của source trong `variants.json`.
- QA verification: theo split của row nguồn.
- Scenario mới không thuộc nhóm exception:
  1. Ưu tiên `article_split_map` lấy từ dữ liệu cũ (`step1`, `verification`, `variants`).
  2. Nếu Article chưa có: tính `md5(article_id)`, lấy 8 ký tự hex đầu `% 100`:
     - `< 80`: `train`
     - `< 90`: `val`
     - còn lại: `test`

### 6.2. Row exception mới

Với `row_type` thuộc:

```text
NGOAI_LE_TRONG_DIEU
NGOAI_LE_DIEU_KHAC
```

- Chia split ngẫu nhiên có seed `42`, tỷ lệ 80/10/10 theo từng row.
- Validator bỏ qua kiểm tra split theo Article cho nhóm `NGOAI_LE_*`.

---

## 7. Dựng `legal_context`, `output`, `messages`

### 7.1. `legal_context`

Mọi row có `relevant_laws` đều được format bằng:

```text
format_legal_context(relevant_laws)
```

### 7.2. `output` và `output_format`

| Task | `output` | `output_format` |
| --- | --- | --- |
| QA thường | `answers.original` | `"text"` |
| Fact extraction | JSON `{"facts": [...]}` | `"json"` |
| QA with verification | `answers.with_verification` | `"text"` |

Với fact extraction, JSON được dựng từ `facts.facts` và `facts.evidence`:

```json
{
  "facts": [
    {
      "predicate": "<predicate>",
      "value": "<giá trị>",
      "evidence": "<evidence tương ứng>"
    }
  ]
}
```

### 7.3. `messages`

Mỗi row có đúng 3 message:

```text
system -> user -> assistant
```

- `system`: lấy từ `TASK_REGISTRY[task_id]` qua `MessageBuilder`.
- `user`:
  - QA thường: `question` + `legal_context`.
  - Fact extraction: `question` + predicates/schema render từ `rules.rule_bundle` bằng `RuleService.render_extraction_schema`.
  - QA with verification: `question` + `legal_context` + `verification.rendered.verified_facts` + `verification.rendered.rule_verification`.
- `assistant`: nội dung bằng `output`.

`input` của row = `question`.

---

## 8. Quan hệ kiểm chứng / không kiểm chứng

### 8.1. Không kiểm chứng — QA thường

- QA content cũ: dùng `answers.original` → task `LEGAL_QUESTION_ANSWERING`.
- Scenario regen/ref_exc: `answer` map sang `answers.original`, `answers.with_verification = null` → task `LEGAL_QUESTION_ANSWERING`.
- Không lấy scenario cũ từ `variants.json` vào task QA thường.

### 8.2. Có kiểm chứng — QA verification

- Chỉ row `answers_with_verification.jsonl` có `answers.with_verification`.
- `output = answers.with_verification` → task `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`.
- Prompt chứa thêm `verification.rendered.verified_facts` và `verification.rendered.rule_verification`.

### 8.3. Fact extraction từ cùng nguồn scenario cũ

- `variants.json` tạo task `LEGAL_FACT_EXTRACTION` gồm original + biến thể.
- Cùng source scenario có thể xuất hiện ở 2 task khác nhau:
  - `row_id = "{source_id}:fact_extraction"` cho fact extraction.
  - `row_id = "{source_id}:qa_with_verification"` cho QA verification.
- Đây là chủ đích multi-task, không phải trùng `row_id`.

### 8.4. Bảng tổng hợp quan hệ nguồn → task

| Nguồn | `answers.original` | `answers.with_verification` | Task đầu ra |
| --- | --- | --- | --- |
| QA content (`step1_all_rows_base`) | Có | Không dùng | `LEGAL_QUESTION_ANSWERING` |
| Scenario regen/ref_exc | Có (`answer`) | `null` | `LEGAL_QUESTION_ANSWERING` |
| `variants.json` | Dùng metadata | Dùng metadata | `LEGAL_FACT_EXTRACTION` |
| `answers_with_verification.jsonl` | Có nhưng không dùng làm output | Có | `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION` |

---

## 9. Validation

Hàm `validate_dataset(rows)` kiểm tra:

1. Archive key thống nhất đúng 23 key.
2. `answers` đúng 2 key.
3. `rules`, `facts`, `verification` đúng key nếu khác `None`.
4. `messages` đúng 3 role `system`, `user`, `assistant`.
5. `assistant.content == output`.
6. `output` không rỗng; `output_format` thuộc `{"text", "json"}`.
7. QA with verification không chứa few-shot trong prompt.
8. `legal_context` không chứa few-shot.
9. QA thường có `legal_context` khác rỗng.
10. Fact extraction:
    - `output` parse JSON hợp lệ, chỉ có key `facts`.
    - Mỗi item đúng key `predicate`, `value`, `evidence`.
    - `predicate` thuộc rule bundle, không trùng.
    - Kiểu/enum của `value` khớp `predicate` catalog.
    - `evidence` là chuỗi con của `question`, không chứa dấu hỏi.
11. Article không nằm nhiều split (trừ row `NGOAI_LE_*`).
12. `row_id` không trùng.
13. Không có lỗi build prompt.

Kết quả hiện tại: **0 validation error**, **0 prompt error**.

---

## 10. Đầu ra

Thư mục: `backend/data/datasets/multitask/v5/`

| File | Nội dung | Số row |
| --- | --- | ---: |
| `all_rows.jsonl` | Archive đầy đủ 23 key | 6.439 |
| `legal_qa.jsonl` | Task QA thường, 20 key train | 2.588 |
| `fact_extraction.jsonl` | Task fact extraction, 20 key train | 3.535 |
| `legal_qa_with_verification.jsonl` | Task QA verification, 20 key train | 316 |
| `schema.json` | Mô tả key, task, row count | — |
| `eda_report.json` | Thống kê EDA | — |
| `token_report.json` | Thống kê token/word | — |

### 10.1. Phân bố split

| Split | QA | Fact | QA verification | Tổng |
| --- | ---: | ---: | ---: | ---: |
| `train` | 2.064 | 2.864 | 255 | 5.183 |
| `val` | 221 | 308 | 28 | 557 |
| `test` | 303 | 363 | 33 | 699 |

### 10.2. Sử dụng để train

- File train local: 3 file task trong `multitask/v5/`, lọc theo cột `split`.
- Notebook finetuning V5 load từ Hugging Face:

```text
tmtdev/ViLegal-Multitask-Dataset-V5
```

- `all_rows.jsonl` dùng cho lưu trữ/audit, không dùng trực tiếp để train.

---

## 11. Tiêu chí nghiệm thu

1. Đọc đủ 5 nguồn đầu vào, không đọc nhầm `multitask/v4` hay scenario cũ.
2. Row lỗi theo quy tắc bị loại đúng:
   - scenario mới `status == "failed"` bị bỏ;
   - verification không có `with_verification` bị bỏ;
   - scenario cũ trong `step1` bị bỏ khỏi QA thường.
3. Mọi row archive có đủ 23 key; mọi row train có đủ 20 key.
4. `output` và `assistant.content` khớp nhau 100%.
5. `row_id` duy nhất trong toàn bộ dataset.
6. Số row khớp:
   - QA: 2.588
   - Fact: 3.535
   - QA verification: 316
   - Tổng: 6.439
7. `validate_dataset` trả về 0 lỗi.
8. Có đủ 3 file task và các file báo cáo trong `multitask/v5/`.
