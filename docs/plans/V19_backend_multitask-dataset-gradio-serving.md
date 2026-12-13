# V19 — Multi-task dataset và Gradio Colab serving

## Trạng thái

- Task 1: hoàn thành.
- Task 2: **DEMO CHƯA HOÀN THIỆN**. `13_Gradio_Colab_Serving.ipynb` chỉ là bản pilot, chưa đủ điều kiện dùng chính thức.

## Người thực hiện & thời gian

- Người thực hiện: AI coding agent
- Thời gian tạo: 2026-12-13

## Phạm vi

- Task 1: chuẩn hoá dataset multi-task và notebook EDA.
- Task 2: phân tích serving linh hoạt và notebook pilot Gradio Colab.
- Không tạo file `.py`.
- Không sửa `src/`.
- Không commit/push.

## Task 1 — Dataset multi-task và notebook EDA

### Mục tiêu

- Gộp QA, fact extraction, variant thành một dataset multi-task.
- Mọi row cùng bộ key.
- Xuất các file task riêng và file tổng.
- EDA theo task, `qa_type`, `relevant_laws`, answer length.
- Build prompt bằng code copy từ repo, không import `src`.

### Nguồn dữ liệu

- `backend/data/datasets/fact_extraction/geminiflash-v1/step1_all_rows_base.jsonl`
- `backend/data/datasets/fact_extraction/geminiflash-v1/variants.json`

### Key cố định

```text
task_id
row_id
source_id
variant_index
row_type
article_id
split
qa_type
category
source
question
answers
relevant_documents
relevant_laws
rules
facts
verification
generation_meta
```

### Quy tắc dữ liệu

- Key không áp dụng thì `null`.
- `facts` giữ cấu trúc:

```json
{
  "facts": {},
  "missing_facts": [],
  "evidence": {}
}
```

- Không có `mutation`.
- Variant copy toàn bộ field row gốc.
- Variant chỉ khác:
  - `row_type = "variant"`
  - `variant_index = n`
  - `question`
  - `facts`
  - `answers = {"original": null, "with_verification": null}`
- Row gốc có `answers` thì giữ nguyên.
- QA dùng `answers.original`.
- QA kiểm chứng dùng `answers.with_verification`.
- Split theo `article_id`.
- Giữ `split` hiện có.

### Row theo task

- QA content: 1 row/task QA.
- QA scenario: 1 row/task QA.
- Fact extraction scenario gốc: 1 row/task fact extraction.
- Fact extraction variant: 1 row/variant.
- QA with verification: chỉ tạo khi có `answers.with_verification`.

### File xuất

```text
backend/data/datasets/multitask/
  legal_qa.jsonl
  fact_extraction.jsonl
  legal_qa_with_verification.jsonl
  all_rows.jsonl
  schema.json
  eda_report.json
```

### Notebook

File: `backend/notebooks/11_MultiTask_SyntheticData_EDA.ipynb`

Yêu cầu:

- Tự chứa, không import `src`.
- Chạy trên Colab sau khi upload dataset.
- Heading không đánh số.
- Nội dung:
  - load dữ liệu;
  - gộp row và key;
  - validate schema;
  - EDA theo task, `qa_type`, số `relevant_laws`;
  - số từ answer tách `original` và `with_verification`;
  - copy prompt code từ repo;
  - loop build prompt;
  - thống kê độ dài prompt;
  - export dataset và báo cáo.

### Prompt code copy

Copy từ:

- `backend/src/rag/task_registry.py`
- `backend/src/rag/rag_service.py`
- `backend/src/reasoning/fact_extractor.py`
- `backend/src/generation/fact_extraction/prompt_builder.py`

Bao gồm:

- `TaskId`
- `TaskConfig`
- `TASK_REGISTRY`
- `MessageBuilder`
- `format_legal_context`
- `normalize_text`
- `_FEW_SHOT_EXAMPLES`
- `collect_rule_predicates`
- `collect_rules_predicates`
- `_build_prompt`
- `build_prompt_for_rules`
- `build_answer_messages` nếu cần.

## Task 2 — Serving linh hoạt và notebook pilot Gradio

> **Trạng thái: DEMO CHƯA HOÀN THIỆN.**
>
> Notebook `13_Gradio_Colab_Serving.ipynb` chỉ là bản pilot để thử prompt/generation.
> Chưa dùng làm serving chính thức.

### Phần còn thiếu của Task 2

- Chưa parse output JSON cho task fact extraction.
- Chưa validate kiểu dữ liệu `boolean`, `integer`, `number`, `string`, `enum`.
- Chưa validate `missing_facts` và `evidence`.
- Chưa dispatch output theo task (text vs structured JSON).
- Chưa có envelope response thống nhất trong notebook pilot.
- Chưa chạy thử trên Colab.
- Chưa triển khai serving OpenAI/Ollama thật.
- UI còn hiển thị tất cả field cho mọi task; chưa tối ưu theo task.

### Mục tiêu

- Phân tích 3 cách serving:
  - OpenAI.
  - Ollama.
  - Gradio Colab.
