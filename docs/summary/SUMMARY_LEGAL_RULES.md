# SUMMARY LEGAL RULES — Hệ thống Quy tắc Pháp lý & Suy luận Biểu trưng

Tài liệu phân tích và tổng hợp hệ thống **Legal Rules & Reasoning Engine V1** trong dự án **Legal AI — Knowledge Graph & Counterfactual Reasoning** (`backend/`).

---

## Tổng quan

### Vai trò trong kiến trúc Neuro-Symbolic

Hệ thống sử dụng cách tiếp cận **Neuro-Symbolic Legal AI**, tách biệt hai tầng xử lý để hạn chế ảo giác của mô hình ngôn ngữ và đảm bảo khả năng truy vết căn cứ pháp lý:

- **Tầng Neural (LLM / Extractor):** Chuyển câu hỏi tình huống tiếng Việt thành các sự kiện nguyên tử (`facts`) gắn với tên vị từ chuẩn hóa, không tự đưa ra kết luận đúng/sai hoặc hiệu lực pháp lý (`FactExtractor`).
- **Tầng Symbolic (Rule Engine & Knowledge Graph):** Kiểm định tính hợp lệ của bộ quy tắc dựa trên đồ thị tri thức (`validate_rule`), sau đó suy luận bằng **logic 3 giá trị Kleene K3** (`TRUE`, `FALSE`, `UNKNOWN`) trên hai pha tách biệt (**Applicability** và **Compliance / Derivation**) kèm mẫu giải thích chuẩn hóa (`evaluate_rule`).

```mermaid
flowchart TD
    subgraph KB ["Cơ sở Tri thức & Đặc tả (backend/data/rules/)"]
        Rules["Rule Files (blds_2015.json, hngd_2014.json)"]
        Schemas["JSON Schemas V1 (rule_schema_v1.json, fact_schema_v1.json)"]
        Catalogs["Catalogs (predicates.json, effects.json, explanations.json)"]
        KG["Knowledge Graph (nodes.json / Neo4j)"]
    end

    Rules --> Val["Validator (src/reasoning/validator.py)"]
    Schemas --> Val
    Catalogs --> Val
    KG --> Val

    UserQ["Câu hỏi tình huống"] --> FE["FactExtractor (src/reasoning/fact_extractor.py)"]
    Catalogs --> FE
    Rules --> FE

    FE -->|"facts + missing_facts"| Eval["Kleene K3 Evaluator (src/reasoning/evaluator.py)"]
    Rules --> Eval
    Catalogs --> Eval

    Eval --> Output["Kết quả suy luận:
    applicability_status + compliance_status
    + missing_facts + derived_facts + explanation"]

    Rules --> Insp["RuleInspector (scripts/inspect_legal_rules.py)"]
    KG --> Insp
    Insp --> ContextJSON["rule_graph_context_all.json (đầu vào cho V10 QA Gen)"]
```

---

### Cấu trúc thư mục & thành phần liên quan

| Thành phần | Đường dẫn | Vai trò chính |
| --- | --- | --- |
| **Rule Dataset (BLDS 2015)** | `backend/data/rules/blds_2015.json` | 39 rules hình thức hóa cho Bộ luật Dân sự 2015. |
| **Rule Dataset (HNGĐ 2014)** | `backend/data/rules/hngd_2014.json` | 6 rules hình thức hóa cho Luật Hôn nhân và gia đình 2014. |
| **Rule Schema** | `backend/data/rules/schemas/rule_schema_v1.json` | JSON Schema Draft 2020-12 định nghĩa 10 trường bắt buộc, cây biểu thức điều kiện, effect và link. |
| **Fact Schema** | `backend/data/rules/schemas/fact_schema_v1.json` | JSON Schema cho tình huống kiểm thử (`Legal Case`): `facts` đầu vào và `expected` tách hai trục trạng thái. |
| **Predicates Catalog** | `backend/data/rules/catalogs/predicates.json` | Từ điển chuẩn hóa **160 vị từ** thuộc **14 domain**, quy định chặt kiểu dữ liệu và `allowed_values`. |
| **Effects Catalog** | `backend/data/rules/catalogs/effects.json` | Định nghĩa **6 `rule_kinds`** và **5 `effects`** cùng `evaluation_mode`. |
| **Explanations Catalog** | `backend/data/rules/catalogs/explanations.json` | 8 template thông báo tiếng Việt tương ứng các trạng thái Applicability và Compliance. |
| **Rule Validator** | `backend/src/reasoning/validator.py` | Kiểm định schema, kiểu vị từ/toán tử, liên kết `node_id` với `nodes.json` và `rule_id` đích. |
| **Rule Evaluator** | `backend/src/reasoning/evaluator.py` | Bộ suy luận Kleene K3 đánh giá `when` → `unless` → `then` và sinh giải thích. |
| **Fact Extractor** | `backend/src/reasoning/fact_extractor.py` | Gom predicate đầu vào của rule, dựng prompt trích xuất facts cho LLM và kiểm định output JSON. |
| **Fixture kiểm thử** | `backend/tests/fixtures/reasoning/rule_cases.jsonl` | **76 test cases** (`TC_01`–`TC_60` kèm nhánh phụ) kiểm thử đánh giá suy luận. |
| **Script kiểm định** | `backend/scripts/test_reasoning.py` | CLI chạy `validate_rule` trên toàn bộ rule và đối chiếu 76 cases với `evaluate_rule`. |
| **Script xuất ngữ cảnh** | `backend/scripts/inspect_legal_rules.py` | CLI nối rule với node Neo4j & catalog (`--all` → `rule_graph_context_all.json`, `--rule-id` → `rule_graph_context_single.json`). |

