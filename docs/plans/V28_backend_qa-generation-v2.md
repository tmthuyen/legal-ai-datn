# V28 — Sinh QA thường V2 từ selected article context

> Trạng thái: **Bản contract/schema `2.1` — chờ duyệt plan & contract trước khi sửa code**. Code hiện tại mới theo bản `2.0` cũ; Phase 1–6 cần revise theo các quyết định mới, smoke cũ không còn đại diện.
> Người thực hiện: agent
> Thời gian: 2026-12-22
> Phạm vi: `backend`
> Contract: `docs/contracts/GENERATED_QA_V2.md` (schema `2.1`, prompt `qa_v2.1`)
> Nguồn context: `backend/data/processed/qa_selected_article_context.json`
> Output base: `backend/data/datasets/qa/v2/`
> Output từng lần sinh: `backend/data/datasets/qa/v2/generated_<run_name>/`

---

## 1. Mục tiêu

Sinh bộ QA thường V2 chỉ gồm `qa_type = "scenario"` từ context 107 Điều đã chọn, khắc phục nhược điểm dataset cũ chỉ có happy path:

- Mỗi call sinh **3 tình huống gốc khác nhau** nếu context đủ căn cứ.
- Mỗi tình huống gốc hướng tới:
  - tối thiểu **3 biến thể `PHAN_THUC`** khác hướng/kết luận thật sự;
  - sinh thêm `NGOAI_LE_TRONG_DIEU` / `NGOAI_LE_DIEU_KHAC` càng nhiều càng tốt nếu context có ngoại lệ;
  - các biến thể khác khả thi theo `variant_type`;
  - đúng **1 câu `KHONG_CO_CAN_CU`** dùng chung `scenario_group_id` của group.
- Phân biệt rõ:
  - `PHAN_THUC`: thay đổi dữ kiện so với base, có thể thỏa → không thỏa hoặc không thỏa → thỏa; bắt buộc kết luận/quy tắc áp dụng thay đổi.
  - `TINH_TIET_DU`: thêm chi tiết không liên quan, kết luận không đổi; answer không nhắc và không dùng chi tiết dư.
  - `NGOAI_LE_TRONG_DIEU`: ngoại lệ trong chính Điều, là phản ví dụ phản bác kết luận của quy tắc chung.
  - `NGOAI_LE_DIEU_KHAC`: ngoại lệ từ Điều khác trong context, bắt buộc `multi_hop`.
  - `THIEU_DU_KIEN`: thiếu dữ kiện, không kết luận chắc chắn hoặc chỉ kết luận có điều kiện; kiểm tra mềm `unresolved_facts` + dấu hiệu kết luận có điều kiện.
  - `KHONG_CO_CAN_CU`: không có provision nào trong context giải quyết được; trả lời đúng duy nhất câu refusal, không citation.
- Câu hỏi tự nhiên, không sao chép quá **15 token liên tiếp** từ nội dung luật, không lộ Điều/Khoản/Điểm/tên văn bản/marker.
- Answer 1-hop/multi-hop theo template; prompt dùng nhãn cố định `Nội dung quy định` và `Kết luận`; validator không bắt buộc nhãn `Nội dung quy định`.
- Citation/marker chính xác; `relevant_laws` gồm law được cite `1..k` và tối đa **2 provision nhiễu** `k+1..k+2` từ context để tránh phụ thuộc tuyệt đối vào tập căn cứ được nhắc.
- **Không drop dữ liệu**: validator chỉ gán `status` (`ok | warning | failed`) + `status_reasons`; mọi row dựng được đều giữ trong `scenario_qa.jsonl`, raw item không dựng được row giữ trong `failed_items.jsonl`.
- Sinh có checkpoint/resume theo status; lỗi/crash/hết quota chạy lại không mất dữ liệu cũ.
- Không sinh fact extraction, không sinh QA verification.

---

## 2. Quyết định đã chốt

