# CONTRACT_MULTITASK — Dataset 3 task cho Legal AI

| Thuộc tính | Giá trị |
|---|---|
| Project | `legalai` |
| Phạm vi | Tổng hợp dataset 3 task từ dữ liệu đã sinh |
| Schema version | `1.0` |
| Ngôn ngữ | `vi` |
| Đường dẫn contract | `docs/contracts/CONTRACT_MULTITASK.md` |
| Dataset output | `backend/data/datasets/multitask/v2/` |
| HF repo | `tmtdev/ViLegal-Multitask-Dataset-V3` |

## 1. Mục tiêu và phạm vi

Contract quy định cách tổng hợp dataset 3 task từ các nguồn đã sinh sẵn:

| Task | Nguồn | Số row dự kiến |
|---|---|---:|
| `LEGAL_QUESTION_ANSWERING` | `data/datasets/fact_extraction/geminiflash-v1/step1_all_rows_base.jsonl` | 677 |
| `LEGAL_FACT_EXTRACTION` | `data/datasets/fact_extraction/geminiflash-v1/variants.json` (original + 4 variant/item) | 323 + 1289 = 1612 |
| `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION` | `data/datasets/qa/verification/geminiflash-v2/answers_with_verification.jsonl` (chỉ row có `answers.with_verification` non-null) | 316 |
| **Tổng archive** | | **2605** |

- **Không sinh lại** question/facts/variants/answer gốc.
- **Không sửa** các file nguồn.
- Không dùng `variants[]` để sinh QA with verification; chỉ dùng cho task fact extraction.
- 7 row skipped trong `geminiflash-v2/skipped.jsonl` (rule `HNGD_D74_01` PENDING_REVIEW) không đưa vào task `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`.
- Dataset phục vụ train 3 task và push Hugging Face; contract không bao gồm việc train model hay gọi LLM.

## 2. Định nghĩa 3 task

### 2.1. `LEGAL_QUESTION_ANSWERING`

- **Mục đích**: trả lời câu hỏi pháp lý dựa trên `question` + `legal_context`.
- **Nguồn**: 677 row từ `step1_all_rows_base.jsonl` (gồm `qa_type = content` và `scenario`).
- **Prompt**: dùng code production hiện tại:
  ```python
  task_cfg = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING]
  messages = MessageBuilder.create_messages_qa(
      task_config=task_cfg,
      input=question,
      legal_context=format_legal_context(relevant_laws),
  )
  ```
- **Output vàng**: `answers.original` (string).
- **`output_format`**: `"text"`.

### 2.2. `LEGAL_FACT_EXTRACTION`

- **Mục đích**: trích xuất dữ kiện theo predicate của rule từ câu hỏi/tình huống.
- **Nguồn**: 323 item scenario gốc trong `variants.json`:
  - 323 row `original` (`row_type = "original"`, `variant_index = 0`);
  - mỗi item chọn **4 biến thể** (`row_type = "variant"`).
- **Chọn biến thể đa dạng (deterministic)**:
  - Phân nhóm biến thể:
    - `missing`: `facts.missing_facts` khác rỗng;
    - `complete`: `facts.missing_facts` rỗng;
    - `enum_string`: giá trị `mutation.after` có kiểu `str`;
    - `number`: giá trị `after` là `int`/`float` (không phải `bool`);
    - `boolean`: giá trị `after` là `bool`;
    - `other`: còn lại.
  - Round-robin lần lượt lấy 1 biến thể từ mỗi nhóm còn hàng theo thứ tự nhóm cố định `missing → complete → enum_string → number → boolean → other`; nếu chưa đủ 4 thì fill theo `variant_index` tăng dần; dedupe theo `variant_index`; nếu item có ít hơn 4 biến thể thì lấy hết.
- **Prompt**:
  ```python
  task_cfg = TASK_REGISTRY[TaskId.LEGAL_FACT_EXTRACTION]
  blocks = rule_service.render_extraction_schema(rules=rule_bundle)
  messages = MessageBuilder.create_messages_fact_extraction(
      task_config=task_cfg,
      input=question,
      predicates=blocks["predicates"],
      schema=blocks["schema"],
  )
  ```
