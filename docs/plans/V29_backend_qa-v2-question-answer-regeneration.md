# V29 — Regen answer QA V2 từ row hiện có

> Trạng thái: **Đã triển khai code regen answer**; mới verify offline bằng `py_compile` + `--dry-run`, **chưa gọi LLM**.
> Người thực hiện: agent
> Thời gian: 2026-12-22 (cập nhật 2026-12-23)
> Phạm vi: `backend`
> Contract liên quan: `docs/contracts/GENERATED_QA_V2.md` (schema `2.1`)
> Nguồn context: `backend/data/processed/qa_selected_article_context.json`
> Dataset nguồn: `backend/data/datasets/qa/v2/generated_gemini_v1/`
> Output mặc định: `backend/data/datasets/qa/v2/generated_gemini_v1_regen/`

---

## 1. Mục tiêu

Chỉ sinh lại `answer` cho các row đã có trong `scenario_qa.jsonl`; giữ nguyên `question`, `id`, `qa_type`, `article_id`, `category`, `source`, `variant_type`, `reasoning_type`, `scenario_group_id`:

- Không có question regen.
- Không sửa dataset nguồn.
- Lọc khi xuất output regen, không xoá dataset nguồn: mỗi Article tối đa 10 `PHAN_THUC` và 2 `TINH_TIET_DU`; row vượt giới hạn không có trong output regen.
- Mỗi row cập nhật: `answer`, `unresolved_facts`, `relevant_laws`, `relevant_documents`, `status`, `status_reasons`, `attempt`.
- LLM chỉ trả JSON đúng 3 field: `answer`, `used_candidate_ids`, `unresolved_facts`.
- `relevant_laws`: giữ các law LLM dùng/cite + bổ sung tối đa 2 law nhiễu từ context gốc; `relevant_documents` dựng từ `relevant_laws`.
- `KHONG_CO_CAN_CU`: answer đúng duy nhất câu `Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này.`, `used_candidate_ids=[]`, `unresolved_facts=[]`, không marker; metadata `relevant_laws` giữ từ context.

## 2. Phạm vi code

Thêm mới:

- `backend/src/generation/qa_v2/answer_regeneration.py`
  - Prompt answer regen: `SYSTEM_PROMPT_ANSWER_REGEN`, `USER_PROMPT_TEMPLATE_ANSWER_REGEN`, `DEFAULT_FEW_SHOT_ANSWER_EXAMPLES`.
  - Service `AnswerRegenerationService` và hàm `run_answer_regeneration_v2`.
  - Xử lý filter row, gọi LLM, parse JSON, dựng `RawQAItemV2`, gọi `post_process_item`, validate/retry/fallback, checkpoint/resume, report, manifest.
- `backend/scripts/regenerate_legal_qa_v2.py`
  - CLI mỏng; mặc định dry-run, chỉ gọi LLM khi có `--apply`.

Sửa nhỏ:

- `backend/src/generation/qa_v2/validator.py`
  - Bỏ các check nhãn/từ khóa hardcode trong answer:
    - bỏ `VARIANT_MISSING_CONCLUSION` (bắt chữ `"kết luận"`);
    - bỏ `TINH_TIET_DU_MENTIONS_EXTRANEOUS` (bắt từ khóa `"tình tiết dư"` / `"chi tiết dư"`);
    - bỏ `THIEU_DU_KIEN_MISSING_CONDITIONAL_MARKER` (bắt từ khóa trong `_ANSWER_UNRESOLVED_MARKERS` và hàm `_contains_any`).
  - Thêm `validate_row_v2` để validate nội tại một row (không gồm cảnh báo mục tiêu group) cho retry/fallback.
  - Vẫn giữ check schema, question, citation/marker, variant cấu trúc, `unresolved_facts`, `relevant_laws` + law nhiễu, group/Article.

Tái sử dụng, không sửa:

- `context_adapter.py`: rebuild candidate/context từ `qa_selected_article_context.json`.
- `post_processor.py`: map `candidate_id` → `citation_id`, dựng `relevant_laws` + tối đa 2 law nhiễu, refusal, `relevant_documents`.
- `models.py`, `llm_client.py`, `setting_config.py`, `file_util.py`, `logger.py`.
- Không thêm `regen_models.py`, không thêm `regen_prompt_builder.py`, không sửa `prompt_builder.py`.

## 3. Prompt answer regen

Nội dung đầy đủ nằm trong `answer_regeneration.py`. Quy tắc chính:

- Input: `question`, `article_context`, `provision_context`, `supporting_context`, `few_shot_examples`; không truyền `variant_type`, `reasoning_type`, `scenario_group_id` hay mô tả theo từng loại biến thể.
- LLM suy luận trực tiếp từ dữ kiện câu hỏi và căn cứ pháp lý: thiếu dữ kiện thì ghi `unresolved_facts`; không có provision giải quyết được thì trả câu refusal cố định; có ngoại lệ/dẫn chiếu thì xét quan hệ provision trong context.
- Chọn căn cứ ưu tiên `Điểm > Khoản > Điều`; chỉ dùng provision trong `provision_context`; marker `[n]` đúng `candidate_id`; `used_candidate_ids` khớp chính xác tập marker.
- Citation ghi nguyên văn trường `citation` + `[n]`.
- Cấm gộp marker `[1, 2]`, `[1,2]`, `[1, 2, 3]`, `[1; 2]`, `[1, 2, 3, n]`; khi cần nhiều marker viết `[1][2][3]`.
- Mỗi căn cứ trình bày riêng thành một khối:
  - `Căn cứ: <citation nguyên văn> [n].`
  - `Nội dung: <nội dung ngắn của đúng căn cứ>`
  - `Đối chiếu tình tiết: <đối chiếu dữ kiện với điều kiện của đúng căn cứ>`
- Không dồn citation lên đầu; không gộp nội dung nhiều căn cứ rồi đặt marker liên tiếp ở cuối.
- Kết thúc bằng `Kết luận: <kết luận trực tiếp>`. Khi từng căn cứ đã có marker, phần kết luận có thể không kèm marker; nếu nhắc lại nhiều căn cứ thì `[1][2]`.
- Answer dùng đủ 4 nhãn `Căn cứ`, `Nội dung`, `Đối chiếu tình tiết`, `Kết luận`.
- Khi cần nhiều bước suy luận, các khối căn cứ xếp theo trình tự áp dụng; khối sau dùng kết quả đối chiếu của khối trước; diễn đạt nối bước tự nhiên.
- Few-shot gồm 3 ví dụ: 1-hop, nhiều bước Điều 423, refusal; không gắn nhãn variant/reasoning.
- Output JSON đúng 3 field `answer`, `used_candidate_ids`, `unresolved_facts`.

## 4. Luồng xử lý một row

1. Chọn row theo `--row-ids`, `--article-ids`, `--status`, `--variant-types`, `--limit`.
2. Rebuild context bundle bằng `ContextAdapter`.
3. Gọi LLM sinh JSON answer regen.
4. Dựng `RawQAItemV2` giữ `question`, `variant_type`, `reasoning_type`, `scenario_group_id` cũ.
5. Gọi `post_process_item` để map marker, dựng `relevant_laws` + law nhiễu, `relevant_documents`.
6. Giữ metadata cũ, chỉ cập nhật các field answer/laws/status/attempt.
7. Validate bằng `validate_row_v2`; retry tối đa `--max-retries` nếu row mới `failed` hoặc tệ hơn row nguồn.
8. Chọn row tốt nhất; fallback row nguồn nếu row mới tệ hơn.
9. Ghi raw response, checkpoint, output; cuối cùng validate toàn bộ bằng `validate_rows` và ghi report/manifest.

## 5. CLI

```powershell
# dry-run, không gọi LLM
.\.venv\Scripts\python.exe scripts\regenerate_legal_qa_v2.py --dry-run --status failed --limit 20

# smoke 20 row failed
.\.venv\Scripts\python.exe scripts\regenerate_legal_qa_v2.py --apply --status failed --limit 20

# full
.\.venv\Scripts\python.exe scripts\regenerate_legal_qa_v2.py --apply
```

Tham số: `--source-dir`, `--output-dir`, `--context-file`, `--row-ids`, `--article-ids`, `--status`, `--variant-types`, `--limit`, `--max-phan-thuc-per-article` (mặc định 10), `--max-tinh-tiet-du-per-article` (mặc định 2), `--max-retries`, `--resume/--no-resume`, `--dry-run`, `--apply`.

## 6. Output

```text
generated_gemini_v1_regen/
├── scenario_qa.jsonl
├── manifest.json
├── validation_report.json
├── regen_report.json
├── regen_checkpoint.json
├── prompts/
│   ├── system_prompt.txt
│   ├── user_prompt_template.txt
│   └── few_shot_examples.json
└── raw_responses/
    └── <row_id>_attempt<n>.json
```

## 7. Kiểm tra

- Đã chạy `py_compile` cho 3 file.
- Đã chạy `--dry-run --status failed --limit 5`: chọn đúng 5 row, không gọi LLM.
- Đã chạy `--dry-run` không filter: 2604 row nguồn → 2155 row được chọn, lọc 449 row vượt giới hạn (PHAN_THUC còn 949, TINH_TIET_DU còn 75).
- Đã test offline end-to-end bằng fake client: prompt không chứa `variant_type`/`reasoning_type`/`scenario_group_id`; output chỉ chứa row được chọn.
- Chưa chạy `--apply`, chưa gọi LLM, chưa chạy pytest, chưa commit/push.