| ID | Quyết định |
| --- | --- |
| D01 | Input duy nhất: `backend/data/processed/qa_selected_article_context.json` (`articles`). Không dùng README làm input. |
| D02 | `backend/data/datasets/qa/v2/` là folder base; mỗi lần sinh ghi vào folder con `generated_<run_name>/`, không ghi đè dataset cũ. |
| D03 | Contract: `docs/contracts/GENERATED_QA_V2.md`, nâng lên schema `2.1`, prompt version `qa_v2.1`. |
| D04 | Chỉ sinh `qa_type = "scenario"`. |
| D05 | Mỗi call sinh 3 tình huống gốc; mỗi base có `scenario_group_id` riêng; các biến thể cùng group dùng chung ID; mỗi group có đúng 1 `KHONG_CO_CAN_CU` dùng chung ID. |
| D06 | LLM chỉ xuất field tối thiểu: `question`, `answer`, `variant_type`, `reasoning_type`, `scenario_group_id`, `used_candidate_ids`, `unresolved_facts`. Không xuất `relevant_laws`; service tự map. |
| D07 | `reasoning_type`: `1_hop`, `multi_hop`, `no_basis_refusal`. `NGOAI_LE_DIEU_KHAC` bắt buộc `multi_hop`; `KHONG_CO_CAN_CU` bắt buộc `no_basis_refusal`. |
| D08 | Marker trong answer giai đoạn sinh dùng `candidate_id`; post-processor rewrite sang `citation_id` `1..k` theo thứ tự xuất hiện lần đầu. |
| D09 | `relevant_laws` do backend dựng từ `provision_context`: law được cite `1..k`, sau đó gắn thêm tối đa 2 provision nhiễu `k+1..k+2` chưa được cite từ context của Article (ưu tiên `primary`, rồi exception/reference; deterministic theo `candidate_id`; không trùng `node_id`). Context không đủ thì gắn số còn lại. |
| D10 | `citation` phải đầy đủ cấp Điểm/Khoản/Điều + tên văn bản; ưu tiên cấp sâu nhất (Điểm > Khoản > Điều). Law được cite phải xuất hiện citation đầy đủ trong answer; law nhiễu không bắt buộc xuất hiện và không được có marker trong answer. |
| D11 | `KHONG_CO_CAN_CU`: `relevant_laws` giữ lại toàn bộ provision candidate từ `provision_context`, `relevant_documents` dựng từ các law đó (không gắn law nhiễu), `used_candidate_ids = []`, answer không có `[n]`, answer đúng duy nhất: `Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này.` |
| D12 | Validator deterministic, không call LLM; phân loại hard → `failed`, soft → `warning`, pass → `ok`; **không drop row** khi không đạt. Judge là bước riêng, tùy chọn. |
| D13 | Không drop dữ liệu: row dựng được (kể cả `failed`/`warning`) nằm trong `scenario_qa.jsonl`; raw item không dựng được row nằm trong `failed_items.jsonl` append-only kèm `raw_item`, `attempt`, lý do. |
| D14 | Checkpoint/resume mặc định bật: skip Article `ok`/`warning`; chạy lại `failed`/`pending`/`running`/thiếu; không xóa dữ liệu cũ; không ghi trùng ID/câu hỏi. Row `failed` trong Article `warning` giữ nguyên để kiểm tra, không tự retry. |
| D15 | Prompt bắt buộc tối thiểu 3 `PHAN_THUC` mỗi base, không giới hạn 5 item/group + ngoại lệ càng nhiều càng tốt; validator chỉ cảnh báo (`warning`) khi thiếu mục tiêu mềm, không drop và không check semantic `PHAN_THUC` bằng keyword. `scenario_group_id` chỉ là metadata nhóm. |
| D16 | Copy cụm dài: ngưỡng **15 token liên tiếp** (bỏ ngưỡng 8 token gây false positive). |
| D17 | Prompt dùng nhãn cố định `Nội dung quy định`, đổi `Kết luận cuối cùng` → `Kết luận`; validator không validate/không bắt buộc nhãn `Nội dung quy định`. |
| D18 | `THIEU_DU_KIEN` kiểm tra mềm: cần `unresolved_facts` khác rỗng + answer có dấu hiệu kết luận có điều kiện/chưa thể kết luận; thiếu chỉ `warning`. |
| D19 | Không viết/sửa test trong task này; smoke/pilot bằng script thủ công. |
| D20 | Không commit/push. |

---

## 3. Contract V2.1 — tóm tắt nội dung đã ghi vào `docs/contracts/GENERATED_QA_V2.md`

### 3.1. Metadata contract

| Thuộc tính | Giá trị |
| --- | --- |
| Schema version | `2.1` |
| Phạm vi | Synthetic Legal QA V2 — `scenario` reasoning |
| Ngôn ngữ | `vi` |
| Nguồn | `backend/data/processed/qa_selected_article_context.json` |
| Prompt version | `qa_v2.1` |
| Output base | `backend/data/datasets/qa/v2/` |
| Output từng run | `backend/data/datasets/qa/v2/generated_<run_name>/` |

### 3.2. Output layout