- **Output vàng**: chuỗi JSON của `facts` dạng array đã chuẩn hoá (giá trị giữ kiểu JSON native theo predicate catalog):
  ```json
  {
    "facts": [
      {
        "predicate": "person.male_age",
        "value": 28,
        "evidence": "Anh A 28 tuổi"
      }
    ]
  }
  ```
  Không trả `missing_facts` trong output; code tự tính sau validate.
- **`output_format`**: `"json"`.

### 2.3. `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`

- **Mục đích**: trả lời câu hỏi scenario có kèm dữ kiện đã kiểm chứng và kết quả kiểm chứng.
- **Nguồn**: 316 row từ `geminiflash-v2/answers_with_verification.jsonl` có `answers.with_verification` non-null.
- **Prompt**:
  ```python
  task_cfg = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION]
  messages = MessageBuilder.create_messages_qa_with_verification(
      task_config=task_cfg,
      input=question,
      legal_context=format_legal_context(relevant_laws),
      verified_facts=row["verification"]["rendered"]["verified_facts"],
      rule_verification=row["verification"]["rendered"]["rule_verification"],
  )
  ```
- **Không kèm few-shot** khi build prompt dataset/train. Few-shot 2 ví dụ chỉ dùng trong `src/generation/verification/prompt_builder.py` khi gọi LLM sinh dữ liệu, không đưa vào prompt runtime/training.
- **Output vàng**: `answers.with_verification` (string).
- **`output_format`**: `"text"`.

## 3. Luồng tổng hợp dataset

```text
step1_all_rows_base.jsonl (677 QA)
        │
variants.json (323 scenario gốc × 10 biến thể)
        │  chọn N=4 biến thể đa dạng / item
        ▼
  fact originals (323) + fact variants (1289) = 1612
        │
answers_with_verification.jsonl (323 row)
        │  lọc answers.with_verification non-null → 316 row
        ▼
  QA with verification (316)
        │
        ├─► Chuẩn hoá về 23 key thống nhất
        ├─► Build legal_context + messages bằng code src hiện tại
        ├─► Validate schema / row_id / split / output
        │
        ├─► all_rows.jsonl (2605 row, 23 key, lưu trữ đầy đủ)
        ├─► legal_qa.jsonl (677 row, 20 key train)
        ├─► fact_extraction.jsonl (1612 row, 20 key train)
        ├─► legal_qa_with_verification.jsonl (316 row, 20 key train)
        ├─► schema.json, eda_report.json, token_report.json
        └─► (tuỳ chọn) push DatasetDict lên HF
```

Quy tắc:
- Một `article_id` chỉ thuộc một `split` (`train`/`val`/`test`); split kế thừa từ nguồn.
- `row_id` duy nhất toàn dataset:
  - QA thường: giữ `row_id` nguồn (`source_id`);
  - Fact original: `{source_id}:fact_extraction`;
  - Fact variant: `{source_id}:fact_extraction:variant:{variant_index}`;
  - QA with verification: `{source_id}:qa_with_verification`.
- Không tạo thêm bản ghi trùng `row_id` hoặc trùng `(task_id, variant_index, source_id)`.

## 4. Schema lưu trữ đầy đủ — 23 key (`all_rows.jsonl`)

Mỗi dòng là một JSON object có **đúng 23 key**; key không có giá trị → `null`.

| # | Key | Kiểu | Ghi chú |
|---:|---|---|---|
| 1 | `task_id` | string | 1 trong 3 task id |
| 2 | `row_id` | string | duy nhất toàn dataset |
| 3 | `source_id` | string | id row nguồn |
| 4 | `variant_index` | int \| null | 0 cho QA/fact original; 1..N cho variant; 0 cho QA verification |
| 5 | `row_type` | string \| null | `original` / `variant` / null cho QA thường |
| 6 | `article_id` | string | Article node id |
| 7 | `split` | string | `train` / `val` / `test` |
| 8 | `qa_type` | string | `content` / `scenario` |
| 9 | `category` | string | ví dụ `Dân sự`, `Hôn nhân - Gia đình` |
| 10 | `source` | string | `synthetic` |
| 11 | `question` | string | câu hỏi/tình huống |
| 12 | `answers` | object | xem §4.1 |
| 13 | `relevant_documents` | list \| null | metadata documents |
| 14 | `relevant_laws` | list \| null | metadata provisions (citation_id, document_id, document_name, node_id, citation, hierarchy, content) |
| 15 | `rules` | object \| null | xem §4.2 |
| 16 | `facts` | object \| null | xem §4.3 |
| 17 | `verification` | object \| null | xem §4.4 |
| 18 | `generation_meta` | object \| null | metadata sinh dữ liệu gốc |
| 19 | `input` | string | cột phái sinh = `question` |
| 20 | `legal_context` | string | `format_legal_context(relevant_laws)` |
| 21 | `output` | string | gold answer theo task (xem §2) |
| 22 | `output_format` | string | `text` / `json` |
| 23 | `messages` | list | `[system, user, assistant]` |

