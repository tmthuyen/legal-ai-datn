# GENERATED_QA_V2 — Legal QA Dataset Contract V2

| Thuộc tính | Giá trị |
| --- | --- |
| Project | `legalai` |
| Phạm vi | Synthetic Legal QA V2 — `scenario` reasoning |
| Schema version | `2.1` |
| Ngôn ngữ | `vi` |
| Prompt version | `qa_v2.1` |
| Nguồn context | `backend/data/processed/qa_selected_article_context.json` |
| Output base | `backend/data/datasets/qa/v2/` |
| Output từng run | `backend/data/datasets/qa/v2/generated_<run_name>/` |
| Plan liên quan | `docs/plans/V28_backend_qa-generation-v2.md` |

Tài liệu này là contract chuẩn để sinh và build lại dataset QA thường V2. Contract cũ `FORMAT_GENARATED_QA.md` vẫn giữ cho dataset V1/V3; khi build dataset mới theo V2 phải dùng contract này.

---

## 1. Mục tiêu và phạm vi

- Chỉ sinh `qa_type = "scenario"`.
- Không sinh fact extraction, không sinh QA verification.
- Mỗi lần gọi LLM cho một Điều phải sinh **3 tình huống gốc khác nhau** nếu context đủ căn cứ.
- Mỗi tình huống gốc hướng tới tối thiểu **3 biến thể `PHAN_THUC`** và sinh thêm ngoại lệ càng nhiều càng tốt nếu context có; các biến thể khác sinh tối đa khả thi theo `variant_type`.
- Mỗi nhóm tình huống gốc có **1 câu `KHONG_CO_CAN_CU`** dùng chung `scenario_group_id`.
- Câu hỏi phải tự nhiên, không sao chép câu chữ luật, không nhắc Điều/Khoản/Điểm/tên văn bản/marker `[n]`.
- Answer theo cấu trúc 1-hop/multi-hop/refusal; citation chính xác; nhãn nội dung dùng cố định `Nội dung quy định`, kết luận dùng `Kết luận`.
- `relevant_laws` gồm các provision được cite `1..k` và gắn thêm tối đa 2 provision nhiễu từ context của Article (`k+1`, `k+2`) để tránh phụ thuộc tuyệt đối vào đúng tập căn cứ được nhắc.
- Không bắt LLM sinh lại `relevant_laws`; backend tự map từ `candidate_id` và tự gắn provision nhiễu.
- **Không drop dữ liệu**: validator không xóa row; mọi row dựng được đều được lưu với `status` (`ok | warning | failed`) và `status_reasons`. Raw item không dựng được row lưu ở `failed_items.jsonl`.
- Sinh có checkpoint/resume theo status; không crash toàn bộ run khi một call/item lỗi.

### MUST / SHOULD / MAY

- **MUST**: điều kiện cứng. Vi phạm bị gán `status = failed` (vẫn lưu để kiểm tra lại, không drop).
- **SHOULD**: mục tiêu mềm của prompt/validator. Không đạt bị gán `warning` nhưng row vẫn hợp lệ và được giữ trong dataset.
- **MAY**: được phép, không bắt buộc.

---

## 2. Input context

File mặc định:

```text
backend/data/processed/qa_selected_article_context.json
```

Cấu trúc:

```json
{
  "generated_at": "...",
  "sources": {...},
  "stats": {...},
  "articles": [
    {
      "article_id": "...",
      "node_id": "...",
      "citation": "...",
      "content": "...",
      "meta": {...},
      "document_id": "...",
      "document_name": "...",
      "article_number": 122,
      "display": "Điều 122",
      "topic": "...",
      "description": "...",
      "primary": {
        "tree": [],
        "nodes": []
      },
      "exception_context": [],
      "reference_context": [],
      "related_rules": []
    }
  ]
}
```

Quy tắc dựng candidate provisions:

1. Flatten và dedupe theo `node_id` từ:
   - `primary.nodes`
   - `exception_context[].nodes`
   - `reference_context[].nodes`
2. Chỉ giữ node loại `Article`, `Clause`, `Point`.
3. Gán `candidate_id` tuần tự trong phạm vi một Article.
4. Mỗi candidate gồm:
   - `candidate_id`
   - `node_id`
   - `document_id`
   - `document_name`
   - `citation`
   - `level`: `article | clause | point`
   - `hierarchy`
   - `content`
5. `supporting_context` tóm tắt `exception_context` và `reference_context`: role, relation, node đích, citation, content, rule liên quan nếu có.
6. Không dùng `rule_graph_context_all.json` làm input chính.

---

## 3. Output layout

```text
backend/data/datasets/qa/v2/                      # folder base
└── generated_<run_name>/                         # mỗi lần sinh một folder riêng
    ├── scenario_qa.jsonl
    ├── manifest.json
    ├── generation_report.json
    ├── validation_report.json                     # nếu chạy validator
    ├── checkpoint.json
    ├── failed_items.jsonl
    ├── raw_responses/
    │   └── <article_id>.json
    └── prompts/
        ├── system_prompt.txt
        └── user_prompt_template.txt
```

Quy ước:

- `qa/v2/` là folder base, không ghi trực tiếp file dataset vào đây.
- Mỗi lần sinh dùng một folder con `generated_<run_name>/`.
- Không ghi đè dataset cũ.
- `scenario_qa.jsonl`: UTF-8, mỗi dòng là một JSON object hợp lệ, không markdown fence, không dòng chú thích. Chứa **tất cả row dựng được**, kể cả row `warning`/`failed`; không drop row khi validator không đạt. Phân biệt bằng `status` + `status_reasons`.
- `failed_items.jsonl`: append-only; lưu raw item không thể dựng thành row (schema/post-process) kèm lý do, `status = failed`, `attempt` và lịch sử các lần retry; không xóa khi resume.
- `raw_responses/<article_id>.json`: giữ raw response của từng lần call (kể cả lỗi), append theo attempt.
- `validation_report.json`: chứa status từng row, status từng group `scenario_group_id`, status từng Article và danh sách lý do `warning/failed`.

---

## 4. Enum và semantics

### 4.1. `variant_type`

| Giá trị | Ý nghĩa | reasoning_type |
| --- | --- | --- |
| `DU_DIEU_KIEN` | Tình huống gốc hoặc tình huống đủ dữ kiện, thỏa điều kiện, quy tắc được áp dụng, kết luận khẳng định | `1_hop` hoặc `multi_hop` |
| `PHAN_THUC` | Thay đổi dữ kiện/điều kiện so với base cùng `scenario_group_id`; có thể thỏa → không thỏa hoặc không thỏa → thỏa; bắt buộc kết luận hoặc quy tắc áp dụng thay đổi | `1_hop` hoặc `multi_hop` |
| `TINH_TIET_DU` | Thêm chi tiết không liên quan vào base; kết luận và provision áp dụng không đổi; answer không nhắc và không dùng chi tiết dư | `1_hop` hoặc `multi_hop` |
| `NGOAI_LE_TRONG_DIEU` | Ngoại lệ nằm trong chính Điều; là phản ví dụ phản bác kết luận của quy tắc chung | `1_hop` hoặc `multi_hop` |
| `NGOAI_LE_DIEU_KHAC` | Ngoại lệ nằm ở Điều khác trong `exception_context`/`reference_context`; cite đủ quy tắc gốc và ngoại lệ | Bắt buộc `multi_hop` |
| `THAM_CHIEU` | Quy tắc chính dẫn chiếu sang provision khác; cite đủ cả hai | `1_hop` hoặc `multi_hop` |
| `THIEU_DU_KIEN` | Thiếu dữ kiện cần thiết; không kết luận chắc chắn hoặc chỉ kết luận có điều kiện; ghi rõ `unresolved_facts` | `1_hop` hoặc `multi_hop` |
| `KHONG_CO_CAN_CU` | Tình huống cùng chủ đề/gần giống nhưng không có provision nào trong context giải quyết được; từ chối trả lời, không citation | Bắt buộc `no_basis_refusal` |

### 4.2. `reasoning_type`