```text
backend/data/datasets/qa/v2/                      # folder base
└── generated_<run_name>/                         # mỗi lần sinh một folder riêng
    ├── scenario_qa.jsonl                         # tất cả row dựng được (ok/warning/failed)
    ├── manifest.json
    ├── generation_report.json
    ├── validation_report.json                    # status row/group/Article
    ├── checkpoint.json
    ├── failed_items.jsonl                        # raw item không dựng được row + lịch sử
    ├── raw_responses/
    │   └── <article_id>.json                     # append theo attempt
    └── prompts/
        ├── system_prompt.txt
        └── user_prompt_template.txt
```

### 3.3. QA row V2.1

Trường bắt buộc:

| Field | Type | Constraint |
| --- | --- | --- |
| `id` | string | Duy nhất; `QA_SCENARIO_V2_000001` tăng dần |
| `qa_type` | string | `scenario` |
| `article_id` | string | Article trung tâm từ context |
| `category` | string | `Dân sự` hoặc `Hôn nhân - Gia đình` |
| `source` | string | `synthetic` |
| `variant_type` | enum | 8 giá trị ở §3.4 |
| `reasoning_type` | enum | `1_hop`, `multi_hop`, `no_basis_refusal` |
| `scenario_group_id` | string | Metadata nhóm; duy nhất trong Article |
| `question` | string | Tự nhiên; không lộ căn cứ; không copy quá 15 token liên tiếp |
| `answer` | string | Theo template; marker `[n]`; refusal exact nếu `KHONG_CO_CAN_CU` |
| `unresolved_facts` | array[string] | `THIEU_DU_KIEN`: khác rỗng (soft); còn lại `[]` |
| `status` | enum | `ok | warning | failed` |
| `status_reasons` | array[object] | `[]` nếu `ok`; mỗi reason `{level, code, message}` |
| `attempt` | integer | `>= 1`; lần call sinh ra row |
| `relevant_documents` | array[object] | Unique theo `document_id`; gồm document của cả law cited + law nhiễu; rỗng chỉ với `KHONG_CO_CAN_CU` |
| `relevant_laws` | array[object] | Law cited `1..k` + tối đa 2 law nhiễu `k+1..k+2`; rỗng chỉ với `KHONG_CO_CAN_CU` |
| `url` | string/null | `null` |
| `title` | string/null | `null` |
| `collected_at_utc` | string/null | `null` |
| `raw_answer` | string/null | `null` hoặc answer gốc nếu cần |

`relevant_laws` giữ đầy đủ: `citation_id`, `document_id`, `document_name`, `node_id`, `citation`, `hierarchy`, `content`.
`hierarchy` gồm đủ 7 key: `article`, `clause`, `point`, `section`, `subsection`, `part`, `chapter`.

### 3.4. Enum và semantics

| `variant_type` | Ý nghĩa | reasoning_type |
| --- | --- | --- |
| `DU_DIEU_KIEN` | Base hoặc đủ điều kiện, quy tắc áp dụng, kết luận khẳng định | `1_hop` hoặc `multi_hop` |
| `PHAN_THUC` | Thay đổi dữ kiện so với base; kết luận/quy tắc áp dụng thay đổi; có thể thỏa→không thỏa hoặc không thỏa→thỏa | `1_hop` hoặc `multi_hop` |
| `TINH_TIET_DU` | Thêm chi tiết không ảnh hưởng; kết luận không đổi; answer không nhắc chi tiết dư | `1_hop` hoặc `multi_hop` |
| `NGOAI_LE_TRONG_DIEU` | Ngoại lệ trong chính Điều; phản ví dụ phản bác kết luận của quy tắc chung | `1_hop` hoặc `multi_hop` |
| `NGOAI_LE_DIEU_KHAC` | Ngoại lệ từ Điều khác trong context; cite đủ quy tắc gốc + ngoại lệ | Bắt buộc `multi_hop` |
| `THAM_CHIEU` | Quy tắc chính dẫn chiếu provision khác; cite đủ cả hai | `1_hop` hoặc `multi_hop` |
| `THIEU_DU_KIEN` | Thiếu dữ kiện; không kết luận chắc chắn hoặc kết luận có điều kiện; ghi `unresolved_facts` | `1_hop` hoặc `multi_hop` |
| `KHONG_CO_CAN_CU` | Same-topic/hard negative nhưng không có provision phù hợp; từ chối exact, không citation | Bắt buộc `no_basis_refusal` |

### 3.5. Citation contract V2.1