---

### Giải phẫu đặc tả Rule V1 (`rule_schema_v1.json`)

Mỗi rule là một JSON object với `additionalProperties: false` và đúng **10 trường bắt buộc**:

| Trường | Kiểu & Ràng buộc | Ý nghĩa |
| --- | --- | --- |
| `schema_version` | `"1.0"` (const) | Phiên bản cấu trúc đặc tả JSON của rule. |
| `id` | `^[A-Z0-9_]+$` | Mã định danh duy nhất (vd: `BLDS_D117_K1_01`). |
| `source` | `{node_ids: [str...], document_version}` | Neo trực tiếp rule vào `node_id` trong Knowledge Graph; `document_version` ∈ `{ORIGINAL, AMENDED, CONSOLIDATED}`. |
| `kind` | enum (6 giá trị) | Bản chất quy phạm theo `catalogs/effects.json`: `REQUIREMENT`, `PROHIBITION`, `PERMISSION`, `NON_RECOGNITION`, `LIABILITY`, `DERIVATION`. |
| `when` | `condition_expr` | Cây biểu thức logic kích hoạt phạm vi áp dụng (Applicability). |
| `unless` | `list[condition_expr]` | Danh sách điều kiện ngoại lệ trực tiếp loại trừ rule (chỉ cần **một nhánh `TRUE`** là bị loại trừ). |
| `then` | `list[effect_item]` (≥ 1) | Danh sách hệ quả hoặc nghĩa vụ tuân thủ gồm `effect`, `predicate`, `operator` (mặc định `"eq"`), `value`. |
| `links` | `list[rule_link]` | Liên kết cấu trúc tới rule khác (`rule_id`, `relation`, `source_node_id`, `note`). `relation` ∈ `{RELATED_PROVISION, REQUIRES_STATUTORY_GROUND, EXCEPTION_REFERENCE, PREREQUISITE_CONDITION, CONSEQUENCE_OF_VIOLATION}`. **V1 chỉ kiểm tra tồn tại và truy vết, chưa tự động chain đa bước.** |
| `meta` | `{status, revision, description}` | `status` ∈ `{DRAFT, PENDING_REVIEW, VERIFIED, DEPRECATED}`; `revision >= 1`; `description` (≥ 5 ký tự). |
| `extensions` | `object` | Metadata mở rộng: phổ biến là `article_label`; riêng `HNGD_D74_01` có thêm `requires_linked_rule` và `temporal_note`. |

#### Ngữ pháp biểu thức `condition_expr` và toán tử cho phép

- **Điều kiện nguyên tử (`atomic_condition`):** Bộ ba `[predicate, operator, value]`, trong đó `predicate` khớp `^[a-z][a-z0-9_.]*$`.
- **Biểu thức tổ hợp:** Chỉ chứa duy nhất một khóa trong `{"all", "any", "not"}`:
  - `{"all": [...]}`: phép hội (AND), tối thiểu 1 phần tử.
  - `{"any": [...]}`: phép tuyển (OR), tối thiểu 1 phần tử.
  - `{"not": <expr>}`: phép phủ định (NOT).