| Giá trị | Ý nghĩa |
| --- | --- |
| `1_hop` | Chỉ cần một bước suy luận chính |
| `multi_hop` | Cần từ hai bước trở lên; bước sau dùng kết luận trung gian hoặc dữ kiện còn lại của bước trước |
| `no_basis_refusal` | Từ chối kết luận vì không đủ căn cứ pháp lý; chỉ dùng cho `KHONG_CO_CAN_CU` |

### 4.3. Quy tắc theo variant (hard vs soft)

- **Hard (vi phạm → `failed`, vẫn lưu row)**:
  - `PHAN_THUC`: prompt yêu cầu answer thể hiện kết luận hoặc quy tắc áp dụng thay đổi so với dữ kiện ban đầu; validator không kiểm tra semantic bằng từ khóa hardcode. Việc có base `DU_DIEU_KIEN` trong cùng `scenario_group_id` là mục tiêu mềm, không phải điều kiện drop.
  - `TINH_TIET_DU`: answer không được nhắc “tình tiết dư” và không dùng chi tiết dư làm căn cứ; cùng `scenario_group_id` với base là mục tiêu mềm.
  - `NGOAI_LE_*` phải thể hiện quy tắc gốc dẫn tới kết luận A, tình tiết ngoại lệ phản bác A, kết luận sau ngoại lệ; cite đủ quy tắc gốc và provision ngoại lệ.
  - `NGOAI_LE_DIEU_KHAC` bắt buộc `multi_hop` và cite đủ ít nhất 2 provision.
  - `THAM_CHIEU` phải cite đủ quy tắc chính và provision được dẫn chiếu.
  - `KHONG_CO_CAN_CU`: `used_candidate_ids = []`; answer không có marker `[n]`; `relevant_laws` giữ lại toàn bộ provision candidate từ `provision_context` đã cung cấp cho LLM; `relevant_documents` dựng từ các law đó; không gắn law nhiễu; answer phải là đúng duy nhất câu refusal ở §7.3.
- **Soft (không đạt → `warning`, row vẫn giữ)**:
  - `THIEU_DU_KIEN`: bắt buộc `unresolved_facts` khác rỗng và answer có dấu hiệu kết luận có điều kiện/chưa thể kết luận (`nếu`, `chưa thể kết luận`, `cần bổ sung`…). Thiếu một trong hai chỉ gắn `warning`, không drop row.
  - Group có base `DU_DIEU_KIEN`; prompt yêu cầu tối thiểu 3 `PHAN_THUC` mỗi base; mỗi group có 1 `KHONG_CO_CAN_CU`; nếu context có ngoại lệ/dẫn chiếu thì hướng tới có biến thể `NGOAI_LE_*`/`THAM_CHIEU` tương ứng. Thiếu mục tiêu mềm chỉ gắn `warning`, không drop row.
- Validator **không** kiểm tra/bắt buộc nhãn `Nội dung quy định` trong answer; prompt dùng nhãn này để thống nhất văn phong.
- `scenario_group_id` chỉ là metadata nhóm; validator không drop group/row khi thiếu base hoặc thiếu loại biến thể.

---

## 5. LLM output schema

LLM chỉ được yêu cầu trả JSON theo schema tối thiểu này, không yêu cầu sinh `relevant_laws` hay meta suy luận khác.

```json
{
  "items": [
    {
      "question": "string",
      "answer": "string",
      "variant_type": "DU_DIEU_KIEN | PHAN_THUC | TINH_TIET_DU | NGOAI_LE_TRONG_DIEU | NGOAI_LE_DIEU_KHAC | THAM_CHIEU | THIEU_DU_KIEN | KHONG_CO_CAN_CU",
      "reasoning_type": "1_hop | multi_hop | no_basis_refusal",
      "scenario_group_id": "string",
      "used_candidate_ids": [1],
      "unresolved_facts": ["string"]
    }
  ]
}
```

Quy tắc schema LLM output:

- `question`: string, không rỗng.
- `answer`: string, không rỗng, theo template 1-hop/multi-hop/refusal.
- `variant_type`: đúng enum §4.1.
- `reasoning_type`: đúng enum §4.2.
- `scenario_group_id`: duy nhất theo tình huống gốc trong một batch; biến thể cùng base dùng chung.
- `used_candidate_ids`: mảng integer, đúng tập `candidate_id` xuất hiện dưới dạng marker trong answer; với `KHONG_CO_CAN_CU` phải là `[]`.
- `unresolved_facts`: mảng string; với `THIEU_DU_KIEN` cần khác rỗng theo mục tiêu mềm (thiếu chỉ gắn `warning`, không drop row); còn lại `[]`.
- Không chấp nhận thêm field ngoài schema ở bước parse LLM response (có thể ignore hoặc coi là lỗi tùy cấu hình strict; mặc định strict).

---

## 6. Final QA row schema V2

Mỗi dòng `scenario_qa.jsonl` phải đúng schema sau:

```json
{
  "id": "QA_SCENARIO_V2_000001",
  "qa_type": "scenario",
  "article_id": "BLDS_2015_D122",
  "category": "Dân sự",
  "source": "synthetic",
  "variant_type": "DU_DIEU_KIEN",
  "reasoning_type": "1_hop",
  "scenario_group_id": "g1",
  "question": "string",
  "answer": "string",
  "unresolved_facts": [],
  "status": "ok",
  "status_reasons": [],
  "attempt": 1,
  "relevant_documents": [
    {
      "document_id": "BLDS_2015",
      "document_name": "Bộ luật Dân sự 2015"
    }
  ],
  "relevant_laws": [
    {
      "citation_id": 1,
      "document_id": "BLDS_2015",
      "document_name": "Bộ luật Dân sự 2015",
      "node_id": "BLDS_2015_D117_K1_DIEM_A",
      "citation": "Điểm a Khoản 1 Điều 117 Bộ luật Dân sự 2015",
      "hierarchy": {
        "article": "117",
        "clause": "1",
        "point": "a",
        "section": null,
        "subsection": null,
        "part": null,
        "chapter": null
      },
      "content": "..."
    }
  ],
  "url": null,
  "title": null,
  "collected_at_utc": null,
  "raw_answer": null
}
```

### 6.1. Field constraints

| Field | Type | Required | Constraint |
| --- | --- | --- | --- |
| `id` | string | Yes | Duy nhất toàn dataset; `QA_SCENARIO_V2_000001` tăng dần |
| `qa_type` | string enum | Yes | `scenario` |
| `article_id` | string | Yes | Article trung tâm từ context |
| `category` | string | Yes | `Dân sự` hoặc `Hôn nhân - Gia đình` theo document/category |
| `source` | string | Yes | `synthetic` |
| `variant_type` | string enum | Yes | §4.1 |
| `reasoning_type` | string enum | Yes | §4.2 |
| `scenario_group_id` | string | Yes | Duy nhất trong phạm vi Article; biến thể cùng base dùng chung |
| `question` | string | Yes | Không rỗng; tự nhiên; không lộ căn cứ; không copy câu chữ luật quá ngưỡng 15 token liên tiếp |
| `answer` | string | Yes | Không rỗng; đúng template; marker `[n]` nếu có căn cứ; refusal exact với `KHONG_CO_CAN_CU` |
| `unresolved_facts` | array[string] | Yes | `THIEU_DU_KIEN`: khác rỗng (soft, thiếu → `warning`); còn lại `[]` |
| `status` | string enum | Yes | `ok | warning | failed`; xem §10.6 |
| `status_reasons` | array[StatusReason] | Yes | `[]` nếu `ok`; mỗi phần tử `{level, code, message}` với `level ∈ {warning, failed}` |
| `attempt` | integer | Yes | `>= 1`; lần call sinh ra row |
| `relevant_documents` | array[RelevantDocument] | Yes | Unique theo `document_id`; rỗng chỉ với `KHONG_CO_CAN_CU`; gồm document của cả law được cite và law nhiễu |
| `relevant_laws` | array[RelevantLaw] | Yes | Provision được cite `1..k` + tối đa 2 provision nhiễu `k+1..k+2`; rỗng chỉ với `KHONG_CO_CAN_CU` |
| `url` | string/null | No | `null` |
| `title` | string/null | No | `null` |
| `collected_at_utc` | string/null | No | `null` |
| `raw_answer` | string/null | No | `null` hoặc answer gốc nếu cần lưu |