1. Marker cuối trong dataset: `[n]`, `n = citation_id` của law được cite, liên tục `1..k` theo thứ tự xuất hiện lần đầu trong answer.
2. `relevant_laws` có `citation_id` liên tục `1..n`, trong đó `1..k` là law được cite và `k+1..n` (`n-k ∈ [0,2]`) là law nhiễu.
3. Law được cite phải có marker trong answer; law nhiễu không được có marker trong answer.
4. Law được cite phải xuất hiện citation đầy đủ trong answer; law nhiễu không bắt buộc xuất hiện.
5. `citation` đầy đủ cấp + số + tên văn bản, ví dụ `Điểm a Khoản 1 Điều 117 Bộ luật Dân sự 2015`.
6. Mọi law (cited + nhiễu): `node_id` phải là node tương ứng trong context; `content` copy nguyên văn; law nhiễu phải là candidate chưa cite trong context của Article.
7. Nếu answer nêu cấp Điểm thì entry `relevant_laws` phải là node Point cùng cấp; tương tự cấp Khoản/Điều.
8. Không citation gộp `[1, 2]`; nhiều căn cứ viết `[1][2]`.
9. `KHONG_CO_CAN_CU`: answer không chứa `[n]`; `relevant_laws` giữ lại toàn bộ provision candidate từ `provision_context`; `relevant_documents` dựng từ các law đó; không gắn law nhiễu.
10. `relevant_documents` unique và khớp tập document của toàn bộ `relevant_laws` (cả cited và nhiễu).

### 3.6. Question/answer contract

- Question tự nhiên, có tên chủ thể/tài sản/thời điểm; đa dạng cách mở câu.
- Không chứa `Điều`, `Khoản`, `Điểm`, tên văn bản, `[n]`.
- Không sao chép quá **15 token liên tiếp** từ `article_context.content` hoặc `provision_context.content`.
- Không hỏi kiểu “Theo quy định thì...”, “Pháp luật quy định gì...”, “Điều này quy định gì?”.
- Không nêu kết luận pháp lý trong phần dữ kiện.
- `PHAN_THUC`: question chỉ mô tả tình huống đã đổi; answer thể hiện rõ kết luận/quy tắc thay đổi.
- `TINH_TIET_DU`: chi tiết thêm vô hại; answer không ghi “tình tiết dư”.
- `THIEU_DU_KIEN`: không tự bổ sung dữ kiện thiếu; answer có dấu hiệu kết luận có điều kiện/chưa thể kết luận; `unresolved_facts` khác rỗng (soft).
- `KHONG_CO_CAN_CU`: same-topic/gần giống nhưng không thuộc phạm vi provision in context; answer đúng duy nhất `Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này.`
- Answer dùng nhãn cố định `Nội dung quy định` và `Kết luận`; validator không kiểm tra nhãn `Nội dung quy định`.

### 3.7. Validation status contract

- **Hard → `failed`**:
  - schema/type/enum/required/status consistency;
  - citation/marker/mapping, law metadata khớp context, law nhiễu hợp lệ;
  - question lộ căn cứ, trùng normalized question, copy ≥ 15 token liên tiếp, hỏi kiểu đọc lại luật;
  - variant hard: `TINH_TIET_DU` không nhắc tình tiết dư; `NGOAI_LE_*` đủ cấu trúc/citation; `THAM_CHIEU` ≥ 2 provision; `KHONG_CO_CAN_CU` refusal exact, không marker, `relevant_laws` khớp provision_context, `relevant_documents` khớp laws. `PHAN_THUC` không bị check semantic bằng keyword hardcode.
- **Soft → `warning`**:
  - group thiếu base `DU_DIEU_KIEN`;
  - base có < 3 `PHAN_THUC`;
  - group thiếu/thừa `KHONG_CO_CAN_CU`;
  - context có ngoại lệ/dẫn chiếu nhưng group thiếu biến thể `NGOAI_LE_*`/`THAM_CHIEU` tương ứng;
  - `THIEU_DU_KIEN` thiếu `unresolved_facts` khác rỗng hoặc thiếu dấu hiệu kết luận có điều kiện/chưa thể kết luận;
  - trùng mẫu mở đầu quá nhiều.
- **Không drop row**: mọi row dựng được ghi vào `scenario_qa.jsonl` với `status`/`status_reasons`.
- **Group status** (`validation_report.json`): `failed` nếu có row failed; `warning` nếu có row warning hoặc thiếu soft target; `ok` nếu tất cả ok + đủ soft target.
- **Article status** (`checkpoint.json`):
  - `ok`: call thành công, có ≥1 row, tất cả row/group `ok`;
  - `warning`: call thành công, có ≥1 row dựng được nhưng còn row/group `warning`/`failed` (giữ để kiểm tra, không auto retry);
  - `failed`: call lỗi sau retry hoặc không dựng được row nào;
  - `pending`/`running`: chưa/chưa xong.

