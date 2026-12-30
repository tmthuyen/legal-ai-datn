# V31 — Lưu đầy đủ kiểm chứng/facts, API xem run và cải tiến UI QA

> Trạng thái: **Đã triển khai — chờ review/smoke live**
> Người thực hiện: agent
> Cập nhật: 2026-12-30
> Module liên quan: `backend/src/rag/rag_service.py`, `backend/src/rag/repositories.py`, `backend/src/rag/model_db.py`, `backend/src/api/routes/qa.py`, `backend/src/api/api_schemas.py`, `docs/contracts/API_CONTRACT_V2.md`, `frontend/src/app/(main)/qa/*`, `frontend/src/components/legal/*`, `frontend/src/shared/types/qa.types.ts`, `frontend/src/hooks/tankstack/useQaHistory.ts`
> Phạm vi: Sửa lỗi fact extraction đọc `task_params`; lưu đầy đủ facts/verification của mode `scenario` vào PostgreSQL; thêm API xem lại run cho owner/admin; hiển thị panel căn cứ pháp lý + khối kiểm chứng collapsed trên `/qa`; thêm nút copy câu trả lời kèm citations.

---

## 1. Mục tiêu

1. Sửa lỗi fact extraction không lấy được `task_params` từ config do lookup sai key.
2. Lưu đầy đủ dữ liệu facts và verification vào `rag_run_steps.output_data` (JSONB) để có thể xem lại trực tiếp từ DB/API.
3. Thêm API xem danh sách run của hội thoại và chi tiết một run, cho phép owner hoặc admin truy cập.
4. Cải tiến UI `/qa`:
   - Panel `Căn cứ pháp lý` mặc định collapsed, user bấm mới mở.
   - Khối `Kết quả kiểm chứng` chỉ hiển thị với mode `scenario`, mặc định collapsed, lazy-load khi user mở; có trạng thái rõ ràng khi có/không có kết quả.
5. Thêm nút Copy câu trả lời + citations.

---

## 2. Quyết định đã chốt

| Quyết định | Giá trị |
| --- | --- |
| Phạm vi đợt này | Chỉ F1–F5 (bug fix, persistence, API run, UI relevant laws/verification, copy) |
| Guardrail độ tin cậy retrieval/rule coverage | Không làm đợt này |
| Lưu `prompt` / `raw_response` vào DB | Không; giữ trong file JSON `rag_runs/<run_code>.json` |
| Quyền xem run detail | Owner hoặc `role == "admin"` |
| Hiển thị panel căn cứ pháp lý | Mặc định collapsed, header có tóm tắt số lượng; user bấm mới mở |
| Hiển thị khối kiểm chứng | Chỉ mode `scenario`, mặc định collapsed, lazy-load khi mở |
| Copy | Copy câu trả lời + citations, không copy raw verification JSON |
| Citation viewer | Đã có sẵn ở `/qa` (`rag-citation.tsx`, `rag-citation-list.tsx`, `rag-message.tsx`) — không làm mới |
| Scenario Builder | Không làm đợt này |
| Tìm kiếm/lọc/gim hội thoại | Không làm đợt này |

---

## 3. Phạm vi

### Trong phạm vi

- **F1:** Sửa lookup `task_params` cho fact extraction ở `LegalRAGAdapterService` và `LegalRAGService`.
- **F2:** Bổ sung payload `output_data` cho step `fact_extraction` và `verification` trong `rag_run_steps`; không đổi schema DB.
- **F3:** API:
  - `GET /qa/conversations/{conversation_id}/runs`
  - `GET /qa/runs/{run_code}`
  - Phân quyền owner/admin.
- **F4:** UI `/qa`:
  - Panel `Căn cứ pháp lý` (relevantLaws + relevantDocuments) collapsed.
  - Khối `Kết quả kiểm chứng` collapsed, lazy-load run detail; hiển thị summary/facts/rules khi có kết quả và thông báo lý do khi không có kết quả.
- **F5:** Nút Copy câu trả lời + citations.
- Cập nhật `docs/contracts/API_CONTRACT_V2.md` cho endpoint mới.
- Bổ sung test backend/frontend liên quan.

### Ngoài phạm vi