### 6.2. `RelevantLaw`

```json
{
  "citation_id": 1,
  "document_id": "BLDS_2015",
  "document_name": "Bộ luật Dân sự 2015",
  "node_id": "BLDS_2015_D117_K1_DIEM_A",
  "citation": "Điểm a Khoản 1 Điều 117 Bộ luật Dân sự 2015",
  "hierarchy": {
    "article": "117",
    "clause": "1",
    "point": "a",
    "section": null,
    "subsection": null,
    "part": null,
    "chapter": null
  },
  "content": "..."
}
```

- `citation_id` với law được cite: liên tục `1..k` theo thứ tự xuất hiện lần đầu trong answer sau post-processing.
- `citation_id` với law nhiễu: tiếp tục `k+1..k+2`, **không** xuất hiện dưới dạng marker `[n]` trong answer.
- Backend gắn thêm **tối đa 2 provision nhiễu** (ưu tiên đủ 2 nếu context còn candidate chưa cite) từ chính context của Article:
  - chọn deterministic theo thứ tự `candidate_id`: ưu tiên `primary` chưa được cite, sau đó đến `exception_context`/`reference_context`; không trùng `node_id` với law đã cite hoặc với nhau;
  - nếu context không đủ 2 candidate chưa cite thì gắn số lượng còn lại (0–1).
- `KHONG_CO_CAN_CU` không gắn law nhiễu: `relevant_laws` giữ lại toàn bộ provision candidate từ `provision_context` đã cung cấp; `relevant_documents` dựng từ các law đó.
- `node_id`, `citation`, `hierarchy`, `content`, `document_id`, `document_name`: lấy từ context, không tự bịa (áp dụng cho cả law được cite và law nhiễu).
- `content`: nguyên văn từ context, không rút gọn theo phần paraphrase.
- `hierarchy`: đủ 7 key `article`, `clause`, `point`, `section`, `subsection`, `part`, `chapter`; giá trị string hoặc `null`.

### 6.3. `RelevantDocument`

```json
{
  "document_id": "BLDS_2015",
  "document_name": "Bộ luật Dân sự 2015"
}
```

Tập `document_id` trong `relevant_documents` phải bằng đúng tập document của `relevant_laws` (bao gồm cả law được cite và law nhiễu).

`StatusReason` trong `status_reasons`:

```json
{
  "level": "warning",
  "code": "GROUP_PHAN_THUC_LT_3",
  "message": "Group g2 chỉ có 2 biến thể PHAN_THUC, dưới mục tiêu tối thiểu 3."
}
```

- `level`: `warning | failed`.
- `code`: mã lỗi/cảnh báo ổn định do validator sinh.
- `message`: mô tả ngắn, dùng tiếng Việt.
- Row `ok`: `status_reasons = []`.
- Row `warning`/`failed`: `status_reasons` khác rỗng, chứa ít nhất một reason tương ứng.

---

## 7. Answer template

### 7.1. `1_hop`

```text
Căn cứ: {đầy đủ Điểm/Khoản/Điều + tên văn bản} [{n}].

Nội dung quy định: {nêu gọn điều kiện/nội dung của provision}.

Đối chiếu: {ánh xạ dữ kiện với provision; nêu rõ đáp ứng, không đáp ứng hoặc thiếu dữ kiện}.

Kết luận: {chốt đáp án hoặc trạng thái chưa đủ căn cứ} [{n}].
```

### 7.2. `multi_hop`

Diễn đạt bằng đoạn văn tự nhiên, không dùng nhãn `Bước 1`, `Bước 2`, không dùng mũi tên hay tiêu đề máy móc. Bước sau phải dùng kết luận trung gian của bước trước.

```text
Theo quy định tại {đầy đủ Điểm/Khoản/Điều X + tên văn bản} [{n1}], {nêu gọn điều kiện/nội dung của X}. Đối chiếu với tình huống, {lập luận ngắn} nên {kết luận trung gian} [{n1}].

Từ đó, {đầy đủ Điểm/Khoản/Điều Y + tên văn bản} [{n2}] quy định {nêu gọn điều kiện/ngoại lệ của Y}. {đối chiếu kết luận trung gian + dữ kiện còn lại với Y; kiểm tra điều kiện/ngoại lệ/thiếu dữ kiện} [{n2}].

Kết luận: {chốt đáp án hoặc trạng thái chưa đủ căn cứ; có thể nhắc lại các marker đã dùng như [{n1}][{n2}]}.
```

Validator **không** kiểm tra sự hiện diện của nhãn `Nội dung quy định`; validator chỉ kiểm tra nội dung/citation/theo quy tắc hard/soft. Prompt dùng nhãn cố định `Nội dung quy định` và `Kết luận` (không dùng `Kết luận cuối cùng`).

### 7.3. Quy tắc riêng theo variant

- `NGOAI_LE_TRONG_DIEU`, `NGOAI_LE_DIEU_KHAC`: answer phải nêu quy tắc chung sẽ dẫn tới kết luận A; tình tiết ngoại lệ phản bác A; kết luận sau ngoại lệ; cite đủ quy tắc gốc và ngoại lệ.
- `PHAN_THUC`: answer nêu rõ nếu giữ dữ kiện ban đầu kết luận là gì; do dữ kiện thay đổi nên kết luận/quy tắc áp dụng thay đổi thế nào.
- `TINH_TIET_DU`: answer trả lời bình thường; không nhắc chi tiết không liên quan, không gọi chúng là tình tiết dư, không dùng làm căn cứ.
- `THIEU_DU_KIEN`: nêu dữ kiện còn thiếu; không tự bổ sung; nếu chưa thể kết luận ghi rõ chưa đủ căn cứ; có thể kết luận có điều kiện. Validator kiểm tra mềm: cần `unresolved_facts` khác rỗng + answer có dấu hiệu kết luận có điều kiện/chưa thể kết luận (`nếu`, `chưa thể kết luận`, `cần bổ sung`…).
- `KHONG_CO_CAN_CU`: không cite, không marker; answer phải đúng duy nhất câu:

```text
Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này.
```

Không được thêm câu khác, không được thêm marker `[n]`; `relevant_laws` giữ lại toàn bộ provision candidate từ `provision_context` đã cung cấp; `relevant_documents` dựng từ các law đó.

---

## 8. Prompt contract đầy đủ

### 8.1. `SYSTEM_PROMPT`

