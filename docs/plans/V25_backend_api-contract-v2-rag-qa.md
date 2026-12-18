# V25 — Backend/FastAPI triển khai API Contract V2: DB, JWT, sync/stream, history

> Trạng thái: **Đã duyệt**
> Người thực hiện: **@implementer**
> Thời gian thực hiện: 2026-12-17
> Branch: `fea/qa-data`
> Base SHA: `c36c7f33f53bb01ef7b11fb6ca8d1a75aec4fab2`
> Module liên quan: `backend/src/rag/*`, `backend/src/common/*`, `backend/src/api/*`, `backend/alembic/*`, `backend/pyproject.toml`, `backend/.env.example`
> Phạm vi: Triển khai backend FastAPI đúng `docs/contracts/API_CONTRACT_V2.md` và `docs/specs/SPEC-rag-conversation-storage.md`: schema DB `rag_*`, auth JWT, history APIs, `qa/sync`, `qa/stream`; giữ nguyên JSON run store và legacy endpoints.
> Không làm: **không viết tests mới, không sửa test**; không sửa frontend; không sửa Go services; không sửa `gateway/nginx.conf`; không sửa contract; không xóa legacy route/code/bảng Go; không thêm biến `QA_*`; không dùng `LLM_*` cho QA runtime.

---

## 1. Yêu cầu và ràng buộc

### 1.1. Contract & routing

- Nguồn sự thật: `docs/contracts/API_CONTRACT_V2.md`.
- Public path FE gọi qua gateway: `/api/v1/ai/qa/**`.
- Gateway giữ nguyên `location /api/v1/ai/ { proxy_pass http://ai_api/api/v1/; }`; FastAPI internal path vẫn là `/api/v1/qa/**`.
- External REST/SSE dùng **camelCase**; internal Python/DB/run-store JSON dùng **snake_case**.
- SSE event name (`meta`, `step`, `delta`, `done`, `error`) giữ lower-case; giá trị `step` giữ snake_case.
- Envelope: `SuccessResponse` / `Paginated` / `ErrorResponse`; HTTP status phải bằng `statusCode` trong body; 5xx không lộ chi tiết nội bộ.

### 1.2. Database schema

- Repo hiện **chưa có** `backend/src/rag/model_db.py` → tạo mới file này làm **nguồn schema ORM chuẩn** cho 4 bảng `rag_conversations`, `rag_messages`, `rag_runs`, `rag_run_steps`.
- Schema phải khớp chính xác cột/kiểu/ràng buộc/index trong `API_CONTRACT_V2.md` mục 7.2 và `SPEC-rag-conversation-storage.md`:
  - `rag_conversations`: `id`, `user_id`, `title`, `mode`, `created_at`, `updated_at`, `deleted_at`.
  - `rag_messages`: `id`, `conversation_id`, `sender`, `content`, `citations`, `metadata`, `created_at`.
  - `rag_runs`: `id`, `run_code` unique, `conversation_id`, `user_message_id`, `assistant_message_id`, `mode`, `status`, `input_text`, `answer_text`, `config_snapshot`, `latency_ms`, `error_message`, `created_at`, `completed_at`.
  - `rag_run_steps`: `id`, `run_id`, `step_name`, `step_order`, `status`, `input_data`, `output_data`, `stats`, `latency_ms`, `error_message`, `created_at`.
- Không FK cứng sang bảng `users` của Go; không tạo/sửa bảng `users`, `conversations`, `messages`.
- Không lưu `prompt`/raw prompt vào DB; JSON run store vẫn lưu đầy đủ như hiện tại.
- Khi pipeline lỗi giữa chừng vẫn lưu `rag_runs.status = failed` và các `rag_run_steps` đã chạy.

### 1.3. Auth JWT