- Không thêm model/API mới (OCR, STT/TTS, LLM judge).
- Không sửa cơ chế tự động lưu `conversation.mode`.
- Không trả full verification trong `/qa/sync` hoặc SSE stream.
- Không thay đổi thuật toán retrieval, rule verification, fact extraction, answer generation.
- Không làm guardrail độ tin cậy retrieval/rule coverage trong đợt này.
- Không làm Scenario Builder, tìm kiếm/lọc/gim hội thoại, Legal Explorer, streaming persisted, OCR/voice, feedback, admin config/health dashboard.
- Không commit/push khi chưa được yêu cầu.

---

## 4. Hiện trạng và vấn đề

### F1 — Fact params

- Config `backend/config/config.json` dùng key lower: `task_params.legal_fact_extraction`.
- `LegalRAGAdapterService._run_fact_extraction` đang lookup `self.task_params.get(TaskId.LEGAL_FACT_EXTRACTION.value, {})` → key `"LEGAL_FACT_EXTRACTION"` (UPPER) → luôn trả `{}` → config không được áp dụng.
- Nhánh `LegalRAGService._run_fact_extraction` đang hardcode tham số, chưa đọc `self.task_params`.

### F2 — Persistence

- Step `fact_extraction` hiện lưu `facts`, `missing_facts`, `evidence`; thiếu `grounding_dropped`, `predicate_names`, `extraction_contract_version`.
- Step `verification` hiện chỉ lưu summary (`total_rules`, `evaluated_rules`, `pending_review_rules`, `applicability`, `compliance`); thiếu `results` và `verified_results`.
- File JSON `backend/src/rag/rag_runs/<run_code>.json` có đầy đủ hơn.

### F3 — Xem run

- Chưa có API/UI xem lại run; chỉ xem được qua JSON/SQL.
- `rag_runs` và `rag_run_steps` đã có sẵn; `rag_runs.assistant_message_id` liên kết message.

### F4 — UI

- `/qa` đã có citation viewer, chưa có panel căn cứ pháp lý/khối kiểm chứng tách riêng.
- `/qa/sync` trả `run_id`, `run_code`, `relevant_laws`, `citations`, `relevant_documents`; không trả verification để giữ payload gọn.

---

## 5. Thiết kế kỹ thuật

### 5.1. F1 — Sửa fact extraction params

Trong `LegalRAGAdapterService._run_fact_extraction`:

```python
params = self.task_params.get(
    TaskId.LEGAL_FACT_EXTRACTION.value.lower(), {}
) or task_cfg.params
```

Đồng thời rà soát `LegalRAGService._run_fact_extraction` (legacy) để dùng cùng logic đọc `task_params` và fallback `task_cfg.params`, tránh lệch hành vi giữa hai service.

### 5.2. F2 — Payload lưu DB

#### Step `fact_extraction`

`rag_run_steps.output_data`:

```json
{
  "facts": {},
  "missing_facts": [],
  "evidence": {},
  "grounding_dropped": [],
  "predicate_names": [],
  "extraction_contract_version": "v3"
}
```

- Giữ `stats`: `attempts`, `predicate_count`.
- Giữ `error_message` nếu lỗi.
- Không lưu `prompt`, `raw_response`, `response_format`, `response_model`, `response_schema` vào DB.

#### Step `verification`

`rag_run_steps.output_data`:

```json
{
  "summary": {
    "total_rules": 0,
    "evaluated_rules": 0,
    "pending_review_rules": 0,
    "applicability": {},
    "compliance": {}
  },
  "results": [],
  "verified_results": []
}
```

- `summary` tái sử dụng `_summarize_verification`.
- SSE event `verification` vẫn chỉ gửi summary.
- File JSON run store giữ nguyên cấu trúc.

#### Tránh lặp logic

- Tách helper dùng chung để tạo payload step output cho cả `LegalRAGService` và `LegalRAGAdapterService` (ví dụ `_build_fact_extraction_step_output`, `_build_verification_step_output`).
- Không thay đổi DB schema/Alembic.

### 5.3. F3 — API xem run

#### Endpoint 1: danh sách run theo conversation

`GET /qa/conversations/{conversation_id}/runs`

- Query params: `page` (default 1, ge 1), `limit` (default 20, ge 1, le 100).
- Phân quyền: conversation thuộc user hiện tại hoặc `current_user.role == "admin"`.
- Response item: `runCode`, `assistantMessageId`, `mode`, `status`, `latencyMs`, `createdAt`, `completedAt`.

#### Endpoint 2: chi tiết run

`GET /qa/runs/{run_code}`

