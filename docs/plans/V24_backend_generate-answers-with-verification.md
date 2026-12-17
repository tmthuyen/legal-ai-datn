# V24 — Sinh answer có kiểm chứng (QA with verification)

> Trạng thái: **Đang triển khai** — đã code xong package + scripts, smoke 1 row + validate pass; chờ chạy full
> Người thực hiện: agent
> Cập nhật: 2026-12-17
> Module liên quan: `backend/src/generation/verification/*` (mới), `backend/scripts/generate_answers_with_verification.py` (mới), `backend/scripts/validate_answers_with_verification.py` (mới); sử dụng `backend/src/reasoning/rule_service.py`, `backend/src/rag/task_registry.py`, `backend/src/generation/fact_extraction/llm_runner.py`, `backend/src/generation/citation_utils.py`, `backend/src/generation/llm_client.py`, `backend/src/common/setting_config.py`, `backend/src/utils/file_util.py`, `backend/src/utils/logger.py`
> Phạm vi: Sinh cột `answers.with_verification` cho các row scenario gốc trong `variants.json`, tạo script sinh + script validate.
> Không làm: không sửa contract, không sửa `backend/src/generation/fact_extraction/*`, không làm notebook 14 / dataset 3 task, không push HF, không tạo/sửa file test.

---

## 1. Yêu cầu

### 1.1. Nguồn và phạm vi dữ liệu

- Input mặc định: `backend/data/datasets/fact_extraction/geminiflash-v1/variants.json` (323 item scenario gốc).
- Mỗi item đã có sẵn: `question`, `relevant_documents`, `relevant_laws`, `rules.{rule_ids, rule_bundle, predicate_specs}`, `facts.{values, missing, evidence}`, `answers.{original, with_verification}`, `variants[]`.
- **Không sinh lại** facts/variants/QA gốc; **không sửa** `answers.original`; **không ghi đè** file input.
- Chỉ dùng row scenario gốc (không dùng `variants[]` để sinh answer).
- Kết quả thực tế trên dữ liệu hiện tại: 493 rule result `VERIFIED`, 7 rule result `PENDING_REVIEW` (đều là `HNGD_D74_01`); **316/323 row** có ít nhất 1 result VERIFIED, **7 row** không có (chỉ `PENDING_REVIEW`).

### 1.2. Kiểm chứng deterministic (không gọi LLM)

Với từng row:
1. `state = rule_service.verify_rules_with_state(rules=rule_bundle, facts=facts["values"])` → `{"results": [...], "working_facts": {...}}`.
2. `selected = rule_service.select_answerable_results(results=state["results"])` — hàm đã sửa theo policy mới: chỉ loại rule `rule_status != "VERIFIED"`, giữ toàn bộ trạng thái applicability/compliance còn lại (`APPLICABLE` gồm cả `INDETERMINATE`, `NOT_APPLICABLE`, `INDETERMINATE`, `EXCEPTED`, `EXCEPTION_INDETERMINATE`).
3. `selected` rỗng → row bị skip: không gọi LLM, `answers.with_verification = null`, ghi `skipped.jsonl`.
4. Normalize payload facts:
   ```python
   payload = {
       "facts": facts["values"],
       "missing_facts": facts["missing"],
       "evidence": facts["evidence"],
   }
   ```
5. `verified_facts_text = rule_service.render_verified_facts(facts=payload)`.
6. `rule_verification_text = rule_service.render_verification(results=selected, rules=rule_bundle, facts=payload, working_facts=state["working_facts"])`.
7. `legal_context_text`: ghép từ `relevant_laws`, mỗi law một block `[{citation_id}] {citation}\n{content}`, fallback citation_id theo thứ tự 1..n; các block cách `\n\n`.

### 1.3. Message gửi LLM

Chỉ tạo bằng production `MessageBuilder`:
```python
task_config = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION]
messages = MessageBuilder.create_messages_qa_with_verification(
    task_config=task_config,
    input=row["question"],
    legal_context=legal_context_text,
    verified_facts=verified_facts_text,
    rule_verification=rule_verification_text,
)
```
- Kết quả đúng **2 message**: `system` (`_QA_SYSTEM_PROMPT` nguyên văn, không append) + `user` (`_QA_WITH_VERIFICATION_USER_PROMPT` đã fill 4 placeholder `input`, `legal_context`, `verified_facts`, `rule_verification`).
- Không thêm message thứ 3; không append "QUY TẮC BẮT BUỘC"; không gửi `_human_facts` dict; không gửi `verification.narrative` JSON; không `json.dumps` facts/verification.
- Nội dung 4 khối cuối của user prompt:
  - `QUESTION:` → `row["question"]`
  - `LEGAL_CONTEXT:` → các block `[n] citation\ncontent`
  - `DỮ KIỆN ĐÃ KIỂM CHỨNG:` → output `render_verified_facts` (dữ kiện, dữ kiện còn thiếu, bằng chứng)
  - `KẾT QUẢ KIỂM CHỨNG:` → output `render_verification` (mỗi rule block: căn cứ pháp lý, loại quy tắc, trạng thái áp dụng, mức độ tuân thủ, kết luận, điều kiện kích hoạt, ngoại lệ, điều kiện bắt buộc, hệ quả suy diễn, liên kết suy diễn nếu có, dữ kiện còn thiếu; các block cách `\n\n---\n\n`).