- **9 toán tử hợp lệ (`ALLOWED_OPERATORS`):** `eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `in`, `not_in`, `exists`.

---

### Hệ thống Catalogs chuẩn hóa

#### Danh mục vị từ (`catalogs/predicates.json`) — 160 vị từ / 14 domain

Toàn bộ vị từ dùng chung quy ước đặt tên `dot-notation` theo domain pháp lý. Phân bố theo domain và kiểu dữ liệu:

| Domain | Số lượng | Nội dung chính |
| --- | ---: | --- |
| `tort` | 43 | Bồi thường thiệt hại ngoài hợp đồng, lỗi, bất khả kháng, con gây thiệt hại, làm công, nguồn nguy hiểm cao độ, súc vật. |
| `transaction` | 31 | Giao dịch dân sự: năng lực chủ thể, tự nguyện, mục đích/nội dung, hình thức, vô hiệu (Điều 122–131), ủy quyền vợ chồng. |
| `heir` | 29 | Người thừa kế: từ chối di sản, tước quyền, suất bắt buộc 2/3, hàng thừa kế, thừa kế thế vị. |
| `third_party_transaction` | 8 | Bảo vệ người thứ ba ngay tình (Điều 133): tài sản đã đăng ký, đấu giá, bản án bị hủy/sửa. |
| `deposit` | 8 | Đặt cọc (Điều 328): bên đặt/nhận từ chối, giao kết hợp đồng, thỏa thuận khác, phạt cọc. |
| `marriage` | 8 | Kết hôn & ly hôn: giới tính cặp đôi, đăng ký kết hôn, tự nguyện, điều cấm, giả tạo, công nhận. |
| `asset` | 6 | Tài sản trong quan hệ HNGĐ và giao dịch: hình thức sở hữu, phân loại BĐS/động sản, đăng ký sở hữu, nguồn thu nhập chính. |
| `possession` | 6 | Chiếm hữu theo thời hiệu (Điều 236): không căn cứ, ngay tình, liên tục, công khai, số năm, xác lập quyền sở hữu. |
| `inheritance` | 5 | Bối cảnh thừa kế: thời điểm mở thừa kế, có di chúc, thừa kế theo pháp luật, hàng trước không còn ai. |
| `contract` | 4 | Hợp đồng & phạt vi phạm (Điều 418): thỏa thuận phạt, vi phạm nghĩa vụ, vừa phạt vừa bồi thường. |
| `person` | 4 | Tuổi kết hôn nam/nữ (`person.male_age`, `person.female_age`), tình trạng chết thực tế / Tòa án tuyên bố chết. |
| `real_estate` | 4 | Bất động sản bị vây bọc, thiếu lối đi, quyền mở lối đi hợp lý và nghĩa vụ đền bù (Điều 254). |
| `property` | 3 | Phân loại động sản / BĐS (`is_movable`, `is_real_estate`) và ngoại lệ thời hiệu theo luật định. |
| `decedent` | 1 | `decedent.knew_acts_and_still_bequeathed_in_will` (khoản 2 Điều 621). |
| **Tổng** | **160** | **151 `boolean`, 5 `enum`, 4 `integer`** (`person.male_age`, `person.female_age`, `child.age`, `possession.duration_years`). |

#### Danh mục `rule_kinds` & `effects` (`catalogs/effects.json`)

| `effect` | `evaluation_mode` | Ý nghĩa khi đánh giá phần `then` (khi rule đã `APPLICABLE`) |
| --- | --- | --- |
| `REQUIRE` | `COMPLIANCE_CHECK` | Vị từ phải thỏa mãn giá trị/toán tử: `TRUE → COMPLIANT`, `FALSE → VIOLATED`, `UNKNOWN → INDETERMINATE`. |
| `PROHIBIT` | `PROHIBITION_CHECK` | Cấm vị từ mang giá trị bị cấm: `TRUE → VIOLATED`, `FALSE → COMPLIANT`, `UNKNOWN → INDETERMINATE`. |
| `PERMIT` | `DERIVATION` | Xác nhận quyền/cơ chế được phép thực hiện, ghi vào `derived_facts` → `DERIVED`. |
| `DENY_RECOGNITION` | `DERIVATION` | Xác lập Nhà nước không thừa nhận trạng thái pháp lý (không đồng nhất cấm trực tiếp) → `DERIVED`. |
| `DERIVE` | `DERIVATION` | Suy diễn trực tiếp hệ quả pháp lý mới vào `derived_facts` → `DERIVED`. |

---

### Cơ chế suy luận, trích xuất & kiểm định (`src/reasoning/`)

#### Bảng chân trị Kleene K3 (`eval_condition_k3`)

- **`all` (AND):** Gặp nhánh `FALSE` → trả về ngay `FALSE` (short-circuit); không có `FALSE` nhưng có ít nhất một nhánh `UNKNOWN` → `UNKNOWN` (gom `missing_facts` khử trùng giữ thứ tự); tất cả `TRUE` → `TRUE`.
- **`any` (OR):** Gặp nhánh `TRUE` → trả về ngay `TRUE` (short-circuit); không có `TRUE` nhưng có ít nhất một nhánh `UNKNOWN` → `UNKNOWN`; tất cả `FALSE` → `FALSE`.
- **`not` (NOT):** `TRUE ↔ FALSE`; `UNKNOWN → UNKNOWN`.
- **So sánh kiểu nghiêm ngặt (`eval_atomic`):** Toán tử `eq` và `neq` kiểm tra cả kiểu dữ liệu (`type(actual_val) is type(target_val)`), tránh nhầm lẫn `True == 1` hoặc `False == 0` trong Python.

#### Luồng đánh giá hai pha tách biệt (`evaluate_rule`)

```mermaid
flowchart TD
    Start["evaluate_rule(rule, facts)"] --> W["Pha 1a: Đánh giá when"]
    W -->|"FALSE"| NA["NOT_APPLICABLE / NOT_EVALUATED"]
    W -->|"UNKNOWN"| IND1["INDETERMINATE / NOT_EVALUATED (+ missing_facts)"]
    W -->|"TRUE"| U["Pha 1b: Kiểm tra từng nhánh unless"]
    U -->|"Có nhánh TRUE"| EXC["EXCEPTED / NOT_EVALUATED"]
    U -->|"Có nhánh UNKNOWN"| EXCI["EXCEPTION_INDETERMINATE / NOT_EVALUATED (+ missing_facts)"]
    U -->|"Tất cả FALSE hoặc rỗng"| APP["APPLICABLE → Pha 2: Đánh giá then"]
    APP -->|"Có VIOLATED"| VIO["APPLICABLE / VIOLATED"]
    APP -->|"Không VIOLATED, có UNKNOWN"| TIND["APPLICABLE / INDETERMINATE (+ missing_facts)"]
    APP -->|"Không lỗi, có DERIVE/PERMIT/DENY_RECOGNITION"| DER["APPLICABLE / DERIVED (+ derived_facts)"]
    APP -->|"Tất cả REQUIRE/PROHIBIT đạt"| COM["APPLICABLE / COMPLIANT"]