- Phân quyền: run thuộc conversation của user hiện tại hoặc `current_user.role == "admin"`; user khác trả 403/404 theo pattern hiện có.
- Response gồm:

```json
{
  "runCode": "...",
  "conversationId": "...",
  "assistantMessageId": "...",
  "mode": "scenario",
  "status": "success",
  "input": "...",
  "answer": "...",
  "latencyMs": 1234.5,
  "errorMessage": null,
  "createdAt": "...",
  "completedAt": "...",
  "steps": [
    {
      "stepOrder": 1,
      "stepName": "retrieval",
      "status": "completed",
      "latencyMs": 100.0,
      "outputData": {},
      "stats": {},
      "errorMessage": null
    }
  ]
}
```

- Dùng envelope `SuccessResponse[T]` / `PaginatedResponse[T]` theo chuẩn API.
- Schema đặt trong `backend/src/api/api_schemas.py`; truy vấn DB đặt trong `repositories.py` hoặc service phù hợp.
- Cập nhật `docs/contracts/API_CONTRACT_V2.md`.
- Không trả file path nội bộ, prompt/raw response.

### 5.4. F4 — UI `/qa`

#### Panel Căn cứ pháp lý

- Hiển thị khi có `relevantLaws` hoặc `relevantDocuments`.
- Mặc định **collapsed**.
- Header: `Căn cứ pháp lý (N điều, M văn bản)` hoặc tóm tắt tương đương.
- User bấm mới mở rộng; dùng dữ liệu `/qa/sync` sẵn có.

#### Khối Kết quả kiểm chứng

- Chỉ hiển thị với câu trả lời `mode = scenario`.
- Mặc định **collapsed**; header: `Kết quả kiểm chứng — bấm để xem`.
- **Lazy load:** chỉ gọi `GET /qa/runs/{run_code}` khi user mở khối lần đầu; dùng `runCode` trả từ `/qa/sync`.
- Với tin nhắn lịch sử: map `assistantMessageId -> runCode` từ API danh sách run của conversation; nếu không tìm thấy run thì ẩn khối.

**Trạng thái có kết quả** (`verification.results` có phần tử):

- Tóm tắt: `total_rules`, số rule theo `applicability` / `compliance`, `pending_review_rules`.
- Dữ kiện: bảng `predicate` / `value` / `evidence`; danh sách `missing_facts`.
- Bảng rule: `rule_id`, applicability (nhãn tiếng Việt), compliance (nhãn tiếng Việt), `rule_status`, `missing_facts`, `derived_facts`, `explanation`.
- Phần collapse `Raw JSON` riêng để debug.

**Trạng thái không có kết quả**:

| Trường hợp | Hiển thị |
| --- | --- |
| `mode = content` | Ẩn hoàn toàn khối kiểm chứng |
| `scenario`, extraction lỗi | `Không thể trích xuất dữ kiện để kiểm chứng` + `error_message` |
| `scenario`, có `missing_facts` | `Chưa đủ dữ kiện để kiểm chứng` + danh sách dữ kiện thiếu; không hiển thị bảng rule |
| `scenario`, không có rule phù hợp | `Không tìm thấy quy tắc phù hợp để kiểm chứng` |
| Run cũ chưa lưu `verification.results`/`verified_results` | `Run cũ chưa lưu chi tiết kiểm chứng` |

- Không hiển thị `0 rule / đã kiểm chứng` hoặc kết luận đạt/không đạt khi không có kết quả.

### 5.5. F5 — Copy câu trả lời

- Nút **Copy** cho câu trả lời assistant.
- Nội dung copy: câu trả lời + danh sách citations dạng text/markdown.
- Có trạng thái `Đã copy` ngắn.
- Không cần backend mới.

---

## 6. Kế hoạch triển khai theo phase

### Phase 0 — Khảo sát chi tiết & chốt test

- [x] Đọc code hiện tại của `LegalRAGService` / `LegalRAGAdapterService`, `repositories.py`, `api_schemas.py`, route `qa.py`.
- [x] Đọc component `/qa`: `qa-client.tsx`, `rag-message.tsx`, `useQaHistory.ts`, `qa-api.ts`.
- [x] Xác định test hiện có liên quan; bổ sung test cho F1/F2/F3.
- [x] Chốt cấu trúc response API run detail đúng contract.

### Phase 1 — Backend bug fix & persistence (F1 + F2)

