# V21 — Hoàn thiện xử lý ngoại lệ và suy luận nối chuỗi nhiều bước (multi-hop)

> Ngày cập nhật: 2026-12-14  
> File liên quan: `backend/src/reasoning/rule_service.py`, `backend/src/rag/task_registry.py`, `backend/data/rules/catalogs/predicates.json`, `backend/data/rules/blds_2015.json`, `backend/data/rules/hngd_2014.json`, `backend/tests/fixtures/reasoning/rule_cases.jsonl`, `backend/tests/unit/reasoning/test_rule_evaluation.py`

## 1. Bối cảnh và các điểm cần xử lý

Qua rà soát luồng `mode == "scenario"` và bộ 45 rule hiện có (`6` HNGĐ, `39` BLDS), phần xử lý ngoại lệ (`unless`) và suy luận liên rule còn 4 vấn đề chính khi chạy tình huống thực tế và phản ví dụ:

1. **Kết quả `EXCEPTED` bị lọc bỏ trước bước trả lời:** `RuleService.select_answerable_results` chỉ giữ `applicability_status == "APPLICABLE"`, khiến các rule thỏa mãn `when` nhưng rơi vào ngoại lệ (`EXCEPTED`) bị loại sạch và rơi về nhánh RAG thường.
2. **Thiếu `unless` so với luật gốc và dùng biến cờ gộp:**
   - `BLDS_D254_K1_01` gộp chung quyền mở lối đi qua với nghĩa vụ đền bù nhưng chưa có `unless` cho đoạn *"trừ trường hợp có thỏa thuận khác"*.
   - Khoản 2 Điều 601 (`BLDS_2015_D601_K2`) và Khoản 1, 2 Điều 603 (`BLDS_2015_D603_K1`, `BLDS_2015_D603_K2`) còn thiếu rule cho thỏa thuận khác của người được giao chiếm hữu/sử dụng và trường hợp liên đới bồi thường.
   - Ngoại lệ Điều 599 (`tort.exempted_under_blds_d599`) và Điều 129 (`transaction.recognized_valid_under_d129_form_exception`) chỉ mới là cờ boolean gộp, chưa tách thành rule chi tiết (nhất là Khoản 3 Điều 599 khi cơ sở quản lý chứng minh không có lỗi).
3. **`EXCEPTION_INDETERMINATE` bị loại khỏi prompt kiểm chứng:** Theo logic Kleene K3 kết hợp grounding chặt, khi câu hỏi tự nhiên không nhắc tới ngoại lệ thì `unless` trả về `UNKNOWN` (`EXCEPTION_INDETERMINATE`) và bị `select_answerable_results` gạt bỏ.
4. **Chưa suy luận nối chuỗi (`multi-hop`):** `RuleService.verify_rules` chỉ chạy `evaluate_rule` một lượt độc lập trên `facts` gốc, nên `derived_facts` của rule trước (Điều 599 $\rightarrow$ Điều 586 $\rightarrow$ Điều 74 HNGĐ; Điều 129 $\rightarrow$ Điều 122; Điều 620 $\rightarrow$ Điều 651) không truyền sang rule sau.

---

## 2. Thay đổi đã thực hiện

### 2.1. Giữ kết quả ngoại lệ và cập nhật prompt (`rule_service.py`, `task_registry.py`)

- **`backend/src/reasoning/rule_service.py` — `select_answerable_results`:**
  - Giữ lại `APPLICABLE` (với `compliance_status` thuộc `COMPLIANT`, `VIOLATED`, `DERIVED`), đồng thời giữ thêm **`EXCEPTED`** và **`EXCEPTION_INDETERMINATE`**.
  - Vẫn loại `NOT_APPLICABLE` và `INDETERMINATE` (khi `when` là `UNKNOWN`) để giữ nguyên fallback về RAG thường với câu hỏi không chứa dữ kiện.
- **`backend/src/rag/task_registry.py` — `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION`:**
  - Bổ sung hướng dẫn lập luận cho trạng thái `EXCEPTED` (nêu rõ quy tắc thỏa `when` nhưng bị loại trừ do rơi vào ngoại lệ) và `EXCEPTION_INDETERMINATE` (nêu kết luận có điều kiện và liệt kê các ngoại lệ còn thiếu trong `missing_facts`).

### 2.2. Bổ sung rule ngoại lệ và predicates (`blds_2015.json`, `hngd_2014.json`, `predicates.json`)