- FastAPI verify JWT bằng `JWT_SECRET` lấy qua `get_settings()` (không hardcode, không `os.getenv`).
- Thuật toán HS256; claims bắt buộc: `sub`, `user_id`, `role`, `token_type`, `iat`, `exp`.
- Chỉ chấp nhận `token_type == "access"`; `sub == user_id`; `role` ∈ `user|admin`; hết hạn → 401.
- Không gọi Go để introspect token mỗi request.
- Các API cần auth: `/qa/sync`, `/qa/conversations`, `/qa/conversations/{id}/messages`, `DELETE /qa/conversations/{id}`.
- `/qa/stream` không auth, không DB.

### 1.4. Config

- QA runtime dùng đúng nhóm hiện có: `LEGAL_MODEL_NAME`, `LEGAL_BASE_URL`, `LEGAL_API_KEY`.
- `LLM_PROVIDER`, `LLM_MODEL`, `LLM_TEMPERATURE`, `LLM_MAX_OUTPUT_TOKENS`, `LLM_TIMEOUT_SECONDS`, `GEMINI_API_KEY`, `OPENAI_API_KEY` chỉ cho dataset generation offline, không dùng cho QA API.
- Không có `QA_LLM_*`, `QA_OPENAI_*`.
- Thêm cấu hình runtime còn thiếu: `JWT_SECRET`, `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`, `DB_SSLMODE` (cùng PostgreSQL với Go).

### 1.5. Rules code

- Logic nghiệp vụ nằm trong `src/`; routes chỉ nhận request/gọi service.
- Wiring tập trung ở `src/common/container.py`.
- Không dùng `import logging`/`logging.getLogger`; dùng `setup_logger()`.
- Không dùng `os.getenv`; dùng `get_settings()`.
- Mọi class/method Python có docstring; type hints rõ ràng; format `black` line-length 88, `isort` profile black.
- Không thêm comment code trừ khi thực sự cần/được yêu cầu; giữ comment/định danh tiếng Việt nhất quán.
- Không viết test mới, không sửa test trong plan này.

---

## 2. File được phép sửa/tạo

### Backend

- `backend/pyproject.toml` — thêm dependency: `sqlalchemy>=2.0`, `alembic`, `psycopg[binary]`, `PyJWT`.
- `backend/.env.example` — bổ sung mẫu `JWT_SECRET`, `DB_*`; giữ `LEGAL_*`; giữ `LLM_*` ở nhóm dataset generation offline.
- `backend/src/common/setting_config.py` — thêm settings DB/JWT; giữ `legal_*`; không thêm `QA_*`.
- `backend/src/common/security.py` (mới) — verify JWT HS256, parse/validate claims.
- `backend/src/common/container.py` — wiring DB session/repository/auth dependency nếu cần.
- `backend/src/rag/model_db.py` (mới) — SQLAlchemy ORM models 4 bảng `rag_*`; schema chuẩn duy nhất.
- `backend/src/rag/db.py` (mới) — SQLAlchemy engine/session/transaction helper theo settings.
- `backend/src/rag/repositories.py` (mới) — repository conversation/message/run/step; query tránh N+1.
- `backend/src/rag/rag_service.py` — bổ sung hook/cấu trúc lưu step/message/run cho sync; giữ stream và legacy behavior tương thích.
- `backend/src/rag/rag_run_store.py` — giữ ghi JSON đầy đủ; chỉ sửa nếu cần lấy `run_code`/metadata mà không phá format hiện tại.
- `backend/src/api/api_schemas.py` — Pydantic request/response models camelCase cho QA; envelope `statusCode`; models `RagCitation`, `RelevantDocument`, `RagConversation`, `RagMessage`, `QaSyncRequest`, `QaSyncResult`, `QaStreamRequest`, step/event types.
- `backend/src/api/responses.py` — helper envelope camelCase nếu cần.
- `backend/src/api/dependencies.py` — dependency auth JWT, DB session, service.
- `backend/src/api/routes/qa.py` — thêm routes mới; giữ legacy routes không xóa.
- `backend/src/api/server.py` — chỉ sửa nếu cần đăng ký dependency/exception handler cho QA; không đổi middleware ngoài phạm vi.
- `backend/alembic.ini` (mới), `backend/alembic/env.py` (mới), `backend/alembic/versions/*_create_rag_tables.py` (mới) — migration 4 bảng `rag_*`.