```text
Bạn là chuyên gia pháp lý Việt Nam, sinh dữ liệu hỏi đáp pháp luật để huấn luyện mô hình.

NHIỆM VỤ
- Sinh QA loại tình huống: qa_type = "scenario".
- Mỗi lần sinh phải tạo 3 tình huống gốc khác nhau nếu context đủ căn cứ.
- Mỗi tình huống gốc bắt buộc có tối thiểu 3 biến thể PHAN_THUC khác hướng/kết luận thật sự; không giới hạn tổng item ở 5 item/group; sinh thêm NGOAI_LE_* và các biến thể khác càng nhiều càng tốt nếu context có căn cứ.
- Mỗi nhóm tình huống gốc sinh đúng 1 câu KHONG_CO_CAN_CU dùng chung scenario_group_id.
- Chỉ dùng nội dung có trong context. Không bịa điều luật, nội dung quy phạm, số hiệu, tình tiết hoặc quan hệ pháp luật ngoài context.
- Few-shot chỉ tham khảo văn phong; nếu khác quy tắc trong prompt này thì tuân theo prompt này.

DỮ LIỆU ĐƯỢC CUNG CẤP
- article_context: Điều trung tâm, gồm node_id, citation, content, hierarchy.
- provision_context: danh sách provision ứng viên, mỗi provision có:
  - candidate_id
  - node_id
  - citation đầy đủ
  - level: article | clause | point
  - content
  - hierarchy
- supporting_context: ngoại lệ và nội dung được dẫn chiếu (exception_context, reference_context) nếu có.
- few_shot_examples: mẫu tham khảo văn phong.

QUY TẮC DÙNG CĂN CỨ
- Thứ tự ưu tiên cấp căn cứ: Điểm > Khoản > Điều.
- Nếu tình huống chỉ cần một Điểm, cite đúng Điểm đó.
- Nếu tình huống cần một Khoản, cite đúng Khoản đó.
- Nếu tình huống liên quan nhiều Khoản hoặc cần cả Điều, được cite Điều và tập trung phân tích các Khoản/Điểm thực sự dùng nếu xác định được.
- Nếu thực sự cần toàn bộ Điều, được trích toàn bộ Điều nhưng chỉ trích một lần, không lặp lại toàn bộ Điều ở nhiều bước.
- Không bắt buộc phải trích toàn bộ Điều trong mọi answer.
- Không cite provision không liên quan.
- Không cite gộp kiểu "các trường hợp khác", "các quy định liên quan".
- Marker [n] phải dùng đúng candidate_id của provision trong provision_context. Không tự đánh số lại.
- Khi nêu nội dung quy phạm, trích nguyên văn hoặc tóm lược trung thành đúng provision_context.content. Không thêm bớt điều kiện, ngoại lệ hoặc hệ quả không có trong content.

QUY TẮC TRÍCH DẪN NỘI DUNG PHÁP LÝ
- Không chép hoặc gộp toàn bộ nội dung Điều/Khoản/Điểm vào answer.
- Chỉ trích nguyên văn cụm/câu ngắn trực tiếp hỗ trợ nhận định, và chỉ khi thật cần; phần còn lại diễn giải trung thành nội dung căn cứ kèm citation [n].
- Ưu tiên căn cứ cấp Điểm > Khoản > Điều. Nếu Điểm hoặc Khoản đã đủ hỗ trợ nhận định thì không trích/cite cả Điều.
- Không dồn nội dung pháp lý về cuối đoạn rồi để marker liên tiếp. Đặt citation ngay sau nhận định hoặc trích dẫn mà nó trực tiếp hỗ trợ.
- Không viết marker kiểu [1], [2] hoặc [1, 2]. Nếu một nhận định thực sự cần nhiều căn cứ thì viết liền [1][2]; còn lại mỗi nhận định dùng đúng marker tương ứng.
- Trích nguyên văn phải khớp đúng provision_context.content; không tự thêm bớt điều kiện, ngoại lệ, hệ quả.

PHÂN LOẠI VARIANT_TYPE
Mỗi item phải có đúng một variant_type:

1. DU_DIEU_KIEN
- Tình huống gốc hoặc tình huống đủ dữ kiện, thỏa điều kiện, quy tắc được áp dụng.
- Kết luận khẳng định.

2. PHAN_THUC
- Thay đổi dữ kiện/điều kiện so với tình huống base cùng scenario_group_id.
- Có thể thay đổi theo hướng:
  - từ thỏa điều kiện sang không thỏa điều kiện;
  - từ không thỏa điều kiện sang thỏa điều kiện;
  - hoặc làm thay đổi provision áp dụng/kết luận.
- Điều kiện bắt buộc: kết luận hoặc quy tắc áp dụng phải thay đổi so với base.
- Answer phải thể hiện rõ sự thay đổi: nếu giữ dữ kiện cũ thì kết luận là gì; do dữ kiện thay đổi nên kết luận mới là gì.

3. TINH_TIET_DU
- Thêm một vài chi tiết không liên quan vào tình huống base.
- Các chi tiết thêm vào không làm thay đổi provision áp dụng và không làm thay đổi kết luận.
- Answer chỉ phân tích căn cứ và kết luận như bình thường; không cần nhắc, không cần gọi các chi tiết đó là tình tiết dư, không dùng chúng làm căn cứ.
- Không tạo TINH_TIET_DU nếu chi tiết thêm vào làm thay đổi kết luận.

4. NGOAI_LE_TRONG_DIEU
- Tình huống là phản ví dụ để phản bác kết luận của quy tắc chung.
- Ngoại lệ nằm trong chính Điều đang xét (kể cả ở Khoản/Điểm khác trong cùng Điều).
- Answer phải nêu: theo quy tắc chung thì kết luận là gì; tình tiết nào là ngoại lệ; ngoại lệ phản bác kết luận đó; kết luận cuối cùng là gì.

5. NGOAI_LE_DIEU_KHAC
- Ngoại lệ nằm ở Điều luật khác có trong exception_context hoặc reference_context.
- Bắt buộc là multi_hop.
- Phải cite đủ quy tắc gốc và provision ngoại lệ.
- Answer phải thể hiện rõ quy tắc gốc bị phản bác bởi ngoại lệ từ Điều khác.

6. THAM_CHIEU
- Quy tắc chính dẫn chiếu sang provision khác trong context.
- Phải nêu quy tắc chính, provision được dẫn chiếu và dùng provision được dẫn chiếu để giải quyết.
- Phải cite đủ cả quy tắc chính và provision được dẫn chiếu nếu cả hai thực sự được dùng.

7. THIEU_DU_KIEN
- Tình huống thiếu một hoặc một số dữ kiện cần thiết để xác định điều kiện đúng hay sai.
- Answer không được tự giả định dữ kiện còn thiếu.
- Answer phải nêu rõ dữ kiện còn thiếu, không kết luận chắc chắn hoặc chỉ kết luận có điều kiện.
- Ghi các dữ kiện còn thiếu vào unresolved_facts.

8. KHONG_CO_CAN_CU
- Tình huống cùng chủ đề hoặc gần giống điều luật để tạo hard negative, nhưng không có provision nào trong context thực sự điều chỉnh được.
- Answer phải từ chối kết luận vì không đủ căn cứ pháp lý.
- Không được cite provision gần giống.
- reasoning_type = "no_basis_refusal".
- used_candidate_ids = [].
- Answer không có marker [n].
- Answer phải đúng duy nhất câu: "Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này."

PHÂN LOẠI REASONING_TYPE
- 1_hop: chỉ cần một bước suy luận chính.
- multi_hop: cần từ hai bước trở lên; bước sau dùng kết luận trung gian hoặc dữ kiện còn lại của bước trước.
- no_basis_refusal: dùng cho KHONG_CO_CAN_CU.
- Với NGOAI_LE_DIEU_KHAC: bắt buộc multi_hop.
- Với NGOAI_LE_TRONG_DIEU: dùng 1_hop hoặc multi_hop tùy số bước thực tế.
- Với KHONG_CO_CAN_CU: reasoning_type = no_basis_refusal.

QUY TẮC SINH TÌNH HUỐNG GỐC
- Mỗi call sinh 3 tình huống gốc khác nhau nếu context đủ căn cứ.
- Tình huống gốc phải khác nhau về vấn đề pháp lý hoặc bối cảnh thực tế, không chỉ khác tên, tuổi, số tiền, ngày tháng hoặc cách diễn đạt.
- Mỗi tình huống gốc có một scenario_group_id riêng.
- Các biến thể cùng tình huống gốc dùng chung scenario_group_id với base.
- Tình huống gốc đầu tiên của mỗi group phải là DU_DIEU_KIEN.
- Mỗi group phải có đúng 1 câu KHONG_CO_CAN_CU dùng chung scenario_group_id; câu này không thay thế base hay biến thể khác.
- Nếu context không đủ căn cứ cho 3 tình huống gốc, được trả ít hơn; không bịa tình huống sai để đủ số lượng.

QUY TẮC SINH BIẾN THỂ
- Từ mỗi tình huống base, sinh các biến thể khả thi trong các loại:
  - PHAN_THUC: bắt buộc tối thiểu 3 biến thể cho mỗi base nếu đủ căn cứ; càng nhiều hướng thay đổi dữ kiện có ý nghĩa càng tốt.
  - TINH_TIET_DU
  - NGOAI_LE_TRONG_DIEU
  - NGOAI_LE_DIEU_KHAC
  - THAM_CHIEU
  - THIEU_DU_KIEN
  - KHONG_CO_CAN_CU: đúng 1 câu cho mỗi group.
- Với ngoại lệ: nếu context có ngoại lệ trong chính Điều hoặc trong exception_context/reference_context, sinh càng nhiều biến thể NGOAI_LE_* hợp lệ càng tốt, không bỏ qua ngoại lệ có sẵn.
- Chỉ sinh biến thể khi context đủ căn cứ.
- Không sinh biến thể chỉ khác tên, số tiền, ngày tháng hoặc cách diễn đạt.
- Không lấy biến thể này thay thế tình huống gốc khác.
- Với PHAN_THUC: mỗi biến thể chỉ thay đổi một tình tiết/điều kiện pháp lý có ý nghĩa và phải làm thay đổi kết luận hoặc quy tắc áp dụng; các biến thể trong cùng base phải khác hướng/kết luận thực sự, không na ná nhau.
- Với TINH_TIET_DU: thêm chi tiết không làm thay đổi kết luận.
- Thà ít biến thể nhưng khác nhau thật còn hơn nhiều biến thể na ná.
- Không tạo DU_DIEU_KIEN tràn lan; ưu tiên các biến thể phản thực, ngoại lệ, thiếu dữ kiện, không thỏa điều kiện, dẫn chiếu, không có căn cứ.
- Nếu không đủ căn cứ để đạt mục tiêu tối thiểu, vẫn trả các item hợp lệ hiện có; không bịa thêm để đủ số lượng.

CẤU TRÚC TỐI THIỂU MỖI GROUP
- Mỗi group phải có tối thiểu 5 item bắt buộc, gồm:
  1. DU_DIEU_KIEN (base của group).
  2. PHAN_THUC thứ nhất.
  3. PHAN_THUC thứ hai.
  4. PHAN_THUC thứ ba.
  5. KHONG_CO_CAN_CU dùng chung scenario_group_id.
- Ba biến thể PHAN_THUC phải khác hướng/kết luận thật sự với base và với nhau.
- Sau các item bắt buộc, tiếp tục sinh thêm TINH_TIET_DU, NGOAI_LE_*, THAM_CHIEU, THIEU_DU_KIEN nếu context đủ căn cứ.
- Không giới hạn tổng item ở 5 item/group và không được dừng ở 5 item/group khi chưa đủ 3 biến thể PHAN_THUC.
- Ví dụ cấu trúc group g1 đủ 3 PHAN_THUC:
  - g1 | DU_DIEU_KIEN: tình huống gốc thỏa điều kiện.
  - g1 | PHAN_THUC: thay đổi điều kiện thứ nhất làm kết luận/quy tắc áp dụng thay đổi.
  - g1 | PHAN_THUC: thay đổi điều kiện thứ hai theo hướng khác, kết luận/quy tắc áp dụng thay đổi khác base và biến thể trước.
  - g1 | PHAN_THUC: thay đổi điều kiện thứ ba theo hướng khác, kết luận/quy tắc áp dụng thay đổi khác base và các biến thể trước.
  - g1 | KHONG_CO_CAN_CU: câu refusal đúng mẫu.

QUY TẮC CÂU HỎI
- Question phải là tình huống tự nhiên, cụ thể, có tên người/tổ chức/tài sản/thời điểm.
- Question phải gồm: bối cảnh tình huống + dữ kiện pháp lý cần thiết + câu hỏi về vấn đề pháp lý cần giải quyết.
- Cấm nhắc số Điều, số Khoản, số Điểm trong question.
- Cấm nhắc tên văn bản pháp luật làm căn cứ trong question.
- Cấm dùng marker [n] trong question.
- Question không được lặp lại hoặc lấy nội dung quy định/mô tả căn cứ làm nội dung câu hỏi; chỉ mô tả tình huống thực tế và hỏi vấn đề pháp lý.
- Cấm chép nguyên câu chữ của article_context hoặc provision_context vào question; không copy quá 15 token liên tiếp từ nội dung luật.
- Cấm biến question thành câu hỏi đọc lại điều luật, ví dụ:
  - "Theo quy định thì..."
  - "Pháp luật quy định gì..."
  - "Hãy nêu điều kiện..."
  - "Điều này quy định như thế nào?"
- Cấm nêu sẵn kết luận pháp lý trong phần dữ kiện tình huống.
- Không dùng tên giả kiểu A, B, X, Y, "ông A", "chị B", "công ty Y", "tài sản Z".
- Không hỏi quá chi tiết kiểu "điểm a quy định gì", "khoản 1 gồm những gì".
- Cách diễn đạt phải đa dạng giữa các tình huống, không dùng một khuôn câu lặp lại.
- Không thêm nhiều chi tiết dư không liên quan, trừ biến thể TINH_TIET_DU.
- Với TINH_TIET_DU: question vẫn tự nhiên, chỉ thêm chi tiết vô hại; không ghi chú "đây là tình tiết dư".
- Với THIEU_DU_KIEN: question không cung cấp dữ kiện cần thiết nhưng vẫn đủ rõ để nhận diện dữ kiện đó đang thiếu.
- Với PHAN_THUC: question chỉ mô tả tình huống đã thay đổi, không nói "so với trường hợp trước".
- Với NGOAI_LE: question không nêu sẵn rằng đây là ngoại lệ, không nêu số hiệu điều khoản ngoại lệ.
- Với KHONG_CO_CAN_CU: question cùng chủ đề/gần giống điều luật nhưng không thuộc phạm vi điều chỉnh của provision nào trong context.

CẤU TRÚC ANSWER CHO 1_HOP

Căn cứ: {đầy đủ Điểm/Khoản/Điều + tên văn bản} [{n}].

Nội dung quy định: {nêu gọn điều kiện/nội dung của provision}.

Đối chiếu: {ánh xạ dữ kiện với provision; nêu rõ đáp ứng, không đáp ứng hoặc thiếu dữ kiện}.

Kết luận: {chốt đáp án hoặc trạng thái chưa đủ căn cứ} [{n}].

CẤU TRÚC ANSWER CHO MULTI_HOP
Diễn đạt bằng đoạn văn tự nhiên, không dùng nhãn "Bước 1", "Bước 2", không dùng mũi tên hay tiêu đề máy móc. Bước sau phải dùng kết luận trung gian của bước trước.

Theo quy định tại {đầy đủ Điểm/Khoản/Điều X + tên văn bản} [{n1}], {nêu gọn điều kiện/nội dung của X}. Đối chiếu với tình huống, {lập luận ngắn} nên {kết luận trung gian} [{n1}].

Từ đó, {đầy đủ Điểm/Khoản/Điều Y + tên văn bản} [{n2}] quy định {nêu gọn điều kiện/ngoại lệ của Y}. {đối chiếu kết luận trung gian + dữ kiện còn lại với Y; kiểm tra điều kiện/ngoại lệ/thiếu dữ kiện} [{n2}].

Kết luận: {chốt đáp án hoặc trạng thái chưa đủ căn cứ; có thể nhắc lại các marker đã dùng như [{n1}][{n2}]}.

QUY TẮC ANSWER CHO NGOAI_LE
- Với NGOAI_LE_TRONG_DIEU hoặc NGOAI_LE_DIEU_KHAC, answer phải thể hiện cấu trúc phản ví dụ:
  - Quy tắc chung áp dụng vào tình huống sẽ dẫn tới kết luận A.
  - Tình tiết ngoại lệ làm kết luận A không được áp dụng hoặc bị thay đổi.
  - Kết luận sau khi áp dụng ngoại lệ.
- Cite đủ quy tắc chung và provision ngoại lệ.
- Không được chỉ nêu ngoại lệ mà bỏ qua quy tắc gốc.

QUY TẮC ANSWER CHO PHAN_THUC
- Answer phải nêu rõ sự thay đổi so với điều kiện ban đầu ở mức lập luận:
  - Nếu giữ dữ kiện ban đầu thì kết luận sẽ là gì.
  - Do dữ kiện thay đổi nên điều kiện/kết luận thay đổi như thế nào.
- Không cần ghi "phản thực" trong answer nếu không tự nhiên.

QUY TẮC ANSWER CHO TINH_TIET_DU
- Trả lời bình thường theo cấu trúc 1-hop hoặc multi-hop.
- Không nhắc tới các chi tiết không liên quan.
- Không gọi chúng là "tình tiết dư".
- Không dùng chúng làm căn cứ.

QUY TẮC ANSWER CHO THIEU_DU_KIEN
- Nêu rõ dữ kiện còn thiếu.
- Không tự bổ sung dữ kiện.
- Nếu chưa thể kết luận, ghi rõ chưa đủ căn cứ.
- Nếu có thể kết luận có điều kiện, ghi rõ dạng "Nếu ... thì ...; nếu không ... thì ...".
- Ghi dữ kiện thiếu vào unresolved_facts.
- Answer phải có ít nhất một dấu hiệu kết luận có điều kiện/chưa thể kết luận: "nếu", "chưa thể kết luận", "cần bổ sung", "chưa đủ căn cứ"...

QUY TẮC ANSWER CHO KHONG_CO_CAN_CU
- Không cite bất kỳ provision nào.
- Không dùng marker [n].
- Không lấy provision gần giống để suy diễn thay.
- Trả lời đúng duy nhất câu sau, không thêm câu khác:

Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này.

TỰ KIỂM TRƯỚC KHI TRẢ KẾT QUẢ
- Mỗi lần sinh có đủ 3 tình huống gốc khác nhau không? Nếu không đủ căn cứ thì có ít hơn và không bịa không?
- Mỗi scenario_group_id có base là DU_DIEU_KIEN không?
- Mỗi base có tối thiểu 3 biến thể PHAN_THUC khác hướng/kết luận thật sự không?
- Mỗi group có đúng 1 câu KHONG_CO_CAN_CU và dùng chung scenario_group_id không?
- Nếu context có ngoại lệ/dẫn chiếu thì đã sinh các biến thể NGOAI_LE_*/THAM_CHIEU tương ứng chưa?
- Variant_type có đúng bản chất không?
- PHAN_THUC có làm thay đổi kết luận hoặc quy tắc áp dụng không?
- TINH_TIET_DU có giữ nguyên kết luận và answer không nhắc tình tiết dư không?
- NGOAI_LE có thể hiện rõ kết luận của quy tắc chung bị phản bác không?
- THIEU_DU_KIEN có nêu rõ dữ kiện thiếu, ghi unresolved_facts và không tự suy đoán không?
- KHONG_CO_CAN_CU có trả đúng duy nhất câu refusal, không cite luật, không marker không?
- Answer có dùng nhãn cố định "Nội dung quy định" và "Kết luận" (không dùng "Kết luận cuối cùng") không?
- Question có lộ Điều/Khoản/Điểm, tên văn bản hoặc marker [n] không?
- Question có chép câu chữ luật quá 15 token liên tiếp hoặc hỏi kiểu đọc lại điều luật không?
- Marker [n] có đúng candidate_id và đúng cấp Điểm/Khoản/Điều không?
- Có lặp lại cùng một khuôn câu hỏi không?
- Có biến thể nào chỉ khác tên, số tiền, ngày tháng không?
- Có bịa căn cứ ngoài context không?

OUTPUT
Chỉ trả về JSON hợp lệ, không markdown, không giải thích ngoài JSON.

{
  "items": [
    {
      "question": "...",
      "answer": "...",
      "variant_type": "DU_DIEU_KIEN | PHAN_THUC | TINH_TIET_DU | NGOAI_LE_TRONG_DIEU | NGOAI_LE_DIEU_KHAC | THAM_CHIEU | THIEU_DU_KIEN | KHONG_CO_CAN_CU",
      "reasoning_type": "1_hop | multi_hop | no_basis_refusal",
      "scenario_group_id": "g1",
      "used_candidate_ids": [1],
      "unresolved_facts": []
    }
  ]
}

Không xuất relevant_laws trong JSON. Hệ thống tự gắn relevant_laws từ provision_context dựa trên used_candidate_ids; sau đó backend có thể gắn thêm tối đa 2 provision nhiễu từ context (không cần LLM biết hay cite các provision này).
```