### 3.8. Checkpoint và resume contract

- `checkpoint.json`: trạng thái theo từng `article_id` (`pending|running|ok|warning|failed`), `retry_count`, `attempt`, `raw_response_path`, `last_error`, `generated_items`, `status_counts`, `group_status`.
- `raw_responses/<article_id>.json`: raw response từng lần call (kể cả lỗi), append theo attempt.
- `failed_items.jsonl`: append-only; raw item không dựng được row + lịch sử attempt, `status = failed`, `reason_code`, `reason`, `raw_item`.
- `scenario_qa.jsonl`: tất cả row dựng được (ok/warning/failed); append + flush sau mỗi Article/batch.
- Resume:
  - bỏ qua Article `ok`/`warning`;
  - chạy lại `failed`/`pending`/`running`/thiếu;
  - không xóa row/failed_items/raw history;
  - không ghi trùng ID; không ghi trùng normalized question (giữ row cũ, ghi nhận duplicate).
- Lỗi network/quota/parse JSON: retry tối đa `--max-retries` (mặc định 3) có backoff nhẹ; hết quota/401/403 dừng an toàn, giữ checkpoint để resume; không tự sửa nội dung bằng LLM.

---

## 4. Kiến trúc code

Package hiện có (cần revise theo 2.1):

```text
backend/src/generation/qa_v2/
├── __init__.py
├── models.py            # schema QA V2.1, status, struct output LLM, manifest/checkpoint
├── context_adapter.py   # đọc context, build article/provision/supporting context (giữ)
├── prompt_builder.py    # prompt qa_v2.1: quotas, labels, refusal, 15-token
├── post_processor.py    # mapping, law nhiễu, row construction no-drop
├── validator.py         # hard/soft, status row/group/article, report
└── service.py           # orchestration, retry, checkpoint/resume theo status
```

Script CLI:

```text
backend/scripts/generate_legal_qa_v2.py
backend/scripts/validate_legal_qa_v2.py
```

Tái sử dụng:

- `backend/src/generation/llm_client.py` (`BaseLLMClient`, `create_llm_client`)
- `backend/src/generation/citation_utils.py`
- `backend/src/common/setting_config.py` (`get_settings`)
- `backend/src/common/custom_exception.py`
- `backend/src/utils/file_util.py`
- `backend/src/utils/logger.py` (`setup_logger`)

Không sửa pipeline V10 cũ; ưu tiên package `qa_v2`.

---

## 5. Phases triển khai (bản 2.1)

### Phase 0 — Docs & contract

- [x] Cập nhật `docs/contracts/GENERATED_QA_V2.md` lên schema `2.1` theo các quyết định D01–D18.
- [x] Cập nhật plan V28 theo contract `2.1` để duyệt trước khi sửa code.
- [ ] Người dùng duyệt contract `2.1` + plan V28. **Chưa sửa code khi chưa duyệt.**
- [x] `docs/plans/PLAN_INDEX.md` đã có V28 (next index 29); cập nhật lại mô tả V28 nếu cần sau khi duyệt.
- [x] Ghi rõ contract V2 dùng khi build lại dataset, không nhầm `FORMAT_GENARATED_QA.md` cũ.

### Phase 1 — Models & context adapter

- [ ] Cập nhật `QAItemV2` thêm `status`, `status_reasons` (list `StatusReason`), `attempt`.
- [ ] Thêm enum/status: `ItemStatus = ok|warning|failed`, `ArticleStatus = pending|running|ok|warning|failed`, `StatusReasonLevel = warning|failed`.
- [ ] Cập nhật checkpoint model: `status`, `attempt`, `status_counts`, `group_status`; bỏ `done`.
- [ ] Giữ nguyên `ContextAdapter`: load `articles`, flatten dedupe `primary.nodes` + `exception_context[].nodes` + `reference_context[].nodes`; chỉ `Article/Clause/Point`; `provision_context`, `supporting_context`.
- [x] Không dùng `rule_graph_context_all.json`.

### Phase 2 — Prompt builder