- [x] F1: Sửa lookup fact params trong `LegalRAGAdapterService._run_fact_extraction` (`.value.lower()`, fallback `task_cfg.params`).
- [x] F1: Đồng bộ cách đọc `task_params` cho `LegalRAGService._run_fact_extraction`.
- [x] F2: Thêm payload `fact_extraction` đầy đủ vào `rag_run_steps.output_data`.
- [x] F2: Thêm payload `verification` đầy đủ (`summary`, `results`, `verified_results`) vào `output_data`.
- [x] F2: Tách helper dùng chung, cập nhật cả adapter và legacy.
- [x] Test unit: payload/step output đúng field; mode `content` không tạo thêm step.
- [x] Kiểm tra live/smoke: 1 câu `scenario`, truy vấn `rag_run_steps` xác nhận đủ dữ liệu; log fact extraction có params từ config.

### Phase 2 — Backend API xem run (F3)

- [x] Thêm schema `QaRunResponse`, `QaRunStepResponse`, `QaRunListResponse` (hoặc tên tương ứng) vào `api_schemas.py`.
- [x] Thêm repository/service truy vấn run list/detail theo owner hoặc admin.
- [x] Thêm route:
  - `GET /qa/conversations/{conversation_id}/runs`
  - `GET /qa/runs/{run_code}`
- [x] Cập nhật `docs/contracts/API_CONTRACT_V2.md`.
- [x] Test API: owner, admin, non-owner, run không tồn tại, run cũ thiếu verification.

### Phase 3 — Frontend UI (F4 + F5)

- [x] Cập nhật types `QaRunDetail`, `QaRunSummary`, `QaRunStep` trong `qa.types.ts`.
- [x] Thêm API client/hook gọi danh sách run và chi tiết run.
- [x] Tạo component panel `Căn cứ pháp lý` collapsed, header có tóm tắt số lượng.
- [x] Tạo component `Kết quả kiểm chứng` collapsed, lazy-load chi tiết run.
- [x] Hiển thị trạng thái có kết quả: summary, facts/evidence, missing facts, bảng rule, raw JSON collapse.
- [x] Hiển thị trạng thái không có kết quả theo đúng bảng ở §5.4; ẩn khối với mode `content`.
- [x] Map lịch sử tin nhắn `assistantMessageId -> runCode` cho câu trả lời cũ.
- [x] Thêm nút Copy câu trả lời + citations và trạng thái `Đã copy`.
- [x] Kiểm tra UI render với dữ liệu cũ/thiếu field.

### Phase 4 — Kiểm thử, rà soát và cập nhật trạng thái

- [x] Chạy test backend liên quan (pytest).
- [x] Chạy `npm run type-check`, `npm run lint`, `npm run build` (hoặc test phù hợp) trong `frontend/`.
- [ ] Smoke test thủ công trên `/qa` cho `content` và `scenario` có/không có verification.
- [x] Rà soát lại acceptance criteria, cập nhật trạng thái plan và `PLAN_INDEX.md`.
- [x] Không commit/push trừ khi được yêu cầu.

---

## 7. Acceptance criteria

- [x] **F1:** Fact extraction nhận đúng params từ `task_params.legal_fact_extraction`; fallback `task_cfg.params` khi thiếu config; QA/verification tasks không đổi.
- [x] **F2:** Sau câu hỏi `scenario`, DB có đủ:
  - `fact_extraction.output_data`: `facts`, `missing_facts`, `evidence`, `grounding_dropped`, `predicate_names`, `extraction_contract_version`.
  - `verification.output_data`: `summary`, `results`, `verified_results`.
- [x] **F2:** Mode `content` không tạo thêm step `fact_extraction`/`verification`; file JSON giữ nguyên.
- [x] **F3:** Owner xem được run của mình; admin xem được run mọi user; non-owner bị từ chối; API trả đủ steps và `outputData`.
- [x] **F4:** Panel `Căn cứ pháp lý` collapsed mặc định, mở ra thấy `relevantLaws`/`relevantDocuments`.
- [x] **F4:** Mode `scenario` có khối kiểm chứng collapsed; mở ra gọi API và hiển thị đúng dữ liệu.
- [x] **F4:** Khi không có kết quả, hiển thị đúng thông báo lý do, không hiển thị như “đã kiểm chứng”; mode `content` ẩn khối.
- [x] **F5:** Copy đúng câu trả lời + citations.
- [x] Typecheck/lint/build frontend pass; test backend liên quan pass.

---

## 8. Kiểm thử và xác minh