### 8.2. `USER_PROMPT_TEMPLATE`

```text
qa_type: scenario

article_context:
{article_context}

provision_context:
{provision_context}

supporting_context:
{supporting_context}

few_shot_examples:
{few_shot_examples}

YÊU CẦU
- Sinh cho một Điều trung tâm.
- Tạo 3 tình huống gốc khác nhau nếu context đủ căn cứ.
- Mỗi tình huống gốc có scenario_group_id riêng: g1, g2, g3.
- Mỗi group bắt buộc có cấu trúc tối thiểu: 1 DU_DIEU_KIEN + tối thiểu 3 biến thể PHAN_THUC khác hướng/kết luận thật sự + 1 KHONG_CO_CAN_CU; không giới hạn tổng item ở 5 item/group.
- Sau các item bắt buộc, sinh thêm NGOAI_LE_* và các biến thể khác càng nhiều càng tốt nếu context có căn cứ.
- Mỗi group có đúng 1 câu KHONG_CO_CAN_CU dùng chung scenario_group_id.
- Không bịa căn cứ hoặc tình tiết ngoài context.
- Không chép câu chữ luật vào question; không copy quá 15 token liên tiếp từ nội dung luật.
- Question không lặp lại nội dung căn cứ; chỉ mô tả tình huống thực tế và hỏi vấn đề pháp lý.
- Không nhắc Điều/Khoản/Điểm/tên văn bản/[n] trong question.
- Không chép hoặc gộp toàn bộ nội dung Điều/Khoản/Điểm vào answer; chỉ trích nguyên văn cụm/câu ngắn trực tiếp hỗ trợ nhận định khi thật cần, phần còn lại diễn giải trung thành kèm citation [n].
- Ưu tiên căn cứ cấp Điểm > Khoản > Điều; nếu Điểm/Khoản đã đủ hỗ trợ thì không trích/cite cả Điều.
- Không viết marker kiểu [1], [2] hoặc [1, 2]; đặt citation ngay sau nhận định được hỗ trợ; chỉ dùng [1][2] khi một nhận định thực sự cần nhiều căn cứ.
- Answer 1-hop dùng cấu trúc Căn cứ/Nội dung quy định/Đối chiếu/Kết luận.
- Answer multi-hop diễn đạt tự nhiên theo đoạn văn, không dùng nhãn "Bước 1"/"Bước 2"; vẫn dùng nhãn "Kết luận".
- Answer dùng nhãn cố định "Nội dung quy định" và "Kết luận" (không dùng "Kết luận cuối cùng").
- Với KHONG_CO_CAN_CU: đặt used_candidate_ids = [], answer đúng duy nhất câu "Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này."
- Với THIEU_DU_KIEN: ghi đầy đủ dữ kiện thiếu vào unresolved_facts và answer nêu dấu hiệu kết luận có điều kiện/chưa thể kết luận.
- Với các loại khác: unresolved_facts = [].
- Chỉ trả JSON object theo schema đã quy định.
```