- [ ] Cập nhật `PROMPT_VERSION = "qa_v2.1"`; `SYSTEM_PROMPT` + `USER_PROMPT_TEMPLATE` theo contract 2.1.
- [ ] Prompt nêu rõ:
  - mỗi call 3 tình huống gốc;
  - mỗi base tối thiểu 3 `PHAN_THUC` khác hướng/kết luận; ngoại lệ càng nhiều càng tốt nếu context có;
  - mỗi group đúng 1 `KHONG_CO_CAN_CU` dùng chung `scenario_group_id`;
  - answer dùng nhãn `Nội dung quy định` + `Kết luận` (không `Kết luận cuối cùng`);
  - refusal exact `Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này.`;
  - `THIEU_DU_KIEN` cần `unresolved_facts` + dấu hiệu kết luận có điều kiện/chưa thể kết luận;
  - không copy quá 15 token liên tiếp từ nội dung luật.
- [ ] Cập nhật few-shot mẫu cho đủ nhãn mới, refusal exact, nhiều `PHAN_THUC`/ngoại lệ nếu còn dùng few-shot; kiểm tra encoding UTF-8.
- [ ] Output JSON schema tối thiểu giữ nguyên; không yêu cầu LLM sinh `relevant_laws`; ghi chú backend tự gắn tối đa 2 law nhiễu.

### Phase 3 — Post-processor & mapping

- [ ] Không drop row dựng được:
  - raw item sai schema/field ngoài strict không dựng được → `failed_items.jsonl` (`status=failed`, `attempt`, `raw_item`, reason);
  - item dựng được nhưng lỗi citation/variant/validator → vẫn tạo row với `status=failed` + `status_reasons`.
- [ ] `PHAN_THUC`/`TINH_TIET_DU`/`NGOAI_LE_*`: bỏ điều kiện bắt buộc base để dựng/drop row; base/group target chuyển sang soft warning; không check semantic `PHAN_THUC` bằng keyword hardcode.
- [ ] `KHONG_CO_CAN_CU`: `used_candidate_ids=[]`, không marker, `reasoning_type=no_basis_refusal`, answer exact refusal; `relevant_laws` giữ lại provision_context, `relevant_documents` khớp laws; không gắn law nhiễu.
- [ ] Mapping marker:
  - extract candidate IDs trong answer;
  - đối chiếu `used_candidate_ids` = đúng tập marker (lệch → row failed, vẫn giữ);
  - rewrite candidate_id → citation_id `1..k` theo thứ tự xuất hiện lần đầu;
  - dựng `relevant_laws` cited từ context candidate map;
  - gắn thêm tối đa 2 law nhiễu `k+1..k+2` deterministic từ candidate chưa cite (ưu tiên primary, rồi exception/reference; không trùng `node_id`);
  - dựng `relevant_documents` unique từ toàn bộ laws (cited + nhiễu).
- [ ] `attempt` lấy từ service; gán `status/status_reasons` sau validator; đảm bảo row `failed` vẫn đủ field schema.

### Phase 4 — Validator deterministic

- [ ] Validate schema 2.1: `status`, `status_reasons`, `attempt`; `id` unique; `qa_type=scenario`.
- [ ] Validate citation/marker:
  - marker `[n]` chỉ dạng đơn; tập marker = cited ids `1..k` liên tục theo thứ tự xuất hiện;
  - `relevant_laws` citation_id liên tục `1..n`; `k+1..n` là law nhiễu (0–2 law), không marker;
  - law cited: full citation, node/content/hierarchy/doc khớp context, marker đúng cấp;
  - law nhiễu: metadata khớp context, là candidate chưa cite trong context Article, không marker, không bắt xuất hiện trong answer;
  - `relevant_documents` unique = tập document của toàn bộ laws; `KHONG_CO_CAN_CU` giữ laws từ provision_context và docs khớp laws.
- [ ] Validate variant hard/soft:
  - `DU_DIEU_KIEN`: có citation, answer có kết luận;
  - `PHAN_THUC`: chỉ kiểm tra phần chung; không check semantic thay đổi kết luận bằng keyword hardcode; group/base chỉ soft;
  - `TINH_TIET_DU`: answer không nhắc “tình tiết dư”; không dùng chi tiết dư làm căn cứ; kết luận không đổi (so sánh mềm/LLM judge riêng nếu bật);
  - `NGOAI_LE_*`: hard structural/citation; `NGOAI_LE_DIEU_KHAC` bắt buộc `multi_hop`, cite ≥2 provision;
  - `THAM_CHIEU`: cite ≥2 provision;
  - `THIEU_DU_KIEN`: soft `unresolved_facts` khác rỗng + dấu hiệu kết luận có điều kiện/chưa thể kết luận; thiếu → warning, không drop;
  - `KHONG_CO_CAN_CU`: exact refusal, không marker, `relevant_laws` khớp provision_context, `relevant_documents` khớp laws, `no_basis_refusal`.
