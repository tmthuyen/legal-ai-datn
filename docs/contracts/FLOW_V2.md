# FLOW_V2 — Luồng hoạt động QA content/scenario

> Trạng thái: contract hiện hành V2 cho runtime QA.
> Phạm vi: `POST /api/v1/qa/ask` (stream) và `POST /api/v1/qa/ask/sync` (sync).
> Đặc tả input/output từng bước và message nằm ở `CONTRACT_V2.md`.
> `FLOW_V1.md` giữ nguyên làm snapshot lịch sử, không sửa.

## 1. Mục tiêu

- Một pipeline cho hai mode: `content` và `scenario`.
- Hai cách trả kết quả trên cùng pipeline: stream và sync.
- `content`: retrieval → QA thường.
- `scenario`: retrieval → rule retrieval → fact extraction → verification → QA with verification.
- Không trả fact/verification giả.
- Sync không stream, không SSE, không event, không `steps[]`.
- Không commit secret, không ghi API key vào run record.

## 2. API surface

| Endpoint | Kiểu | Dùng cho |
|---|---|---|
| `POST /api/v1/qa/ask` | SSE stream | UI/chat |
| `POST /api/v1/qa/ask/sync` | JSON đồng bộ | Dataset/eval/tích hợp |
| `POST /api/v1/qa/test` | SSE stream | Test UI, không lưu DB (giữ nguyên) |

Request body dùng chung:

```json
{
  "input": "Câu hỏi hoặc tình huống pháp lý",
  "mode": "content"
}
```

| Trường | Kiểu | Bắt buộc | Ghi chú |
|---|---|---|---|
| `input` | string | Có | `min_length = 1` |
| `mode` | `content` \| `scenario` | Không | Mặc định `content` |

Không nhận: `task_id`, `predicate_specs`, `verification_json`, `options`, `stream`.

## 3. Luồng chung

```text
POST /api/v1/qa/ask[/sync]
  │
  ├─ 1. Validate body (Pydantic)
  │
  ├─ 2. normalize_text(input)                src/rag/rag_service.py
  │
  ├─ 3. Retrieval                            RetrievalService.retrieve_mixed
  │     query_text, top_k=config_data.retrieval_top_k
  │
  ├─ 4. Nếu mode = scenario:
  │     ├─ 4a. Rule retrieval                RuleService.retrieve_rules_with_stats
  │     ├─ 4b. Predicate union               RuleService.collect_predicates
  │     ├─ 4c. Fact extraction               FactExtractor.render_schema + LLM
  │     ├─ 4d. Verification multi-hop        RuleService.verify_rules_with_state
  │     └─ 4e. Render payload                render_verified_facts + render_verification
  │
  ├─ 5. Chọn kết quả verified
  │     RuleService.select_answerable_results (chỉ lọc rule chưa VERIFIED)
  │
  ├─ 6. Chọn prompt:
  │     ├─ có verified result  → LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION
  │     └─ không có            → LEGAL_QUESTION_ANSWERING
  │
  ├─ 7. Gọi LLM
  │     stream = true  (stream API)
  │     stream = false (sync API)
  │
  ├─ 8. Trích citation [n] từ answer
  │
  ├─ 9. Lưu run record
  │
  └─ 10. Trả kết quả (event hoặc envelope)
```

`retrieve_mixed` là entrypoint retrieval duy nhất. Consumer dùng `final_relevant_laws` và `relevant_documents`; không if/else theo `rerank_stage`.

Bước 5 dùng `select_answerable_results`: chỉ loại rule chưa `VERIFIED`, giữ toàn bộ kết quả còn lại (xem §5.2).

## 4. Luồng `content`

```text
input
  │
  ▼
retrieval
  │  final_relevant_laws  → LEGAL_CONTEXT
  │  relevant_documents   → output
  ▼
LEGAL_QUESTION_ANSWERING
  │  system prompt + user prompt (QUESTION + LEGAL_CONTEXT)
  ▼
answer
  │
  ▼
citations + run record + response
```

Đặc điểm:

- Không chạy rule retrieval, không fact extraction, không verification.
- `extraction_status = "skipped"`.
- Không gọi LLM lần hai.

## 5. Luồng `scenario`

```text
input
  │
  ▼
retrieval
  │  final_relevant_laws
  ▼
rule retrieval
  │  rules + stats (article_count, rule_count, rule_ids, truncated)
  │  legal_rules rỗng → fallback QA thường
  ▼
predicate union
  │  collect_predicates(legal_rules)
  │  lỗi → extraction_failed
  ▼
fact extraction
  │  input + predicate catalog → LLM JSON
  │  validate facts / missing_facts / evidence
  │  lỗi → extraction_failed, facts = {}
  ▼
verification
  │  verify_rules(rules, facts) chạy multi-hop tới hội tụ
  │  working_facts += derived_facts của rule APPLICABLE
  ▼
select verified results
  │  chỉ loại rule chưa VERIFIED
  │  giữ mọi trạng thái applicability/compliance còn lại
  ▼
nếu có verified result:
  LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION
  │  QUESTION + LEGAL_CONTEXT + DỮ KIỆN ĐÃ KIỂM CHỨNG + KẾT QUẢ KIỂM CHỨNG
  ▼
nếu không:
  LEGAL_QUESTION_ANSWERING (+ answer_note nếu extraction_failed)
```

### 5.1. Quy tắc scenario