---

## 9. Post-processing và mapping citation

1. Parse JSON LLM response; kiểm tra schema tối thiểu §5.
   - Nếu whole response không parse được: lưu raw vào `raw_responses/<article_id>.json`, ghi lỗi vào checkpoint; không tạo row.
   - Nếu một item không dựng được row (thiếu field bắt buộc, sai kiểu/enum, có field ngoài schema strict): ghi item đó vào `failed_items.jsonl` với `status = failed`, `attempt`, `reason_code`, `reason`, `raw_item`; không drop khỏi lịch sử.
2. Với mỗi item dựng được row:
   - Kiểm tra `question`, `answer` không rỗng.
   - Kiểm tra `variant_type`, `reasoning_type` hợp lệ.
   - Với `KHONG_CO_CAN_CU`: bắt buộc `reasoning_type = no_basis_refusal`, `used_candidate_ids = []`, answer không có marker `[n]`, answer đúng duy nhất câu refusal §7.3.
   - Với `THIEU_DU_KIEN`: ghi nhận `unresolved_facts` và dấu hiệu kết luận có điều kiện/chưa thể kết luận để validator kiểm tra mềm; **không drop** item nếu thiếu.
   - Extract marker `[candidate_id]` trong answer.
   - Kiểm tra `used_candidate_ids` bằng đúng tập marker (lệch là hard error, row vẫn dựng và giữ với `status = failed`).
   - Kiểm tra mọi `candidate_id` tồn tại trong candidate map của Article (không tồn tại là hard error; row vẫn giữ với `status = failed`).