- **`backend/data/rules/catalogs/predicates.json`:** Bổ sung các predicate mới cho Điều 254, 601, 603, 599, 129 (tổng `182` predicate).
- **`backend/data/rules/blds_2015.json`:**
  - Cập nhật `BLDS_D254_K1_01` giữ quyền mở lối đi qua, tách nghĩa vụ đền bù sang `BLDS_D254_K1_02` kèm `unless: [["passage.parties_have_other_agreement", "eq", true]]`.
  - Bổ sung `BLDS_D601_K2_02` (người được chủ sở hữu giao chiếm hữu/sử dụng nguồn nguy hiểm cao độ trừ trường hợp có thỏa thuận khác và các ngoại lệ Khoản 3).
  - Bổ sung `BLDS_D603_K1_02` (người chiếm hữu/sử dụng súc vật trừ trường hợp có thỏa thuận khác hoặc lỗi hoàn toàn của người thứ ba) và `BLDS_D603_K2_02` (chủ sở hữu và người thứ ba cùng có lỗi $\rightarrow$ liên đới bồi thường).
  - Bổ sung `BLDS_D599_K1_01`, `BLDS_D599_K2_01`, `BLDS_D599_K3_01` (bao gồm nhánh cơ sở quản lý chứng minh không có lỗi dẫn xuất `tort.exempted_under_blds_d599 = false`).
  - Bổ sung `BLDS_D129_K1_01`, `BLDS_D129_K2_01` dẫn xuất `transaction.recognized_valid_under_d129_form_exception = true`, và `BLDS_D620_K1_02` dẫn xuất `heir.estate_renunciation_is_valid = false` khi từ chối di sản nhằm trốn tránh nghĩa vụ tài sản.
  - Gắn `links` quan hệ `EXCEPTION_REFERENCE` từ `BLDS_D122_01` $\rightarrow$ `BLDS_D129_*`, `BLDS_D586_K2_01`/`02` $\rightarrow$ `BLDS_D599_*`, `BLDS_D651_K1_K2_01` $\rightarrow$ `BLDS_D620_*`.
- **`backend/data/rules/hngd_2014.json`:** Gắn thêm `links` `EXCEPTION_REFERENCE` từ `HNGD_D74_01` sang `BLDS_D599_K1_01`, `BLDS_D599_K2_01`, `BLDS_D599_K3_01` (vẫn giữ `status: "PENDING_REVIEW"`).

### 2.3. Nối chuỗi multi-hop và mở rộng rule liên kết (`rule_service.py`)

- **`verify_rules`:** Chạy vòng lặp hội tụ tối đa `len(rules) + 1` lượt trên `working_facts = dict(facts)` (không làm biến đổi `facts` gốc). Sau mỗi lượt, nạp thêm `derived_facts` từ các rule `APPLICABLE` vào `working_facts` nếu predicate chưa tồn tại trong `working_facts`.
- **`retrieve_rules_with_stats` & `_expand_linked_rules`:** Tự động kéo thêm các rule được liên kết theo quan hệ `REQUIRES_STATUTORY_GROUND` và `EXCEPTION_REFERENCE` trong giới hạn `max_rules`.

### 2.4. Cập nhật unit test (`rule_cases.jsonl`, `test_rule_evaluation.py`)

- Thêm 9 fixture (`TC_61` đến `TC_69`) trong `backend/tests/fixtures/reasoning/rule_cases.jsonl`.
- Thêm 4 test trong `backend/tests/unit/reasoning/test_rule_evaluation.py`:
  - `test_select_answerable_results_keeps_exceptions`
  - `test_multihop_counterfactual_d586_d599_hngd_d74`
  - `test_multihop_counterfactual_d122_d129_and_d620_d651`
  - `test_retrieve_rules_expands_exception_and_statutory_links`

---

## 3. Kiểm tra đã chạy

Sau lần chỉnh sửa cuối (trên thư mục `backend/`):
- `python -m pytest tests/unit/reasoning -v`: **14/14 passed** (gồm kiểm định schema/KG/predicate cho toàn bộ `55` rule).
- `python -m pytest tests/unit -q`: **43/43 passed**.
- `python -m black --check src/reasoning/rule_service.py src/rag/task_registry.py tests/unit/reasoning/test_rule_evaluation.py`: **pass**.
- Chưa chạy kiểm thử live end-to-end với LLM thật qua `/qa/test`.