### 4.1. `answers`

```json
{"original": "<string|null>", "with_verification": "<string|null>"}
```

- QA thường: `original` = answer gốc, `with_verification = null`.
- Fact original/variant: `original` giữ từ row nguồn (nếu có), `with_verification = null`.
- QA with verification: `original` = answer QA gốc, `with_verification` = answer mới sinh.

### 4.2. `rules`

```json
{
  "rule_ids": ["..."],
  "rule_bundle": [],
  "predicate_specs": {}
}
```

Nếu một phần không có → field tương ứng `null` (hoặc `[]`/`{}` nếu là row có rules; row không có rules thì `rules = null`).

### 4.3. `facts`

```json
{"facts": {}, "missing_facts": [], "evidence": {}}
```

Chuẩn hoá từ nguồn:

- `facts.values` → `facts.facts`
- `facts.missing` → `facts.missing_facts`
- `facts.evidence` → `facts.evidence`

### 4.4. `verification`

Dạng thống nhất cho archive:

```json
{
  "results": [],
  "working_facts": {},
  "rendered": {"verified_facts": "", "rule_verification": ""},
  "narrative": []
}
```

- Row QA thường/fact: `results = []`, `narrative = []`, `working_facts = null`, `rendered = null` (hoặc object rỗng theo quy tắc thống nhất — ghi rõ trong `schema.json`).
- Row QA with verification: `results`, `working_facts`, `rendered` lấy từ `geminiflash-v2`; `narrative = []`.

### 4.5. `messages`

```json
[
  {"role": "system", "content": "..."},
  {"role": "user", "content": "..."},
  {"role": "assistant", "content": "<output>"}
]
```

- System/user lấy từ `MessageBuilder` hiện tại của task tương ứng.
- Assistant = `output`.
- Không thêm message thứ 4; không thêm few-shot vào prompt QA with verification.
- Prompt QA/fact/QA verification dùng `format_legal_context` và schema đúng như `src/rag/rag_service.py`.

## 5. Schema dataset train / push Hugging Face — 20 key

Bỏ `rules`, `facts`, `verification`; giữ 15 key chung + 5 key phái sinh:

```text
task_id, row_id, source_id, variant_index, row_type, article_id, split,
qa_type, category, source, question, answers, relevant_documents,
relevant_laws, generation_meta, input, legal_context, output,
output_format, messages
```

Quy tắc:

- Mọi row có đủ 20 key; key nào không có giá trị → `null`.
- `answers` vẫn giữ `{original, with_verification}`.
- `output` = gold answer theo task.
- Các file train:
  - `legal_qa.jsonl`: 677 row.
  - `fact_extraction.jsonl`: 1612 row.
  - `legal_qa_with_verification.jsonl`: 316 row.
  - `all_rows.jsonl`: 2605 row, 23 key (không dùng trực tiếp để train nếu chưa bỏ 3 key metadata).
- `schema.json` ghi rõ danh sách 23 key archive, 20 key train, inner keys từng object, task ids, row counts.

## 6. EDA và thống kê

`eda_report.json` gồm:

- Số row theo `task_id`, `qa_type`, `split`, `row_type`.
- Phân bố số `relevant_laws`, `relevant_documents`, số facts/missing facts.
- Phân bố độ dài answer (`answers.original`, `answers.with_verification`, `output`) theo words/chars.
- Phân bố verification results (`applicability_status`, `compliance_status`, `rule_status`), số citation trong answer.
- Kiểm tra: row thiếu answer, trùng `row_id`, article nằm nhiều split, lỗi build messages.