### 1.4. Gọi LLM

- LLM provider/model lấy từ `get_settings()` (`LLM_PROVIDER`, `LLM_MODEL`, API key trong `backend/.env`), không hardcode.
- Dùng `LLMRunner.run_json` có sẵn (`backend/src/generation/fact_extraction/llm_runner.py`) để retry, validate JSON, ghi call log và xử lý lỗi quota/fatal:
  - `call_type = "answer_with_verification"`
  - `messages`, `validator`, `max_attempts` (mặc định 3), `response_schema = {"type":"object","properties":{"answer":{"type":"string"}},"required":["answer"],"additionalProperties":false}`, `prompt_version = "answer_with_verification_v2"`.
- JSON output mong đợi: `{"answer": "<string>"}`.

### 1.5. Validator basic

Chỉ kiểm tra:
- `answer` là string, không rỗng.
- `validate_citation_syntax`: chỉ chấp nhận `[n]`, `[1][2]`; cấm `[1, 2]`, `[1-3]`, footnote/URL.
- Có ít nhất 1 citation.
- Mọi `citation_id` xuất hiện thuộc tập `citation_id` trong `row["relevant_laws"]`.
- Không kiểm tra rule_id/predicate name/nhãn khác.

### 1.6. Judge tuỳ chọn (`--judge`)

- Mặc định tắt.
- Dùng `create_llm_client(settings)` với cấu hình hiện tại; prompt judge gồm question, legal_context, verified_facts, rule_verification, answer; rubric: answer đúng/đủ, nhất quán kết quả kiểm chứng, citation hỗ trợ nhận định.
- Verdict `PASS`/`FAIL`; FAIL chuyển row sang `rejected.jsonl` (`reason = "judge_fail"`) và đặt `answers.with_verification = null`; kết quả chi tiết ghi `judge_results.jsonl`; không thêm field judge vào row output.
- Script validate có `--judge` riêng để chạy lại judge và ghi vào report, không sửa file answers.

### 1.7. Output

Thư mục mặc định: `backend/data/datasets/qa/verification/`

| File | Nội dung |
|---|---|
| `answers_with_verification.jsonl` | Mỗi dòng là row gốc **đã bỏ `variants`** + `verification` mới + `answers.with_verification` (answer hoặc `null`) |
| `answers_with_verification_calls.json` | Call log mọi attempt LLM (qua `CallLogStore` của `LLMRunner`) |
| `answers_with_verification_report.json` | Config (provider/model/prompt_version/input path), counts (total/skipped/processed/generated/rejected/failed/judge), thời điểm chạy |
| `rejected.jsonl` | Row bị loại sau validator hết attempt hoặc judge FAIL |
| `skipped.jsonl` | Row không có result VERIFIED |
| `judge_results.jsonl` | Chỉ có khi bật judge (verdict + issues theo row) |

Row output:
- Giữ nguyên toàn bộ field gốc trừ `variants` (không sửa field nào khác).
- `verification = {results, working_facts, rendered: {verified_facts, rule_verification}}` — `results` chỉ gồm results đã lọc verified; `working_facts` từ `verify_rules_with_state`.
- `answers = {original: <giữ nguyên>, with_verification: <answer mới hoặc null>}`.

Resume/rerun:
- Không `--force`: giữ row đã có `answers.with_verification` non-null, không gọi lại LLM.
- `--force`: chạy lại phạm vi đã chọn.
- `--limit N`: chỉ chạy N row đầu theo thứ tự input.
- `--row-id ID`: chỉ chạy row có `row_id` khớp (truyền lặp được nhiều lần).

### 1.8. Ràng buộc kỹ thuật

- Logic nghiệp vụ nằm trong `backend/src/generation/verification/`; scripts chỉ parse args và gọi service.
- Dùng `FileUtil` cho thao tác file; dùng `setup_logger` cho logging; không `os.getenv` (dùng `get_settings()`).
- Mọi hàm/method có docstring, có type hints; format `black` (line-length 88), `isort --profile black`; comment/định danh tiếng Việt theo style repo.
- Không sửa `backend/src/generation/fact_extraction/*`, không sửa `variants.json`, không tạo/sửa file test, không làm dataset 3 task.

---

## 2. Cách thực hiện

### 2.1. File mới

```
backend/src/generation/verification/
├── __init__.py
├── prompt_builder.py   # format legal context, normalize facts, gọi renderer + MessageBuilder
├── validators.py       # validate_answer_output + validate row/file cho script validate
├── judge.py            # AnswerWithVerificationJudge (create_llm_client + JSON schema)
└── service.py          # AnswerWithVerificationService + validate_answers_file

backend/scripts/
├── generate_answers_with_verification.py
└── validate_answers_with_verification.py
```

### 2.2. Nhiệm vụ từng module