Không sửa: `backend/tests/**`, `services/**`, `gateway/**`, `docs/contracts/**`, `frontend/**`.

---

## 3. Phases / Tasks

### Phase 1 — Dependency, config, schema DB, Alembic

- [ ] Thêm dependencies vào `backend/pyproject.toml`; cài lại editable nếu môi trường cần.
- [ ] Thêm settings `db_*`, `jwt_secret` vào `setting_config.py`; giữ nguyên `legal_*`; `LLM_*` không dùng cho QA.
- [ ] Tạo `backend/src/rag/model_db.py` với đúng 4 model/bảng, cột, kiểu, FK, unique, index theo contract; dùng UUID/JSONB/TIMESTAMPTZ đúng PostgreSQL.
- [ ] Tạo `backend/src/rag/db.py` tạo engine/session từ settings; không hardcode DSN/password.
- [ ] Tạo Alembic config/env/migration tạo 4 bảng `rag_*`; không đụng bảng Go.
- [ ] Cập nhật `.env.example` với `JWT_SECRET`, `DB_*`, `LEGAL_*`; không ghi secret thật.

### Phase 2 — Auth JWT cho FastAPI

- [ ] Viết `src/common/security.py`: decode/verify HS256 bằng `JWT_SECRET`, kiểm tra `exp`, `token_type == "access"`, `sub == user_id`, `role` hợp lệ; lỗi trả exception 401 rõ ràng.
- [ ] Viết dependency auth trong `src/api/dependencies.py`: đọc `Authorization: Bearer`, trả user context (`user_id`, `role`).
- [ ] Không gọi Go; không dùng `os.getenv`; logger dùng `setup_logger`.
- [ ] Bảo đảm lỗi auth trả envelope `ErrorResponse` camelCase, HTTP status = `statusCode`.

### Phase 3 — Repository & History APIs

- [ ] `repositories.py`: tạo conversation, lấy conversation theo id + owner, list conversations theo user (phân trang, sort `updated_at desc`, lọc `deleted_at is null`), list messages theo conversation (phân trang, sort `created_at asc`), soft delete conversation.
- [ ] Query không N+1: dùng `selectinload`/batch/`IN`; không lazy-load trong vòng lặp; list messages trả citations từ cột JSONB `rag_messages.citations`.
- [ ] Thêm endpoints internal FastAPI:
  - `GET /api/v1/qa/conversations`
  - `GET /api/v1/qa/conversations/{id}/messages`
  - `DELETE /api/v1/qa/conversations/{id}`
- [ ] Auth bắt buộc; kiểm tra owner (403) / không tồn tại (404); soft delete; response `Paginated`/Success camelCase.

### Phase 4 — Sync endpoint & persistence

- [ ] Thêm `POST /api/v1/qa/sync` (internal FastAPI) yêu cầu auth.
- [ ] Request nhận `input` (1–5000), `mode` (`content|scenario`), `conversationId` optional.
- [ ] Nếu không có `conversationId` → tạo `rag_conversations` mới cho `userId`; nếu có → kiểm tra tồn tại/owner (404/403).
- [ ] Tạo `rag_runs` trạng thái `running`; chạy pipeline; ghi `rag_run_steps` theo `step_order` cho các bước đã chạy, kể cả khi lỗi giữa chừng.
- [ ] Lưu `rag_messages` sender `user` + `assistant`; cập nhật run `success/failed`, `answer_text`, `latency_ms`, `completed_at`; cập nhật `updated_at` conversation.
- [ ] Không lưu prompt/raw prompt vào DB; vẫn ghi JSON run store đầy đủ như hiện tại.
- [ ] Response `result` camelCase đúng contract: `conversationId`, `userMessageId`, `assistantMessageId`, `runId`, `runCode`, `mode`, `answer`, `relevantLaws`, `citations`, `relevantDocuments`, `usage`.
- [ ] Lỗi pipeline: persist run/steps failed + JSON; trả `ErrorResponse` 500/502, không trả answer dở dang.
- [ ] Giữ legacy `/qa/ask/sync` hoạt động, không xóa route cũ.