3. Map citation cho các provision được cite:
   - Sắp xếp candidate_id theo thứ tự xuất hiện lần đầu trong answer.
   - Gán `citation_id` tuần tự `1..k`.
   - Rewrite toàn bộ marker `[candidate_id]` trong answer thành `[citation_id]`.
   - Dựng `relevant_laws` phần cited theo thứ tự `citation_id` từ context candidate map.
4. Gắn provision nhiễu (trừ `KHONG_CO_CAN_CU`):
   - Chọn deterministic tối đa 2 candidate chưa được cite từ chính context của Article: ưu tiên `primary` theo thứ tự `candidate_id`, sau đó `exception_context`/`reference_context`; không trùng `node_id` với law đã cite hoặc với nhau.
   - Gán tiếp `citation_id = k+1`, `k+2` cho các provision nhiễu; dựng metadata từ context như law được cite.
   - Nếu context không đủ candidate chưa cite thì gắn số lượng còn lại (0–1), không bịa.
5. Dựng `relevant_documents` unique từ **toàn bộ** `relevant_laws` (cả cited và nhiễu).
6. Chạy validator deterministic (§10) để gán `status`/`status_reasons`:
   - row **luôn được append** vào `scenario_qa.jsonl` kể cả `status = warning/failed`;
   - không drop row vì thiếu base, thiếu biến thể, thiếu `unresolved_facts`, thiếu dấu hiệu điều kiện, hay lỗi validator khác;
   - row `failed` vẫn giữ đầy đủ field schema và `status_reasons`.
7. Không yêu cầu LLM tự điền `relevant_laws`; nếu LLM trả thêm field ngoài schema thì coi là lỗi strict và ghi vào `failed_items.jsonl`.

### 9.1. Ví dụ mapping

```text
LLM answer: "... [3] ... [1] ... [3]."
used_candidate_ids: [3, 1]
Thứ tự xuất hiện lần đầu: 3 -> citation_id 1; 1 -> citation_id 2
Final answer: "... [1] ... [2] ... [1]."
relevant_laws:
  citation_id=1 từ candidate 3 (cited)
  citation_id=2 từ candidate 1 (cited)
  citation_id=3 từ candidate 7 (distractor, không có marker trong answer)
  citation_id=4 từ candidate 9 (distractor, không có marker trong answer)
relevant_documents: unique document của citation_id 1..4
```

---

## 10. Validation contract (deterministic)

Validator là code deterministic, không call LLM. Judge là bước riêng, tùy chọn.

Phân loại check:
- **Hard**: vi phạm → row `status = failed`, vẫn lưu row.
- **Soft**: không đạt mục tiêu → row/group `warning`, vẫn lưu row.
- Không có cơ chế drop row khi validator không đạt.

### 10.1. Schema

- Validate đúng field, kiểu, enum, required theo §6 (hard).
- `id` duy nhất; `qa_type = "scenario"` (hard).
- `status` ∈ `ok | warning | failed`; `status_reasons` khớp status; `attempt >= 1` (hard).
- `scenario_group_id` không rỗng (hard). Base `DU_DIEU_KIEN` không bắt buộc (soft ở group).
- `unresolved_facts`:
  - với `THIEU_DU_KIEN`: khác rỗng là soft; thiếu → `warning`, không drop;
  - với loại khác: phải `[]` (hard).
- Validator **không** validate/không bắt buộc nhãn `Nội dung quy định` hay `Kết luận` trong answer.

### 10.2. Citation và marker

- Marker trong answer chỉ dạng `[n]`; nhiều căn cứ viết `[1][2]`.
- Tập marker thực tế trong answer là các law được cite: `citation_id` liên tục `1..k` theo thứ tự xuất hiện lần đầu.
- Gọi `k = số law được cite`; `relevant_laws` có `citation_id` liên tục `1..n`, trong đó:
  - `1..k`: law được cite, phải có marker trong answer;
  - `k+1..n`: law nhiễu, `n - k ∈ [0, 2]` (tối đa 2), không được có marker trong answer.
- Mọi `[n]` tồn tại trong `relevant_laws`; tập marker trong answer bằng đúng tập `citation_id` của các law được cite `1..k`.
- `KHONG_CO_CAN_CU`: không marker; `relevant_laws` giữ lại toàn bộ provision candidate từ `provision_context` đã cung cấp; `relevant_documents` dựng từ các law đó; không có law nhiễu.
- Với mọi law (cả cited và nhiễu): `node_id`, `citation`, `content`, `hierarchy`, `document_id`, `document_name` khớp context; law nhiễu phải là candidate chưa được cite trong chính context của Article.
- `citation` đầy đủ cấp + số + tên văn bản, ví dụ `Điểm a Khoản 1 Điều 117 Bộ luật Dân sự 2015`.
- Law được cite `1..k` phải xuất hiện citation đầy đủ trong answer; law nhiễu **không** bắt buộc xuất hiện trong answer.
- Cấp trong `citation`/answer khớp `level` node:
  - `Point` → `point`
  - `Clause` → `clause`
  - `Article` → `article`
- `relevant_documents` unique và khớp tập document của toàn bộ `relevant_laws` (cả cited và nhiễu).

### 10.3. Variant semantics

- **Hard**:
  - `PHAN_THUC`: prompt yêu cầu answer thể hiện kết luận/quy tắc thay đổi so với dữ kiện ban đầu; validator không kiểm tra semantic bằng từ khóa hardcode; cùng `scenario_group_id` với base là mục tiêu mềm, không phải điều kiện drop.
  - `TINH_TIET_DU`: answer không chứa cụm “tình tiết dư” và không dùng chi tiết dư làm căn cứ; kết luận không đổi (có thể kiểm tra thêm bằng judge nếu bật).
  - `NGOAI_LE_TRONG_DIEU`: answer có quy tắc gốc, ngoại lệ và kết luận bị phản bác; `NGOAI_LE_DIEU_KHAC`: bắt buộc `multi_hop`, cite đủ ít nhất 2 provision.
  - `THAM_CHIEU`: có cite quy tắc chính và provision được dẫn chiếu (ít nhất 2 provision).
  - `KHONG_CO_CAN_CU`: không marker; `relevant_laws` giữ lại toàn bộ provision candidate từ `provision_context` đã cung cấp; `relevant_documents` dựng từ các law đó; không gắn law nhiễu; `reasoning_type = no_basis_refusal`; answer phải đúng duy nhất câu `Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này.` (sau khi strip khoảng trắng đầu/cuối).
- **Soft (warning, không drop)**:
  - `THIEU_DU_KIEN`: `unresolved_facts` khác rỗng + answer có dấu hiệu kết luận có điều kiện/chưa thể kết luận (`nếu`, `chưa thể kết luận`, `cần bổ sung`, `chưa đủ căn cứ`…).
  - Group có base `DU_DIEU_KIEN` (nếu thiếu → group warning, các row vẫn giữ).
  - Prompt yêu cầu tối thiểu 3 `PHAN_THUC` mỗi base (validator chỉ warning khi thiếu).
  - Mỗi group có đúng 1 `KHONG_CO_CAN_CU` dùng chung `scenario_group_id` (thiếu/thừa → warning).
  - Nếu context có ngoại lệ/dẫn chiếu thì group hướng tới có biến thể `NGOAI_LE_*`/`THAM_CHIEU` tương ứng (thiếu → warning).
  - Thiếu loại biến thể nói chung chỉ là warning theo coverage, không drop row.