- `prompt_builder.py`:
  - `normalize_facts_payload(facts)` → `{facts, missing_facts, evidence}` (nhận cả dạng `values/missing` của variants lẫn `facts/missing_facts`).
  - `format_legal_context(relevant_laws)` → text các block `[citation_id] citation\ncontent`.
  - `build_answer_messages(row, rule_service)` → chọn `selected = select_answerable_results(verification.results)`; nếu rỗng trả `[]`; render text; gọi `MessageBuilder.create_messages_qa_with_verification`.
- `validators.py`:
  - `validate_answer_output(parsed, row)`: basic + citation như mục 1.5.
  - `validate_answer_row(row)` cho script validate: kiểm tra có answer, citation, `answers.original` không đổi so với source (nếu đối chiếu được), `verification.results` toàn `rule_status == "VERIFIED"`.
- `judge.py`:
  - `AnswerWithVerificationJudge(settings=None, llm_client=None)`; `judge(row)` trả verdict/issues; schema JSON định nghĩa trong module.
- `service.py`:
  - `AnswerWithVerificationService(input_path, output_dir, settings=None, runner=None, max_attempts=3)`.
  - `run(limit=None, row_ids=None, force=False, enable_judge=False) -> dict`:
    load input → filter `row_ids`/`limit` → resume output cũ nếu không `force` → với mỗi row: verify deterministic, select verified results, render, skip nếu rỗng, build messages, gọi `LLMRunner.run_json`, cập nhật row, ghi `rejected.jsonl` khi lỗi; nếu `enable_judge` chạy judge sau khi sinh; ghi output bằng `FileUtil`; trả summary.
  - `validate_answers_file(input_dir_or_file, report_path=None, enable_judge=False, settings=None) -> dict`: đọc `answers_with_verification.jsonl`, chạy validator, tổng hợp report, optional judge, ghi report.
- `generate_answers_with_verification.py`:
  - Args: `--input` (default `data/datasets/fact_extraction/geminiflash-v1/variants.json`), `--output-dir` (default `data/datasets/qa/verification`), `--limit`, `--row-id` (append), `--force`, `--judge`, `--max-attempts` (default 3).
  - `sys.stdout.reconfigure(encoding="utf-8")`; in summary JSON ra stdout; lỗi fatal trả exit code khác 0.
- `validate_answers_with_verification.py`:
  - Args: `--input` (default `data/datasets/qa/verification`), `--report` (mặc định `<input>/validation_report.json`), `--judge`.
  - Gọi `validate_answers_file`; in report JSON ra stdout.

### 2.3. Cách chạy (từ thư mục `backend/`)

Yêu cầu: venv `.venv` đã cài editable; cấu hình `LLM_PROVIDER`/`LLM_MODEL` và API key trong `backend/.env`; đặt `PYTHONIOENCODING=utf-8` trên Windows.

```powershell
cd C:\52300070_TMTHUYEN\LEARN_MORE\Apps\datn-legal-ai\backend
.\.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING="utf-8"

# 1. Smoke 1 row cụ thể, không judge, output riêng
.\.venv\Scripts\python.exe scripts\generate_answers_with_verification.py `
  --row-id ba5758cf551a8306:original `
  --output-dir data\datasets\qa\verification_smoke

# 2. Validate smoke
.\.venv\Scripts\python.exe scripts\validate_answers_with_verification.py `
  --input data\datasets\qa\verification_smoke

# 3. Chạy full 323 row (316 row có verified result sinh answer; 7 row skipped)
.\.venv\Scripts\python.exe scripts\generate_answers_with_verification.py `
  --output-dir data\datasets\qa\verification

# 4. Validate sau khi sinh (không judge)
.\.venv\Scripts\python.exe scripts\validate_answers_with_verification.py `
  --input data\datasets\qa\verification

# 5. (Tuỳ chọn) chạy judge sau
.\.venv\Scripts\python.exe scripts\validate_answers_with_verification.py `
  --input data\datasets\qa\verification --judge
```

Kiểm tra smoke trước khi chạy full:
- system message không chứa "QUY TẮC BẮT BUỘC";
- user message có 4 khối `QUESTION`, `LEGAL_CONTEXT`, `DỮ KIỆN ĐÃ KIỂM CHỨNG`, `KẾT QUẢ KIỂM CHỨNG`;
- `rule_verification` là text render tiếng Việt, không chứa `rule_id`/predicate thô;
- `answers.original` giữ nguyên, `answers.with_verification` có answer;
- 7 row `HNGD_D74_01` (`PENDING_REVIEW`) nằm trong `skipped.jsonl` và `with_verification = null`.

---

## 3. Tiến độ

- [x] Tạo package `backend/src/generation/verification/` (`prompt_builder.py`, `validators.py`, `judge.py`, `service.py`, `__init__.py`)
- [x] Tạo `backend/scripts/generate_answers_with_verification.py`
- [x] Tạo `backend/scripts/validate_answers_with_verification.py`
- [x] Chạy smoke 1 row (`ba5758cf551a8306:original`), kiểm tra message/output/call log
- [ ] Chạy full 323 row, kiểm tra 316 answer + 7 skipped
- [x] Chạy validate sau + judge smoke (`--judge` PASS 1/1)