- [ ] Validate question:
  - hard: regex `Điều/Khoản/Điểm`, tên văn bản, `[n]`; trùng normalized question; copy ≥ **15 token liên tiếp** (bỏ ngưỡng 8); hỏi kiểu đọc lại luật;
  - soft: trùng mẫu mở đầu quá nhiều.
- [ ] Validate group/soft targets:
  - group có base `DU_DIEU_KIEN`;
  - mỗi base ≥ 3 `PHAN_THUC`;
  - mỗi group đúng 1 `KHONG_CO_CAN_CU`;
  - context có exception/reference thì có biến thể `NGOAI_LE_*`/`THAM_CHIEU` tương ứng.
- [ ] Gán `status` row/group/Article theo §10.6 contract; không drop row.
- [ ] Không validate nhãn `Nội dung quy định`/`Kết luận`.
- [ ] Xuất `validation_report.json`: counts `ok/warning/failed`; status từng row, group, Article; reasons; by variant/reasoning/article; coverage gaps.

### Phase 5 — Checkpoint/resume & service

- [ ] Load/save `checkpoint.json` atomic với status mới (`pending/running/ok/warning/failed`).
- [ ] Với mỗi Article:
  - resume: skip `ok`/`warning`; chạy lại `failed`/`pending`/`running`/thiếu;
  - gọi LLM sinh 1 batch (3 base + variants + refusal);
  - lưu raw response append theo `attempt`;
  - post-process từng item; item không dựng được row → append `failed_items.jsonl`; item dựng được → append `scenario_qa.jsonl` kể cả warning/failed; flush;
  - validator gán status; cập nhật checkpoint `status`, `status_counts`, `group_status`, `attempt`;
  - article `warning` giữ row failed bên trong, không tự retry; article `failed` retry và giữ lịch sử cũ.
- [ ] Chống trùng: ID tăng dần không tái sử dụng; normalized question đã tồn tại thì giữ row cũ, không append trùng, ghi nhận duplicate.
- [ ] Retry network/quota/parse JSON: tối đa `--max-retries` (mặc định 3), backoff nhẹ; quota/401/403 dừng an toàn giữ checkpoint.
- [ ] `manifest.json`: schema 2.1, prompt qa_v2.1, counts `by_status`, resume `skipped_ok/skipped_warning/processed/failed_articles`.
- [ ] `generation_report.json`: counts Article/row theo status; raw item fail; soft target stats; law nhiễu 0/1/2; thời gian; danh sách Article lỗi/warning.

### Phase 6 — CLI

`backend/scripts/generate_legal_qa_v2.py`:

```powershell
# Smoke 1 Article, không judge
.\.venv\Scripts\python.exe scripts\generate_legal_qa_v2.py `
  --context-file data/processed/qa_selected_article_context.json `
  --article-ids BLDS_2015_D122 `
  --output-dir data/datasets/qa/v2/generated_smoke_21

# Pilot 5 Article
.\.venv\Scripts\python.exe scripts\generate_legal_qa_v2.py `
  --context-file data/processed/qa_selected_article_context.json `
  --pilot-articles 5 `
  --output-dir data/datasets/qa/v2/generated_pilot

# Full 107 Article, resume mặc định
.\.venv\Scripts\python.exe scripts\generate_legal_qa_v2.py `
  --context-file data/processed/qa_selected_article_context.json `
  --all `
  --output-dir data/datasets/qa/v2/generated_full `
  --resume
```

Flags:

- `--context-file`
- `--output-dir`
- `--article-ids` / `--pilot-articles N` / `--all`
- `--resume` (mặc định bật; có `--no-resume` nếu muốn chạy lại từ đầu nhưng vẫn không xóa output cũ nếu không xác nhận)
- `--max-retries`
- `--no-judge` / `--judge` (judge tùy chọn chạy sau validator; không phải điều kiện để sinh)
- `--dry-run` để xem danh sách Article/candidate.

`backend/scripts/validate_legal_qa_v2.py`:

```powershell
.\.venv\Scripts\python.exe scripts\validate_legal_qa_v2.py `
  --input data/datasets/qa/v2/generated_full `
  --report data/datasets/qa/v2/generated_full/validation_report.json
```

### Phase 7 — Chạy & kiểm tra thủ công

- [ ] Chạy lại smoke 1 Article `BLDS_2015_D122` sau khi sửa code 2.1; kiểm tra:
  - không drop row thiếu base/thiếu biến thể; có `status` ok/warning/failed;
  - `KHONG_CO_CAN_CU` đúng 1 câu refusal exact/group, đúng exact sentence;
  - `relevant_laws` có law cited + tối đa 2 law nhiễu, law nhiễu không marker;
  - `THIEU_DU_KIEN` chỉ warning nếu thiếu unresolved_facts/dấu hiệu điều kiện;
  - copy 15 token không còn false positive với cụm “một giao dịch dân sự bằng văn bản”.
