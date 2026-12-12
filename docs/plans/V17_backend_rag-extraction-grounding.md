# V16 — RAG extraction grounding: few-shot + validation

## Trạng thái

- **Trạng thái:** Đã triển khai code; chưa chạy live test.
- **Người thực hiện:** AI coding agent.
- **Thời gian:** 2026-12-11.
- **Scope:** `backend`
- **Mục tiêu:** giảm ảo giác trích xuất bằng few-shot trong prompt + validation grounding tối thiểu, không hardcode semantic từng predicate.

## 1. Bối cảnh

Hai run đã phân tích:

- `backend/src/rag/rag_runs/20261211_161427_a0f2bb85.json`
  - Facts đúng, `missing_facts = []`.
  - Verification báo sai `INDETERMINATE` do truyền object bọc thay vì `facts["facts"]`.
- `backend/src/rag/rag_runs/20261211_165803_d271646b.json`
  - Input: `Được phép kết hôn với người yêu cũ không?`
  - Model điền đủ 7/7 fact không có trong input.
  - Evidence của cả 7 fact là nguyên câu hỏi.
  - `missing_facts = []`.
  - Đây là ảo giác trích xuất.

Prompt hiện tại đã có ràng buộc:

- chỉ dùng giá trị có trong INPUT;
- không tự điền khi thiếu căn cứ;
- dữ kiện không xác định phải vào `missing_facts`.

Tuy nhiên prompt chỉ là instruction, không phải enforcement. Vì vậy cần:

1. Few-shot ví dụ cho trường hợp thiếu dữ kiện.
2. Validation grounding tối thiểu.
3. Sửa plumbing verification.
4. Fallback khi không có fact hợp lệ.

## 2. Nguyên tắc thiết kế

- **Không hardcode semantic** kiểu “evidence phải chứa từ khóa nam/nữ”, “boolean phải có cụm tự nguyện”.
- Chỉ kiểm tra **contract**:
  - fact phải có evidence;
  - evidence phải là đoạn trích từ input;
  - evidence không được là câu hỏi;
  - nếu là số, evidence phải chứa đúng con số.
- Fact không đạt grounding → không dùng, đưa predicate vào `missing_facts`.
- `missing_facts` phải được suy ra từ kết quả validate, không tin danh sách model tự khai.
- Nếu không còn fact hợp lệ → trả lời nội dung pháp luật chung, không ép verification.
- Không sửa `semantic.py`/`hybrid.py`.

## 3. Module đã sửa

- `backend/src/reasoning/fact_extractor.py`
  - Few-shot prompt.
  - Validation grounding.
- `backend/src/reasoning/rule_service.py`
  - Truyền `input_text` vào validate.
  - Thêm `select_answerable_results`.
- `backend/src/rag/rag_service.py`
  - Truyền đúng facts vào verification.
  - Dùng `select_answerable_results`.
  - Citations lấy từ danh sách đã format.
- `backend/tests/unit/reasoning/test_fact_extractor.py`
  - Cập nhật evidence trong fixture cũ cho khớp validation mới.

## 4. Mô tả thay đổi đã thực hiện

### 4.1. Few-shot prompt

Thêm hằng số `_FEW_SHOT_EXAMPLES` trong `fact_extractor.py` với 2 ví dụ:

- Input thiếu dữ kiện → `facts = {}`, `missing_facts = [...]`, `evidence = {}`.
- Input có dữ kiện rõ → facts + evidence trích nguyên văn.

Few-shot được chèn vào `_build_prompt()` sau schema, trước phần tình huống cần phân tích.

Lưu ý: prompt RAG thực tế đang dùng `FactExtractor.build_prompt_for_rules()` → `_build_prompt()`, không phải `task_registry.LEGAL_FACT_EXTRACTION.user_prompt`.

### 4.2. Validation grounding

Thêm các helper trong `fact_extractor.py`:

- `_normalize_text()`: chuẩn hoá casefold và whitespace.
- `_contains_number_token()`: kiểm tra evidence có chứa giá trị số.
- `_validate_evidence_grounding()`: kiểm tra evidence có thật sự nằm trong input.

Quy tắc:

1. Evidence phải là string không rỗng.
2. Evidence normalized phải là substring của input normalized.
3. Evidence chứa `?` bị coi là câu hỏi, không phải dữ kiện.
4. Với `integer`/`number`, evidence phải chứa đúng giá trị số.
5. Fact không đạt → bỏ khỏi facts, đưa predicate vào `missing_facts`.
6. `missing_facts` được suy ra từ `required_predicates - normalized_facts`.

`validate_output()`, `validate_output_for_rules()`, `validate_extraction_output()` nhận thêm `input_text`.

### 4.3. Sửa plumbing verification

`RAGService._run_verification()` lấy inner facts:

```python
facts_payload = facts if isinstance(facts, dict) else {}
if isinstance(facts_payload.get("facts"), dict):
    facts_payload = facts_payload["facts"]
```

Sau đó truyền `facts_payload` vào `RuleService.verify_rules()`.

### 4.4. Filter rule trả lời

Thêm `RuleService.select_answerable_results()`:

- Chỉ giữ rule `applicability_status == "APPLICABLE"`.
- Compliance thuộc `COMPLIANT`, `VIOLATED`, `DERIVED`.
- Loại `NOT_APPLICABLE` và `INDETERMINATE` khỏi prompt trả lời.

`RAGService` dùng method này thay cho `filter_verified_results()`.

### 4.5. Citations

`RAGService` lấy citations từ `formatted_relevant_laws` thay vì raw `relevant_laws`.

## 5. Acceptance criteria

- [x] Prompt extraction có few-shot cho missing facts.
- [x] Validator từ chối fact không có evidence hợp lệ.
- [x] Validator từ chối evidence là câu hỏi.
- [x] Validator từ chối số không xuất hiện trong evidence.
- [x] `missing_facts` được suy ra từ fact hợp lệ.
- [x] Verification nhận đúng `facts["facts"]`.
- [x] Rule `NOT_APPLICABLE`/`INDETERMINATE` không vào prompt QA.
- [x] Citations lấy từ danh sách đã format.
- [ ] Live test toàn pipeline (chưa chạy).
- [ ] Chạy pytest (người dùng yêu cầu bỏ qua).

## 6. Kiểm tra đã chạy

- `py_compile` cho 3 file code: pass.
- `black --check` cho 3 file code: pass.
- Không chạy pytest/live test theo yêu cầu.

## 7. Rủi ro và lưu ý

- Few-shot làm prompt dài thêm; cần theo dõi `max_seq_length`.
- Evidence là câu hỏi bị loại; nếu input hợp lệ có câu hỏi chứa dữ kiện, model cần trích đoạn khẳng định thay vì cả câu hỏi.
- Không kiểm tra semantic của enum/boolean; phần này vẫn phụ thuộc model/data/eval.
- Chưa sửa B3 (flatten context) và bug phụ `parent_id`; có thể làm ở plan sau nếu cần.