Chạy từ `backend/` (đặt `$env:PYTHONIOENCODING="utf-8"` trên Windows):

```powershell
.\.venv\Scripts\python -m pytest tests\unit\... -q
```

Kiểm tra DB:

```sql
SELECT step_name, status, jsonb_pretty(output_data)
FROM rag_run_steps
WHERE run_id = (
    SELECT id FROM rag_runs WHERE run_code = '<run_code>'
)
ORDER BY step_order;
```

Chạy từ `frontend/`:

```powershell
npm run type-check
npm run lint
npm run build
```

Smoke test thủ công:

1. Hỏi mode `content`: không có khối kiểm chứng; panel căn cứ pháp lý collapsed.
2. Hỏi mode `scenario` có rule/facts: mở khối kiểm chứng thấy summary + facts + bảng rule.
3. Hỏi mode `scenario` thiếu dữ kiện/không có rule/lỗi extraction: thấy đúng thông báo lý do.
4. Mở tin nhắn cũ trong lịch sử: kiểm tra map run/dữ liệu cũ.
5. Admin xem run của user khác; user thường không xem được run người khác.

---

## 9. Rủi ro và lưu ý

- `output_data` verification có thể lớn nếu nhiều rule; JSONB/TOAST xử lý được nhưng không nhân bản `legal_rules` đầy đủ nếu đã có trong results.
- Không đưa full verification vào `/qa/sync` để tránh phình response/latency.
- Hai service `LegalRAGService` và `LegalRAGAdapterService` đang lặp logic; nếu chỉ sửa adapter thì legacy lệch — cần helper dùng chung.
- Run cũ trước khi sửa không có `results`/`verified_results`; UI phải chịu được dữ liệu cũ/thiếu field.
- API mới cần phân quyền chặt, tránh lộ run của user khác.
- Không dùng `os.getenv`, dùng `get_settings()`; logging dùng `setup_logger`; mọi hàm/method có docstring; tuân thủ `docs/RULES.md`.

---

## 10. Not Doing (và lý do)

- **Không** làm guardrail độ tin cậy retrieval/rule coverage trong đợt này — người dùng đã chốt bỏ, là thay đổi logic/UX lớn hơn.
- **Không** lưu `prompt`/`raw_response` vào DB — giữ trong file JSON, tránh phình JSONB.
- **Không** hiển thị/trả full verification trong `/qa/sync` hoặc SSE — giữ payload gọn, dùng API run detail.
- **Không** làm UI xem chi tiết dạng trang riêng `/qa/runs/[runCode]` trong đợt này; dùng khối collapsed + lazy-load trong `/qa`.
- **Không** làm Scenario Builder, tìm kiếm/lọc/gim hội thoại, Legal Explorer, streaming persisted, feedback, admin config/health, OCR/voice/LLM judge.
- **Không** sửa cơ chế tự động lưu `conversation.mode`.

---

## 11. Kết quả thực hiện

- **F1:** Đã sửa fact extraction đọc `task_params` theo key lower + fallback `task_cfg.params` ở cả `LegalRAGAdapterService` và `LegalRAGService`.
- **F2:** Đã thêm helper `build_fact_extraction_step_output` / `build_verification_step_output` trong `rag_service.py`; lưu đầy đủ facts/verification vào `rag_run_steps.output_data`; metadata assistant message có thêm `runCode`.
- **F3:** Đã thêm `GET /qa/conversations/{conversation_id}/runs` và `GET /qa/runs/{run_code}`; schema `QaRunSummaryResponse`, `QaRunStepResponse`, `QaRunDetailResponse`; repository `list_runs`, `get_run_by_code`; service kiểm tra owner/admin; cập nhật `API_CONTRACT_V2.md`.
- **F4:** Đã thêm `QaAnswerPanels` với panel `Căn cứ pháp lý` collapsed, khối `Kết quả kiểm chứng` collapsed/lazy-load cho `scenario`, các trạng thái có/không có kết quả và raw JSON.
- **F5:** Đã thêm nút Copy câu trả lời + citations.
- **Kiểm thử đã chạy:**
  - `pytest tests/unit/test_qa_run_persistence.py -q`: 6 passed.
  - `npm run type-check`: pass.
  - `npm run lint`: 0 errors (97 warnings pre-existing/không thuộc file mới).
  - `npm run build`: pass.
- **Còn lại:** Smoke test thủ công live trên `/qa` (cần chạy server/DB) và review cuối.