### Phase 5 — Stream endpoint & SSE contract

- [ ] Thêm `POST /api/v1/qa/stream` (internal) không auth, không DB, chỉ ghi JSON run store.
- [ ] SSE event: `meta`, `step`, `delta`, `done`, `error`; payload keys camelCase; `step` value snake_case; `done` có `answer`, `citations`, `relevantLaws`, `relevantDocuments`, `usage`.
- [ ] Giữ legacy `/qa/test` hoạt động tương thích; không xóa route cũ.
- [ ] Đảm bảo lỗi stream trả event `error` đúng contract, không lộ chi tiết nội bộ.

### Phase 6 — Serialization, envelope, tài liệu môi trường

- [ ] Cập nhật `api_schemas.py`/`responses.py`: alias camelCase cho external; internal vẫn snake_case; `statusCode` trong body; error schema.
- [ ] Giữ tương thích các endpoint hiện có khác trong `src/api/routes/*` nếu bị ảnh hưởng bởi envelope alias.
- [ ] Không sửa contract; ghi chú nếu phát hiện điểm lệch contract để reviewer xử lý.

### Phase 7 — Verify & review handoff

- [ ] Chạy verify commands bên dưới; không tạo test mới.
- [ ] Tự soát diff đúng file được phép; báo cáo các phần chưa chạy được do thiếu PostgreSQL/Alembic.
- [ ] Giao `@reviewer` kiểm tra: contract API, schema `model_db.py`, auth JWT, persistence sync/stream, không N+1, RULES code, docstring/comment, không sửa test/Go/gateway.

---

## 4. Tiêu chí nghiệm thu

- [ ] `backend/src/rag/model_db.py` tồn tại và là schema chuẩn duy nhất cho 4 bảng `rag_*`, khớp contract/spec.
- [ ] Có migration Alembic tạo đúng 4 bảng; không sửa bảng Go.
- [ ] Auth JWT verify đúng secret/claims; chỉ access token; API cần auth trả 401/403 đúng; API stream không cần auth.
- [ ] History APIs trả đúng dữ liệu theo owner, phân trang, sort, soft delete; tránh N+1.
- [ ] Sync tạo conversation/message/run/steps đúng contract; lưu steps cả khi lỗi; không lưu prompt vào DB; JSON run store đầy đủ.
- [ ] Stream không ghi DB, chỉ ghi JSON; SSE payload camelCase, step value snake_case.
- [ ] Response/request external camelCase đúng contract; step enum đúng; envelope HTTP status = `statusCode`.
- [ ] Legacy endpoints `/qa/test`, `/qa/ask/sync` vẫn tồn tại.
- [ ] Không sửa/không tạo test; không sửa Go/gateway/frontend/contract.
- [ ] Tuân thủ RULES: logic trong `src/`, wiring container, `get_settings()`, `setup_logger()`, docstring, format black/isort.
- [ ] `@reviewer` trả verdict PASS; nếu FAIL quay lại sửa.

---

## 5. Verify commands

Chạy từ `backend/`:

```powershell
$env:PYTHONIOENCODING="utf-8"

# Kiểm tra cú pháp/import
.\.venv\Scripts\python.exe -m compileall src

# Chỉ chạy test hiện có, KHÔNG tạo/sửa test
.\.venv\Scripts\python.exe -m pytest tests -q

# Format check (nếu dependency đã cài)
.\.venv\Scripts\python.exe -m black --check src
.\.venv\Scripts\python.exe -m isort --check-only src
```

Từ repo root:

```powershell
git diff --check
```

Migration (chỉ chạy khi PostgreSQL đã cấu hình):

```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
```