- Không bịa fact khi LLM extraction lỗi.
- Verification chỉ chạy trên facts đã validate.
- Multi-hop do engine xử lý, không để LLM tự suy diễn lại.
- Kết quả kiểm chứng là trạng thái **đã hội tụ**.
- Chỉ loại kết quả của rule chưa `VERIFIED`; giữ mọi trạng thái
  applicability/compliance của rule đã verify, kể cả `NOT_APPLICABLE`,
  `INDETERMINATE`, `EXCEPTED`, `EXCEPTION_INDETERMINATE`.
- `derived_facts` phải vào payload để LLM thấy mắt xích multi-hop.

### 5.2. Chọn kết quả đưa vào prompt

- Dùng `RuleService.select_answerable_results(results=...)`: chỉ loại kết quả có
  `rule_status != VERIFIED`; giữ toàn bộ applicability/compliance của rule đã
  verify.
- Text gửi LLM sinh bằng `render_verified_facts` + `render_verification`; không
  gửi JSON narrative, predicate thô hay rule_id.
- Row không có kết quả `VERIFIED` nào → fallback QA thường.

## 6. Luồng stream `POST /api/v1/qa/ask`

```text
client
  │  POST /qa/ask
  ▼
StreamingResponse (text/event-stream)
  │
  ├─ event: meta    {mode}
  ├─ event: step    retrieval          completed
  ├─ event: step    rule_retrieval     completed     (scenario)
  ├─ event: step    fact_extraction    running/completed/failed (scenario)
  ├─ event: step    verification       running/completed (scenario)
  ├─ event: delta   {text}             (nhiều lần)
  ├─ event: done    {answer, citations, relevant_laws, relevant_documents, usage}
  └─ event: error   {message}          (nếu exception)
```

Thứ tự cố định:

1. `meta`
2. `step retrieval`
3. `step rule_retrieval` (chỉ scenario)
4. `step fact_extraction` (chỉ scenario, có thể `running` → `completed` hoặc `failed`)
5. `step verification` (chỉ scenario, nếu không extraction_failed)
6. `delta` (một hoặc nhiều)
7. `done`

Lỗi giữa stream: phát `error`, kết thúc. Không có `done`.

## 7. Luồng sync `POST /api/v1/qa/ask/sync`

```text
client
  │  POST /qa/ask/sync
  ▼
run_pipeline_sync
  │  chạy cùng pipeline, stream_override=False
  ▼
SuccessResponse[QASyncResult]  hoặc ErrorResponse
```

Đặc điểm:

- Không SSE, không event, không `delta`, không `steps[]`.
- `stream = false` ở mọi lần gọi LLM.
- Chỉ trả một snapshot cuối.
- Run record có cùng schema snapshot với stream, thêm `stream: false`.
- Lỗi: fail-fast, lưu record `status = "error"` nếu đã tạo `run_id`, không trả answer dở dang.

## 8. Nhánh fallback

| Điều kiện | Hành vi | `extraction_status` |
|---|---|---|
| `mode = content` | QA thường | `skipped` |
| `scenario`, không có rule | QA thường | `skipped` |
| `scenario`, có rule, collect predicate lỗi | QA thường + `answer_note` | `failed` |
| `scenario`, fact extraction lỗi | QA thường + `answer_note` | `failed` |
| `scenario`, không có kết quả của rule `VERIFIED` | QA thường | `completed` |
| `scenario`, có verified result | QA with verification | `completed` |
| `scenario`, code sync chưa nối verification | QA with verification, facts rỗng | `stubbed` |

Nguyên tắc: fallback luôn ghi rõ trong run record; không giả vờ đã kiểm chứng.

## 9. Run record

Mỗi request lưu một file:

```text
backend/src/rag/rag_runs/{run_id}.json
```

`run_id` dạng `YYYYMMDD_HHMMSS_<8 ký tự>`.

Cấu trúc top-level:

```json
{
  "run_id": "...",
  "created_at": "...",
  "input": "...",
  "mode": "content",
  "status": "success",
  "stream": false,
  "extraction_status": "skipped",
  "retrieval": {},
  "rule_retrieval": {},
  "rules": [],
  "fact_extraction": {},
  "verification": {},
  "answer": "...",
  "citations": [],
  "latency_ms": 1234.0,
  "extraction_error": null
}
```

Không có `steps[]`, `events[]`, `delta`, SSE chunk.

## 10. Khác biệt stream và sync

| Hạng mục | Stream | Sync |
|---|---|---|
| Endpoint | `/qa/ask` | `/qa/ask/sync` |
| Kiểu response | SSE | JSON envelope |
| Event | Có | Không |
| `steps[]` | Không gom trong response | Không |
| LLM stream | `true` | `false` |
| Run record | Có | Có, `stream = false` |
| Lỗi | event `error` | `ErrorResponse` + HTTP status |

## 11. Giới hạn và ghi chú triển khai

- `docs/contracts/FLOW_V1.md` không bị thay đổi.
- Route sync chưa có trong `src/api/routes/qa.py`; contract này là đích triển khai.
- `run_pipeline_sync` mode `scenario` hiện là stub (`verified_facts = {}`, `verification_results = []`); phải nối rule retrieval, fact extraction, verification như luồng stream.
- Prompt QA-with-verification đích: nguyên văn `LEGAL_QUESTION_ANSWERING` + phần kiểm chứng; xem `CONTRACT_V2.md` mục message.
- Hiện trạng chưa khớp đích:
  - `run_pipeline` gửi raw `verification_results` vào `json.dumps`; chưa render text.
  - `verify_rules` chưa trả `working_facts`; chưa có `render_verified_facts`/`render_verification`.
  - `MessageBuilder.create_messages_fact_extraction` dùng `replace`; runtime chưa dùng `TaskConfig.user_prompt`.
  - `fact_extractor._build_prompt` còn dòng `Rule đang xét` và khối schema riêng.