`token_report.json` gồm thống kê theo `task_id`, `qa_type`, `split`:

- **Tokens** bằng tokenizer `Qwen/Qwen3-4B-Instruct-2507`:
  - `system_tokens`, `user_tokens`, `assistant_tokens`;
  - `prompt_tokens` = system + user (với generation prompt);
  - `total_tokens` = system + user + assistant;
  - `count/mean/std/min/25%/50%/75%/max`; số row vượt `max_seq_length` của task (`LEGAL_QUESTION_ANSWERING`: 8192, `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`: 8192, `LEGAL_FACT_EXTRACTION`: 4096 theo `TaskConfig`).
  - Dùng `tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=False/True, enable_thinking=False)`.
- **Words/chars** cho system/user/assistant/prompt/answer (`split()` và `len`), cùng thống kê phân vị.
- Nếu tải tokenizer lỗi → ghi `tokenizer_loaded: false`, vẫn ghi word/char stats và không làm fail build dataset.

## 7. Huỷ vai trò của notebook cũ

- `notebooks/11_MultiTask_SyntheticData_EDA.ipynb` được cập nhật trực tiếp:
  - import trực tiếp từ `src` (`src.rag.task_registry`, `src.rag.rag_service.format_legal_context`, `src.reasoning.rule_service`, `src.reasoning.fact_extractor`), không copy code prompt.
  - build 3 task, EDA, token/word report, save `multitask/v2/`, cell login + push HF có cờ `IS_PUSH_DATASET_TO_HF = False` mặc định.
  - `HF_DATASET_REPO = "tmtdev/ViLegal-Multitask-Dataset-V3"`.
- Không chạy model/train/HF trong bước code này; không tự push khi chưa được phép.

## 8. Khi train lấy dataset như thế nào

### 8.1. Sau khi push HF

Repo: `tmtdev/ViLegal-Multitask-Dataset-V3` (public/private theo lúc push), gồm `DatasetDict` 3 split `train`, `validation`, `test`; mỗi row có 20 cột và `messages` đã sẵn sàng cho SFT.

Training notebook tải:

```python
from datasets import load_dataset

dataset = load_dataset("tmtdev/ViLegal-Multitask-Dataset-V3", token=HF_TOKEN)
train_data = dataset["train"]
val_data = dataset["validation"]
test_data = dataset["test"]
```

### 8.2. Cách dùng từng task

- `messages` trong mỗi row đã là chat messages `system + user + assistant`; training dùng trực tiếp:
  ```python
  text = tokenizer.apply_chat_template(
      example["messages"],
      tokenize=False,
      add_generation_prompt=False,
      enable_thinking=task_config["thinking"],
  )
  ```
  Không build lại prompt QA/fact/QA-verification trong training notebook; không dùng `Prompt`/`FactUtil` cũ.
- Chọn task:
  - Train chung 3 task: dùng toàn bộ `train_data` (mỗi row có `task_id`).
  - Train đơn task: `train_data.filter(lambda x: x["task_id"] == TASK_ID)`.
- `assistant` content = `output`: QA thường dùng `answers.original`; fact extraction là JSON array `{"facts": [{"predicate", "value" (kiểu native), "evidence"}]}` (`output_format = "json"`, không có `missing_facts`); QA with verification dùng `answers.with_verification`.
- Train với `train_on_responses_only` (chỉ tính loss trên assistant) như notebook training hiện tại; `max_seq_length` lấy từ `TaskConfig` (`LEGAL_QUESTION_ANSWERING`: 8192, `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`: 8192, `LEGAL_FACT_EXTRACTION`: 4096) hoặc `MAX_LENGTH` khi train chung.
- Eval/dự đoán: lấy `messages[:-1]` (bỏ assistant) làm prompt; so sánh với `output` gold; `output_format` quyết định parse text hay JSON.
- Split: giữ nguyên theo cột `split`; không trộn article giữa các split.

### 8.3. Nếu train local không qua HF

Đọc `backend/data/datasets/multitask/v2/all_rows.jsonl` hoặc các file task (20-key) rồi tạo `Dataset.from_list` / lọc `split`, `task_id`; dùng cột `messages` như mục 8.2; archive 23-key chỉ dùng tham khảo/audit, không dùng trực tiếp cho train.