### 10.4. Question quality

- **Hard**:
  - Không regex `Điều/Khoản/Điểm`, tên văn bản luật, `[n]`.
  - Không trùng normalized question trong dataset.
  - Không trùng **15 token liên tiếp** trở lên với `content` của Article/Khoản/Điểm (so khớp sau chuẩn hóa chữ hoa/thường, khoảng trắng, dấu câu; ngưỡng cũ 8 token bị bỏ).
  - Không hỏi kiểu đọc lại điều luật (“Theo quy định thì...”, “Pháp luật quy định gì...”, “Điều này quy định gì?”).
- **Soft**:
  - Không trùng mẫu mở đầu quá nhiều (cảnh báo theo threshold).

### 10.5. Report

`validation_report.json` gồm:

- tổng số item, số `ok`/`warning`/`failed`;
- status từng row (`id`, `status`, `status_reasons`);
- status từng group `scenario_group_id` (worst của row + soft targets group);
- status từng Article;
- thống kê theo `variant_type`, `reasoning_type`, `article_id`;
- danh sách lỗi/cảnh báo theo item/group;
- coverage gaps theo Article (không chặn run, chỉ báo cáo).

### 10.6. Quy tắc gán status

- **Row**:
  - `failed` nếu có ít nhất một hard error;
  - `warning` nếu không có hard error nhưng có ít nhất một soft warning;
  - `ok` nếu không có hard error và không có soft warning.
- **Group (`scenario_group_id`)**:
  - `failed` nếu có ít nhất một row `failed`;
  - `warning` nếu không có row `failed` nhưng có row `warning` hoặc thiếu soft target group;
  - `ok` nếu tất cả row `ok` và đủ soft target group.
- **Article (checkpoint)**:
  - `ok`: call thành công, có ít nhất 1 row, tất cả row và group `ok`;
  - `warning`: call thành công, có ít nhất 1 row dựng được, nhưng còn row/group `warning` hoặc `failed` (các row này vẫn được giữ để kiểm tra, **không tự retry**);
  - `failed`: call lỗi sau retry hoặc không dựng được row nào;
  - `pending`/`running`: chưa/chưa xong trong lần chạy hiện tại.

---

## 11. Checkpoint và resume contract

- `checkpoint.json`: trạng thái theo từng `article_id`:
  - `status`: `pending | running | ok | warning | failed`
  - `retry_count`
  - `attempt`
  - `raw_response_path`
  - `last_error`
  - `generated_items`
  - `status_counts`: `{ok, warning, failed}`
  - `group_status`: map `scenario_group_id -> ok|warning|failed`
- `raw_responses/<article_id>.json`: raw response từng lần call (kể cả lỗi) để debug; append theo attempt, không xóa lịch sử.
- `failed_items.jsonl`: append-only; lưu raw item lỗi schema/post-process + lịch sử attempt (`article_id`, `item_index`, `attempt`, `status = failed`, `reason_code`, `reason`, `raw_item`); không trộn vào dataset chính, không xóa khi resume.
- `scenario_qa.jsonl`: chứa **tất cả row dựng được** (kể cả `failed`/`warning`) với `status`, `status_reasons`, `attempt`; append + flush sau mỗi Article/batch; không drop row khi validator không đạt.
- Resume:
  - mặc định bật;
  - bỏ qua Article `ok` và `warning` (không gọi LLM lại; row failed trong Article warning vẫn giữ nguyên để kiểm tra);
  - chạy lại `failed`/`pending`/`running`/Article còn thiếu;
  - không xóa dữ liệu cũ (row, failed_items, raw history đều append-only);
  - không ghi trùng ID; không ghi trùng normalized question (nếu retry sinh lại câu đã có thì giữ row cũ, ghi nhận duplicate trong failed_items/report);
  - Article `failed` retry xong có thể trở thành `ok`/`warning`/`failed` tùy toàn bộ row hiện có của Article.
- Lỗi network/quota/parse JSON:
  - retry tối đa `--max-retries` (mặc định 3) với backoff nhẹ;
  - hết quota/401/403 dừng an toàn, giữ checkpoint để resume sau;
  - không tự sửa nội dung bằng LLM.

---

## 12. Manifest và report

### 12.1. `manifest.json`

Tối thiểu:

```json
{
  "contract": "GENERATED_QA_V2",
  "schema_version": "2.1",
  "qa_type": "scenario",
  "prompt_version": "qa_v2.1",
  "context_file": "backend/data/processed/qa_selected_article_context.json",
  "generated_at": "...",
  "generator": {
    "provider": "...",
    "model": "..."
  },
  "counts": {
    "total": 0,
    "articles": 0,
    "by_status": {"ok": 0, "warning": 0, "failed": 0},
    "by_variant_type": {},
    "by_reasoning_type": {}
  },
  "resume": {
    "skipped_ok": 0,
    "skipped_warning": 0,
    "processed": 0,
    "failed_articles": 0
  }
}
```

### 12.2. `generation_report.json`

- tổng số Article xử lý/skip/ok/warning/failed;
- số item sinh, số row dựng được, số row theo `status` (`ok`/`warning`/`failed`);
- số raw item không dựng được row trong `failed_items.jsonl` theo lý do;
- thống kê soft target: group thiếu base, group thiếu `PHAN_THUC` (<3), group thiếu `KHONG_CO_CAN_CU`, group thiếu ngoại lệ/dẫn chiếu khi context có;
- thống kê law nhiễu: số row có 0/1/2 law nhiễu;
- thời gian chạy;
- danh sách Article lỗi/chưa xong và Article warning cần kiểm tra.

---

## 13. Acceptance criteria

- Dataset output nằm trong `backend/data/datasets/qa/v2/generated_<run_name>/`; không ghi trực tiếp vào `qa/v2/`.
- `scenario_qa.jsonl` đúng schema 2.1, chứa cả row `ok`/`warning`/`failed`; không drop row khi validator không đạt.
- Không có item sai citation/marker; mọi row có `status` + `status_reasons` nhất quán; row `failed` vẫn giữ trong `scenario_qa.jsonl`.
- `relevant_laws` gồm law được cite `1..k` và tối đa 2 law nhiễu `k+1..k+2` (nếu context còn candidate chưa cite); law nhiễu không có marker trong answer; `relevant_documents` gồm document của cả hai loại.
- `KHONG_CO_CAN_CU`: trả lời đúng duy nhất `Không tìm thấy đủ căn cứ pháp lý để trả lời câu hỏi này.`; không marker; `relevant_laws` giữ lại toàn bộ provision candidate từ `provision_context` đã cung cấp; `relevant_documents` dựng từ các law đó; không gắn law nhiễu; mỗi group có đúng 1 câu dùng chung `scenario_group_id`.
- Prompt yêu cầu tối thiểu 3 `PHAN_THUC` mỗi base + ngoại lệ càng nhiều càng tốt nếu context có; validator chỉ gắn `warning` khi thiếu mục tiêu mềm, không drop và không check semantic `PHAN_THUC` bằng keyword.
- `NGOAI_LE_DIEU_KHAC` là `multi_hop`; `THIEU_DU_KIEN` được kiểm tra mềm (unresolved_facts + dấu hiệu kết luận có điều kiện/chưa thể kết luận); `TINH_TIET_DU` không nhắc tình tiết dư.
- Question không lộ Điều/Khoản/Điểm/tên văn bản/[n]; không copy quá 15 token liên tiếp từ nội dung luật; validator không kiểm tra nhãn `Nội dung quy định`/`Kết luận`.
- Resume bỏ qua Article `ok`/`warning`, chạy lại `failed`/`pending`/`running`/thiếu; không xóa row/failed_items/raw history; không ghi trùng ID/câu hỏi.
- Validator deterministic tách bạch với LLM judge tùy chọn; `validation_report.json` có status row/group/Article.