- [ ] Chạy validate deterministic; xem `validation_report.json` có status row/group/Article.
- [ ] Kiểm tra resume lần 2: skip Article `ok`/`warning`; Article `failed`/`pending` được chạy lại; không mất row/failed_items/raw history; không trùng ID/câu hỏi.
- [ ] Chạy pilot 5 Article đa dạng (có rules, không rules, có reference, có exception).
- [ ] Nếu đạt, chạy full 107 Article; resume nếu crash/hết quota.
- [ ] Cập nhật kết quả thực tế vào plan V28.
- [ ] Không chạy pytest/không sửa test; không commit/push.

---

## 6. Not Doing

- Không sinh fact extraction.
- Không sinh QA verification.
- Không sửa dataset QA cũ.
- Không dùng `rule_graph_context_all.json` stale làm input.
- Không viết/sửa test.
- Không tự commit/push.

---

## 7. Acceptance criteria (bản 2.1)

- Contract `docs/contracts/GENERATED_QA_V2.md` đã cập nhật schema `2.1`, prompt `qa_v2.1`; plan V28 khớp contract.
- `PLAN_INDEX.md` có V28, next index = 29.
- Script smoke chạy được, sinh `scenario_qa.jsonl` đúng schema 2.1; **không drop row** dựng được kể cả `warning`/`failed`.
- Row có `status` + `status_reasons` + `attempt`; row `failed` vẫn nằm trong `scenario_qa.jsonl`; raw item không dựng được row nằm trong `failed_items.jsonl`.
- `relevant_laws` có law cited `1..k` + tối đa 2 law nhiễu `k+1..k+2` (nếu context đủ candidate chưa cite); law nhiễu không marker; `relevant_documents` đủ document cả hai; `KHONG_CO_CAN_CU` giữ lại toàn bộ provision candidate từ context và `relevant_documents` khớp laws.
- `KHONG_CO_CAN_CU` trả lời đúng duy nhất `Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này.`; mỗi group có đúng 1 câu dùng chung `scenario_group_id`.
- Prompt bắt buộc tối thiểu 3 `PHAN_THUC` mỗi base, không giới hạn 5 item/group + ngoại lệ càng nhiều càng tốt; validator chỉ warning khi thiếu mục tiêu mềm, không drop và không check semantic bằng keyword.
- Question không lộ Điều/Khoản/Điểm/tên văn bản/[n]; không copy quá 15 token liên tiếp từ nội dung luật.
- Validator deterministic tách bạch LLM judge; hard → failed, soft → warning, pass → ok; `validation_report.json` có status row/group/Article.
- Resume: skip `ok`/`warning`; chạy lại `failed`/`pending`/`running`/thiếu; không mất dữ liệu cũ, không ghi trùng ID/câu hỏi.
- Không chạy/sửa test; không commit/push.

## 8. Lịch sử kết quả thực tế

### Bản 2.0 cũ (trước khi chốt contract 2.1)

- Đã tạo package `backend/src/generation/qa_v2/` gồm `models.py`, `context_adapter.py`, `prompt_builder.py`, `post_processor.py`, `validator.py`, `service.py`, `__init__.py`.
- Đã tạo CLI `backend/scripts/generate_legal_qa_v2.py` và `backend/scripts/validate_legal_qa_v2.py`; output mặc định `backend/data/datasets/qa/v2/generated_qa_v2`.
- Smoke cũ 1 Article `BLDS_2015_D122` tại `backend/data/datasets/qa/v2/generated_smoke/`: 4/8 item qua validator, 4 item lỗi bị ghi `failed_items.jsonl` (2 item thiếu base `DU_DIEU_KIEN` trong nhóm, 2 item câu hỏi trùng cụm dài 8 token); `scenario_qa.jsonl` chỉ có 4 row hợp lệ. **Kết quả này theo bản 2.0, không còn đại diện cho spec 2.1.**
- Resume cũ bỏ qua Article `done`, chạy lại `failed`; chưa có status `ok/warning/failed` theo row/group/Article.
- Chưa chạy pilot 5 Article và full 107 Article; chưa commit/push; chưa viết/sửa/chạy test suite.

### Bản 2.1

- Chưa sửa code; chờ duyệt contract/plan. Sau khi duyệt sẽ thực hiện Phase 1–7 và ghi kết quả smoke/pilot/full vào đây.