- Xác định input, output, format schema cho nhiều task.
- Viết notebook pilot Gradio Colab với model `Qwen/Qwen3.5-8B-Instruct`.

### Vấn đề

Có 3 serving và nhiều task. Nếu mỗi cặp serving × task có schema riêng thì code phân nhánh mạnh.

### Cách tổ chức

```text
Envelope chung
  -> Input/output theo task
  -> Backend serving
```

- Envelope giữ ổn định.
- Input/output thay đổi theo task.
- Backend chỉ nhận messages và trả text/stream.
- Backend không biết schema task.

### Envelope chung

Request:

```json
{
  "request_id": "...",
  "task_id": "...",
  "serving": {"type": "openai", "model": "..."},
  "input": {},
  "options": {}
}
```

Response:

```json
{
  "request_id": "...",
  "task_id": "...",
  "status": "ok",
  "output": {},
  "error": null
}
```

Stream:

```json
{"type": "start", "request_id": "...", "task_id": "..."}
{"type": "delta", "request_id": "...", "text": "..."}
{"type": "end", "request_id": "...", "output": {}}
{"type": "error", "request_id": "...", "error": {}}
```

### Input/output theo task

| Task | Input | Output |
|---|---|---|
| QA | `question`, `legal_context` hoặc `relevant_laws` | `answer` |
| QA with verification | `question`, `legal_context`, `verified_facts`, `rule_verification` | `answer`, `verification` |
| Fact extraction | `question`, `rules` hoặc `predicates` | `facts`, `missing_facts`, `evidence` |

### Ba cách serving

#### OpenAI

- Model chạy qua API.
- Input/output theo envelope chung.
- Backend chỉ gọi API và trả text/stream.

#### Ollama

- Model chạy local/server.
- Dùng OpenAI-compatible endpoint.
- Cùng envelope, cùng input/output.

#### Gradio Colab

- Model load trong Colab.
- Gradio làm UI/API.
- Cùng envelope, cùng input/output.
- Pilot đơn giản, không cần Ollama.

### Notebook pilot

File: `backend/notebooks/13_Gradio_Colab_Serving.ipynb`

Yêu cầu:

- Cài `transformers`, `accelerate`, `bitsandbytes`, `gradio`.
- Load `Qwen/Qwen3.5-8B-Instruct`.
- Dùng 4-bit nếu có GPU.
- Copy prompt registry và `MessageBuilder` cần thiết.
- UI gồm:
  - chọn task;
  - question;
  - legal context;
  - rules JSON;
  - verified facts JSON;
  - rule verification JSON;
  - output.
- Build prompt theo `task_id`.
- Generate bằng model local.
- Không hard-code API key.
- Không cần streaming ở bản pilot.

### Ghi chú serving

- Notebook pilot chỉ để thử nghiệm.
- Không thay thế code serving chính thức.
- Không tạo file `.py`.
- Không sửa `src/`.

## Các phase

### Phase 1 — Dataset và EDA

- [x] Chốt schema dataset.
- [x] Chốt quy tắc variant.
- [x] Chốt split theo article.
- [x] Viết notebook `11_MultiTask_SyntheticData_EDA.ipynb`.
- [x] Chạy notebook và kiểm tra output.
- [x] Xuất `legal_qa.jsonl`, `fact_extraction.jsonl`, `all_rows.jsonl`, `schema.json`, `eda_report.json`.

### Phase 2 — Serving analysis và pilot

- [x] Chốt envelope chung.
- [x] Chốt input/output theo task.
- [x] Chốt 3 cách serving.
- [x] Viết notebook `13_Gradio_Colab_Serving.ipynb` (bản demo).
- [ ] Parse/validate output theo task.
- [ ] Dispatch output text vs structured JSON.
- [ ] Chạy thử pilot trên Colab.
- [ ] Triển khai serving OpenAI/Ollama thật.

## Tiêu chí nghiệm thu

- Mọi row cùng key.
- Không có `mutation`.
- `facts` đúng cấu trúc.
- Variant có đủ field row gốc, chỉ null `answers`.
- Split không lẫn article.
- Notebook 11 tự chứa, không import `src`.
- Notebook 11 heading không đánh số.
- Notebook 11 có EDA và prompt length.
- Notebook 13 load được model Qwen3.5-8B Instruct.
- Notebook 13 build prompt theo task.
- Notebook 13 parse/validate output theo task: **chưa đạt**.
- Notebook 13 dispatch output text vs structured JSON: **chưa đạt**.
- Notebook 13 chạy thử trên Colab: **chưa đạt**.
- Không tạo file `.py`.
- Không sửa `src/`.

## File liên quan

- `docs/plans/V19_backend_multitask-dataset-gradio-serving.md`
- `docs/plans/PLAN_INDEX.md`
- `backend/notebooks/11_MultiTask_SyntheticData_EDA.ipynb`
- `backend/notebooks/13_Gradio_Colab_Serving.ipynb`
- `backend/data/datasets/fact_extraction/geminiflash-v1/step1_all_rows_base.jsonl`
- `backend/data/datasets/fact_extraction/geminiflash-v1/variants.json`