```

8 tổ hợp trạng thái ở trên ánh xạ 1-1 tới 8 mẫu câu giải thích trong `catalogs/explanations.json`.

#### Trích xuất sự kiện thực tế (`FactExtractor` — `src/reasoning/fact_extractor.py`)

- `collect_rule_predicates(rule)` chỉ thu thập các vị từ nằm trong `when`, `unless` và các item `then` có `effect` ∈ `{"REQUIRE", "PROHIBIT"}`. Các vị từ đầu ra (`DERIVE`, `PERMIT`, `DENY_RECOGNITION`) bị loại khỏi danh sách yêu cầu trích xuất để model không tự suy diễn kết luận pháp lý.
- `build_prompt(question, rule)` nhúng định nghĩa từng vị từ từ `predicates.json` và ép schema JSON gồm 3 khóa `facts`, `missing_facts`, `evidence`.
- `validate_output(output, rule)` kiểm tra chặt predicate phải thuộc rule, kiểm kiểu (`bool`/`int`/`number`/`str`/`enum`, phân biệt `bool` và `int`), tự bổ sung predicate còn thiếu (`None` hoặc vắng mặt) vào `missing_facts`, và bóc JSON an toàn kể cả khi LLM bọc markdown code fence.

#### Kiểm định toàn vẹn (`validate_rule` — `src/reasoning/validator.py`)

Kiểm tra các nhóm ràng buộc trước khi sử dụng rule:
- Đủ đúng 10 trường bắt buộc, `schema_version == "1.0"`, định dạng `id`.
- Toàn bộ `source.node_ids` và `links[].source_node_id` phải **tồn tại trong `nodes.json`**.
- Toàn bộ `links[].rule_id` phải **tồn tại trong tập rule hiện hành**; `relation` thuộc `ALLOWED_LINK_RELATIONS`.
- `kind` và `then[].effect` hợp lệ theo `catalogs/effects.json`.
- Mọi vị từ trong `when`, `unless`, `then` tồn tại trong `catalogs/predicates.json`, đúng kiểu dữ liệu và toán tử (ví dụ cấm dùng `gt`/`gte`/`lt`/`lte` cho `boolean` hoặc `enum`).
- Metadata hợp lệ (`status`, `revision >= 1`, `description` có nghĩa).

---

## Mô tả rules hiện tại

### Bức tranh tổng thể & thống kê phân bố

Thư mục `backend/data/rules/` hiện chứa **2 file rule** (`blds_2015.json` và `hngd_2014.json`) với tổng cộng **45 rules**, khớp với `backend/data/processed/rule_graph_context_all.json` và được kiểm thử bởi **76 test cases** trong `backend/tests/fixtures/reasoning/rule_cases.jsonl`:

| Chiều thống kê | Phân loại | Tổng (45) | `blds_2015.json` (39) | `hngd_2014.json` (6) |
| --- | --- | ---: | ---: | ---: |
| **Trạng thái (`meta.status`)** | `VERIFIED` | 44 | 39 | 5 |
| | `PENDING_REVIEW` | 1 (`HNGD_D74_01`) | 0 | 1 |
| **Loại quy phạm (`kind`)** | `DERIVATION` | 26 | 26 | 0 |
| | `LIABILITY` | 11 | 10 | 1 |
| | `REQUIREMENT` | 5 | 3 | 2 |
| | `PERMISSION` | 1 | 0 | 1 |
| | `NON_RECOGNITION` | 1 | 0 | 1 |
| | `PROHIBITION` | 1 | 0 | 1 |
| **Số `unless` (ngoại lệ)** | Có ít nhất một `unless` | 21 | 20 | 1 (`HNGD_D74_01`) |
| | Không có `unless` (`[]`) | 24 | 19 | 5 |
| **Liên kết (`links`)** | Có ít nhất một `link` | 40 | 35 | 5 |
| | Không có `link` (`[]`) | 5 | 4 | 1 (`HNGD_D8_K1_01`) |
| **Độ phủ văn bản** | **29 Điều luật** (`Article`) | 29 | 24 Điều | 5 Điều |
| **Bộ kiểm thử (`rule_cases.jsonl`)** | **76 test cases** | 76 | 50 cases | 26 cases |

> **Nhận xét tổng quát:** Phần lớn các rule trong `blds_2015.json` được mô hình hóa theo hướng **suy diễn hệ quả (`DERIVATION` / `LIABILITY`)** dùng effect `DERIVE` (36/39 rules BLDS dùng thuần `DERIVE`), trong khi 6 rules trong `hngd_2014.json` phủ đủ các sắc thái quy phạm (`REQUIREMENT`, `PROHIBITION`, `PERMISSION`, `NON_RECOGNITION`, `LIABILITY`).

---

### Danh mục chi tiết toàn bộ 45 rules theo văn bản & chế định

#### Luật Hôn nhân và gia đình 2014 (`backend/data/rules/hngd_2014.json` — 6 rules, 5 Điều luật)

| Rule ID | Điều luật (`source.node_ids`) | `kind` | `then` (Effect → Predicate) | `unless` | `links` | Trạng thái |
| --- | --- | --- | --- | --- | --- | --- |
| `HNGD_D5_K2_DIEM_A_01` | `LUAT_HNGD_2014_D5_K2`, `_DIEM_A` | `PROHIBITION` | `PROHIBIT` `marriage.is_sham_act=true` | `—` | `HNGD_D8_K1_01` (`CONSEQUENCE_OF_VIOLATION`) | `VERIFIED` |
| `HNGD_D8_K1_01` | `LUAT_HNGD_2014_D8_K1`, `_DIEM_A`..`_D` (5 node) | `REQUIREMENT` | 5 `REQUIRE` (`male_age >= 20`, `female_age >= 18`, `is_voluntary`, `not_lost_civil_capacity`, `violates_prohibited_cases_d5_k2_abcd=false`) | `—` | `—` | `VERIFIED` |
| `HNGD_D8_K2_01` | `LUAT_HNGD_2014_D8_K2` | `NON_RECOGNITION` | `DENY_RECOGNITION` `marriage.state_recognized=false` | `—` | `HNGD_D8_K1_01` (`RELATED_PROVISION`) | `VERIFIED` |
| `HNGD_D24_K2_01` | `LUAT_HNGD_2014_D24_K2` | `PERMISSION` | `PERMIT` `transaction.spousal_authorization_permitted=true` | `—` | `HNGD_D35_K2_01` (`RELATED_PROVISION`) | `VERIFIED` |
| `HNGD_D35_K2_01` | `LUAT_HNGD_2014_D35_K2`, `_DIEM_A`..`_C` (4 node) | `REQUIREMENT` | `REQUIRE` `transaction.written_spousal_agreement=true` | `—` | `HNGD_D24_K2_01` (`RELATED_PROVISION`) | `VERIFIED` |
| `HNGD_D74_01` | `LUAT_HNGD_2014_D74` | `LIABILITY` | `DERIVE` `parent.tort_compensation_liability=true` | `tort.exempted_under_blds_d599=true` | `BLDS_D586_K2_01` (`REQUIRES_STATUTORY_GROUND`) | `PENDING_REVIEW` |

---

#### Bộ luật Dân sự 2015 (`backend/data/rules/blds_2015.json` — 39 rules, 24 Điều luật)

##### Giao dịch dân sự, Vô hiệu & Người thứ ba ngay tình (11 rules, 8 Điều luật)

| Rule ID | Điều luật (`source.node_ids`) | `kind` | `then` (Effect → Predicate) | `unless` | `links` |
| --- | --- | --- | --- | --- | --- |
| `BLDS_D117_K1_01` | `BLDS_2015_D117_K1`, `_DIEM_A`..`_C` (4 node) | `REQUIREMENT` | 3 `REQUIRE` (`participants_have_appropriate_capacity`, `participants_voluntary`, `purpose_and_content_lawful_and_moral`) | `—` | `BLDS_D117_K2_01`, `BLDS_D122_01` |
| `BLDS_D117_K2_01` | `BLDS_2015_D117_K2` | `REQUIREMENT` | `REQUIRE` `transaction.form_compliant=true` | `—` | `BLDS_D117_K1_01`, `BLDS_D122_01` |
| `BLDS_D122_01` | `BLDS_2015_D122` | `DERIVATION` | `DERIVE` `transaction.is_invalid_under_d122=true` | 2 nhánh: ngoại lệ Điều 129 (`form_required && !form_compliant && recognized_valid_under_d129_form_exception`), `has_other_blds_validity_exception` | `BLDS_D117_K1_01`, `BLDS_D117_K2_01`, `BLDS_D133_K2_01` |
| `BLDS_D123_01` | `BLDS_2015_D123` | `DERIVATION` | `DERIVE` `transaction.is_invalid=true` | `—` | `BLDS_D122_01`, `BLDS_D131_K1_K2_01` |
| `BLDS_D124_K1_01` | `BLDS_2015_D124_K1` | `DERIVATION` | `DERIVE` `sham_transaction_is_invalid=true`, `concealed_transaction_is_valid=true` | `concealed_transaction_invalid_under_law=true` | `BLDS_D124_K2_01` |
| `BLDS_D124_K2_01` | `BLDS_2015_D124_K2` | `DERIVATION` | `DERIVE` `transaction.is_invalid=true` | `—` | `BLDS_D124_K1_01` |
| `BLDS_D126_01` | `BLDS_2015_D126_K1`, `_K2` | `DERIVATION` | `DERIVE` `party_entitled_to_request_court_declaration_of_invalidity=true` | `purpose_achieved_despite_mistake=true`, `mistake_immediately_remedied=true` | `BLDS_D127_01` |
| `BLDS_D127_01` | `BLDS_2015_D127` | `DERIVATION` | `DERIVE` `party_entitled_to_request_court_declaration_of_invalidity=true` | `—` | `BLDS_D126_01` |
| `BLDS_D131_K1_K2_01` | `BLDS_2015_D131_K1`, `_K2` | `DERIVATION` | `DERIVE` `no_civil_rights_or_obligations_arise=true`, `parties_must_restore_status_quo_ante_and_return_received=true` | `—` | `BLDS_D122_01`, `BLDS_D123_01` |
| `BLDS_D133_K2_01` | `BLDS_2015_D133_K2` | `DERIVATION` | `DERIVE` `third_party_transaction.is_not_invalid=true` | `—` | `BLDS_D133_K2_02`, `BLDS_D122_01` |
| `BLDS_D133_K2_02` | `BLDS_2015_D133_K2` | `DERIVATION` | `DERIVE` `third_party_transaction.is_invalid=true` | 2 nhánh kết hợp `is_bona_fide`: qua đấu giá (`acquired_via_competent_auction`) hoặc theo bản án/QĐ bị hủy/sửa | `BLDS_D133_K2_01`, `BLDS_D122_01` |

##### Tài sản, Xác lập quyền sở hữu theo thời hiệu & Lối đi liền kề (3 rules, 2 Điều luật)

| Rule ID | Điều luật (`source.node_ids`) | `kind` | `then` (Effect → Predicate) | `unless` | `links` |
| --- | --- | --- | --- | --- | --- |
| `BLDS_D236_01` | `BLDS_2015_D236` | `DERIVATION` | `DERIVE` `possessor.becomes_lawful_owner_by_prescription=true` (động sản ≥ 10 năm) | `property.statute_acquisition_excluded_by_law=true` | `BLDS_D236_02` |
| `BLDS_D236_02` | `BLDS_2015_D236` | `DERIVATION` | `DERIVE` `possessor.becomes_lawful_owner_by_prescription=true` (BĐS ≥ 30 năm) | `property.statute_acquisition_excluded_by_law=true` | `BLDS_D236_01` |
| `BLDS_D254_K1_01` | `BLDS_2015_D254_K1` | `REQUIREMENT` | `DERIVE` `owner.entitled_to_demand_reasonable_passage=true` **+** `REQUIRE` `owner.must_compensate_adjacent_owner_for_passage=true` | `—` | `—` |

##### Bảo đảm thực hiện nghĩa vụ (Đặt cọc) & Phạt vi phạm hợp đồng (4 rules, 2 Điều luật)

| Rule ID | Điều luật (`source.node_ids`) | `kind` | `then` (Effect → Predicate) | `unless` | `links` |
| --- | --- | --- | --- | --- | --- |
| `BLDS_D328_K2_01` | `BLDS_2015_D328_K2` | `DERIVATION` | `DERIVE` `deposit.property_belongs_to_recipient=true` | `deposit.parties_have_other_agreement=true` | `BLDS_D328_K2_02` |
| `BLDS_D328_K2_02` | `BLDS_2015_D328_K2` | `LIABILITY` | `DERIVE` `deposit.recipient_must_return_deposit_and_pay_penalty=true` | `deposit.parties_have_other_agreement=true` | `BLDS_D328_K2_01` |
| `BLDS_D328_K2_03` | `BLDS_2015_D328_K2` | `DERIVATION` | `DERIVE` `deposit.property_returned_or_deducted_from_payment_obligation=true` | `deposit.parties_have_other_agreement=true` | `BLDS_D328_K2_01` |
| `BLDS_D418_K3_01` | `BLDS_2015_D418_K3` | `DERIVATION` | `DERIVE` `contract.breaching_party_only_liable_for_penalty=true` | `—` | `—` |

##### Bồi thường thiệt hại ngoài hợp đồng (11 rules, 6 Điều luật)

| Rule ID | Điều luật (`source.node_ids`) | `kind` | `then` (Effect → Predicate) | `unless` | `links` |
| --- | --- | --- | --- | --- | --- |
| `BLDS_D584_K1_K2_01` | `BLDS_2015_D584_K1`, `_K2` | `LIABILITY` | `DERIVE` `tort.tortfeasor_must_compensate=true` | `caused_by_force_majeure=true`, `entirely_victim_fault=true` | `BLDS_D585_K2_01`, `BLDS_D585_K4_01` |
| `BLDS_D585_K2_01` | `BLDS_2015_D585_K2` | `DERIVATION` | `DERIVE` `tort.entitled_to_reduction_of_compensation=true` | `—` | `BLDS_D584_K1_K2_01` |
| `BLDS_D585_K4_01` | `BLDS_2015_D585_K4` | `DERIVATION` | `DERIVE` `tort.victim_fault_portion_not_compensated=true` | `—` | `BLDS_D584_K1_K2_01` |
| `BLDS_D586_K2_01` | `BLDS_2015_D586_K2` | `LIABILITY` | `DERIVE` `tort.blds_parental_liability_grounds_satisfied=true`, `parent.primary_compensation_obligation=true` (< 15 tuổi) | `tort.exempted_under_blds_d599=true` | `BLDS_D586_K2_02`, `HNGD_D74_01` |
| `BLDS_D586_K2_02` | `BLDS_2015_D586_K2` | `LIABILITY` | `DERIVE` `child.own_property_used_for_deficiency=true` (< 15 tuổi, cha mẹ không đủ tài sản) | `tort.exempted_under_blds_d599=true` | `BLDS_D586_K2_01` |
| `BLDS_D586_K2_03` | `BLDS_2015_D586_K2` | `LIABILITY` | `DERIVE` `child.must_compensate_with_own_property=true` (15 ≤ tuổi < 18) | `—` | `BLDS_D586_K2_04` |
| `BLDS_D586_K2_04` | `BLDS_2015_D586_K2` | `LIABILITY` | `DERIVE` `tort.blds_parental_liability_grounds_satisfied=true`, `parent.must_compensate_deficiency=true` (15–18 tuổi không đủ tài sản) | `—` | `BLDS_D586_K2_03`, `HNGD_D74_01` |
| `BLDS_D600_01` | `BLDS_2015_D600` | `LIABILITY` | `DERIVE` `employer.must_compensate_victim=true`, `employer.has_recourse_against_employee_at_fault=true` | `—` | `BLDS_D584_K1_K2_01` |
| `BLDS_D601_K2_K3_01` | `BLDS_2015_D601_K2`, `_K3` | `LIABILITY` | `DERIVE` `tort.danger_source_possessor_must_compensate_strict_liability=true` | `victim_has_intentional_fault_entirely`, `caused_by_force_majeure`, `caused_by_necessity` | `BLDS_D601_K4_01` |
| `BLDS_D601_K4_01` | `BLDS_2015_D601_K4` | `LIABILITY` | `DERIVE` `unlawful_possessor.must_compensate_damage=true` | `—` | `BLDS_D601_K2_K3_01` |
| `BLDS_D603_K1_K2_01` | `BLDS_2015_D603_K1`, `_K2` | `LIABILITY` | `DERIVE` `animal_keeper.must_compensate_damage=true` | `third_party.entirely_at_fault_for_animal_damage=true` | `BLDS_D584_K1_K2_01` |

##### Thừa kế (10 rules, 6 Điều luật)

| Rule ID | Điều luật (`source.node_ids`) | `kind` | `then` (Effect → Predicate) | `unless` | `links` |
| --- | --- | --- | --- | --- | --- |
| `BLDS_D611_K1_01` | `BLDS_2015_D611_K1` | `DERIVATION` | `DERIVE` `inheritance.estate_opening_time_established=true` | `—` | `—` |
| `BLDS_D620_K1_01` | `BLDS_2015_D620_K1` | `DERIVATION` | `DERIVE` `heir.estate_renunciation_is_valid=true` | `heir.renunciation_aims_to_evade_property_obligations=true` | `BLDS_D644_K1_DIEM_A_01` |
| `BLDS_D621_K1_DIEM_A_01` | `BLDS_2015_D621_K1_DIEM_A`, `_K2` | `DERIVATION` | `DERIVE` `heir.disqualified_from_inheriting=true` | `decedent.knew_acts_and_still_bequeathed_in_will=true` | `BLDS_D621_K1_DIEM_B_01` |
| `BLDS_D621_K1_DIEM_B_01` | `BLDS_2015_D621_K1_DIEM_B`, `_K2` | `DERIVATION` | `DERIVE` `heir.disqualified_from_inheriting=true` | `decedent.knew_acts_and_still_bequeathed_in_will=true` | `BLDS_D621_K1_DIEM_A_01` |
| `BLDS_D621_K1_DIEM_C_D_01` | `BLDS_2015_D621_K1_DIEM_C`, `_DIEM_D`, `_K2` | `DERIVATION` | `DERIVE` `heir.disqualified_from_inheriting=true` | `decedent.knew_acts_and_still_bequeathed_in_will=true` | `BLDS_D621_K1_DIEM_A_01` |
| `BLDS_D644_K1_DIEM_A_01` | `BLDS_2015_D644_K1_DIEM_A`, `_K2` | `DERIVATION` | `DERIVE` `heir.entitled_to_two_thirds_statutory_share=true` | `heir.estate_renunciation_is_valid=true`, `heir.disqualified_from_inheriting=true` | `BLDS_D620_K1_01`, `BLDS_D621_K1_DIEM_A_01` (`EXCEPTION_REFERENCE`) |
| `BLDS_D644_K1_DIEM_B_01` | `BLDS_2015_D644_K1_DIEM_B`, `_K2` | `DERIVATION` | `DERIVE` `heir.entitled_to_two_thirds_statutory_share=true` | `heir.estate_renunciation_is_valid=true`, `heir.disqualified_from_inheriting=true` | `BLDS_D644_K1_DIEM_A_01` |
| `BLDS_D651_K1_K2_01` | `BLDS_2015_D651_K1_DIEM_A`, `_K2` | `DERIVATION` | `DERIVE` `heir.entitled_to_statutory_estate_share=true`, `heir.shares_equally_with_same_rank=true` | 4 nhánh: chết trước/cùng, bị tước quyền, từ chối nhận, bị truất quyền | `BLDS_D651_K3_01` |
| `BLDS_D651_K3_01` | `BLDS_2015_D651_K3` | `DERIVATION` | `DERIVE` `heir.entitled_to_statutory_estate_share=true` | 4 nhánh tương tự `BLDS_D651_K1_K2_01` | `BLDS_D651_K1_K2_01` |
| `BLDS_D652_01` | `BLDS_2015_D652` | `DERIVATION` | `DERIVE` `heir.entitled_to_substitute_inheritance=true` | 3 nhánh: chết trước/cùng, bị tước quyền, từ chối nhận | `BLDS_D651_K1_K2_01` |

---

### Phân tích mẫu hình thiết kế & mạng liên kết (`links`)

#### Phân tách một điều/khoản thành nhiều rule đơn trị (Rule Splitting)

- **Khoản 2 Điều 586 BLDS 2015:** Tách thành **4 rule** (`BLDS_D586_K2_01..04`) theo 2 ngưỡng tuổi (`< 15` và `15..18`) và 2 tầng nghĩa vụ (bồi thường chính vs bù phần thiếu).
- **Khoản 2 Điều 133 BLDS 2015:** Tách thành 2 nhánh tài sản đã đăng ký (`BLDS_D133_K2_01`) vs tài sản phải đăng ký nhưng chưa đăng ký (`BLDS_D133_K2_02`).
- **Khoản 2 Điều 328 BLDS 2015:** Tách thành 3 kịch bản đặt cọc (`BLDS_D328_K2_01..03`: bên đặt từ chối, bên nhận từ chối, hợp đồng được giao kết).
- **Điều 236 BLDS 2015:** Tách theo loại tài sản và thời hiệu (động sản 10 năm `BLDS_D236_01`, bất động sản 30 năm `BLDS_D236_02`).

#### Các chuỗi phụ thuộc liên rule (`links` + Predicate cầu nối)

- **Cụm HNGĐ ↔ BLDS (viện dẫn liên luật):** `HNGD_D74_01` dùng predicate cầu nối `tort.blds_parental_liability_grounds_satisfied` được suy ra từ `BLDS_D586_K2_01` và `BLDS_D586_K2_04` (`REQUIRES_STATUTORY_GROUND`).
- **Cụm Giao dịch dân sự & Vô hiệu:** `BLDS_D117_K1_01` / `K2_01` → `BLDS_D122_01` (`CONSEQUENCE_OF_VIOLATION` / `PREREQUISITE_CONDITION`) → `BLDS_D131_K1_K2_01` (hậu quả vô hiệu) và `BLDS_D133_K2_01..02` (người thứ ba ngay tình).
- **Cụm Thừa kế:** `BLDS_D620_K1_01` (`heir.estate_renunciation_is_valid`) và `BLDS_D621_K1_*` (`heir.disqualified_from_inheriting`) làm điều kiện loại trừ (`unless`) cho `BLDS_D644_K1_*`, `BLDS_D651_*` và `BLDS_D652_01`.
- **Cụm BTTH ngoài hợp đồng:** `BLDS_D584_K1_K2_01` (`tort.tortfeasor_must_compensate`) làm tiền đề (`PREREQUISITE_CONDITION`) cho `BLDS_D585_K2_01` (giảm mức bồi thường).

---

### Điểm mạnh, hạn chế & các điểm cần lưu ý

#### Điểm mạnh hiện tại

- **Tách bạch Applicability và Compliance:** Phù hợp cấu trúc quy phạm (phạm vi áp dụng + ngoại lệ + hệ quả), xử lý tốt tình huống thiếu dữ kiện nhờ Kleene K3 (`INDETERMINATE`, `EXCEPTION_INDETERMINATE` + `missing_facts`).
- **Neo chuẩn hóa vào Knowledge Graph:** Mọi rule trỏ chính xác tới `node_id` cấp Điều/Khoản/Điểm, đảm bảo trích xuất citation tuyệt đối và tái sử dụng làm phạm vi Article cho pipeline sinh QA (`V10`).
- **Kiểm định chặt chẽ trước thực thi:** `validate_rule` chặn sai kiểu toán tử/vị từ, chặn node/rule mồ côi trước khi đưa vào suy luận.

#### Hạn chế & điểm cần lưu ý kỹ thuật

- **Chưa hỗ trợ suy luận đa bước (Multi-hop / Forward Chaining) ở V1:**
  - `evaluate_rule` chỉ đánh giá **từng rule đơn lẻ** dựa trên `facts` truyền trực tiếp. Một số cặp predicate nối giữa hai rule chưa tự truyền giá trị và chưa đồng nhất tên biến (ví dụ `BLDS_D122_01` suy `transaction.is_invalid_under_d122`, trong khi `BLDS_D131_K1_K2_01` kiểm `transaction.is_invalid` và `BLDS_D133_K2_01` kiểm `prior_transaction.is_invalid`; tương tự `HNGD_D5_K2_DIEM_A_01` chưa tự ánh xạ thành `marriage.violates_prohibited_cases_d5_k2_abcd` cho `HNGD_D8_K1_01`).
- **Độ phủ văn bản & node HNGĐ trong Graph:**
  - Bộ 45 rules hiện phủ `BLDS_2015` (24 Điều) và `LUAT_HNGD_2014` (5 Điều); 4 văn bản còn lại trong corpus (`HIEN_PHAP_2013`, `ND_21_2021`, `ND_19_2019`, `NQ_02_2022`) chưa có file rule.
  - Theo ghi nhận ở `V8` và `AGENTS.md`, `LUAT_HNGD_2014` không nằm trong danh sách 5 văn bản corpus mặc định trong `AGENTS.md` (tùy snapshot Neo4j/nodes.json mà các node HNGĐ có thể tồn tại trong `rule_graph_context_all.json` hoặc báo thiếu khi chạy trên corpus thu gọn). Ngoài ra `HNGD_D74_01` vẫn ở trạng thái `PENDING_REVIEW`.
- **Hành vi `evaluator.py` khi `then` kết hợp `DERIVE` và `REQUIRE` (`BLDS_D254_K1_01`):**
  - Trong `evaluate_rule` (`backend/src/reasoning/evaluator.py`), vòng lặp `for item in rule["then"]` ghi sẵn `derived_facts[pred] = val` khi gặp `DERIVE`. Nếu cùng rule đó có item `REQUIRE` bị `VIOLATED` hoặc `INDETERMINATE`, kết quả trả về vẫn giữ `derived_facts` đã ghi thay vì xóa/tách rõ trạng thái suy diễn.
- **Chưa tích hợp vào API / Retrieval runtime:**
  - Các module trong `src/reasoning/` mới dừng ở mức thư viện và script CLI (`test_reasoning.py`, `inspect_legal_rules.py`); chưa có endpoint FastAPI hay luồng gọi tự động từ `RetrievalService` / `container.py`.

---

## Chuyển sang Prolog
