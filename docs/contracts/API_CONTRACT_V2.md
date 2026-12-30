# API Contract V2 — Legal AI

> Phiên bản: **V2**
> Trạng thái: **Đã duyệt**
> Cập nhật: 2026-12-17
> Phạm vi: Hợp đồng chính thức giữa **Frontend (Next.js)**, **FastAPI Backend** và **Go Services**.
> Là nguồn sự thật duy nhất cho endpoint, field, kiểu dữ liệu, SSE event và database schema.
>
> Base URL: `http://localhost:8080`
> API prefix: `/api/v1`
> Quy ước: **external API dùng camelCase**, internal Python/DB dùng snake_case.
> Không xóa code/file cũ. Các phần Go/FE cũ không còn dùng được đánh dấu `legacy`, không xóa.

---

## 0. Kiến trúc routing

| Public path (FE gọi) | Gateway | Service |
|---|---|---|
| `/api/v1/ai/qa/*` | Rewrite `/api/v1/ai/` → `/api/v1/` | FastAPI |
| `/api/v1/auth/*` | Proxy nguyên path | Go Services |
| `/api/v1/user/*` | Proxy nguyên path | Go Services |
| `/api/v1/admin/*` | Proxy nguyên path | Go Services |
| `/api/v1/health` | Proxy nguyên path | Go Services |
| `/api/v1/chat/*` | Proxy nguyên path | Go Services — legacy, FE không dùng |

Quy tắc:

- Gateway giữ nguyên như hiện tại:
  ```nginx
  location /api/v1/ai/ {
      proxy_pass http://ai_api/api/v1/;
  }
  ```
- FE gọi FastAPI qua public path `/api/v1/ai/qa/**`.
- FastAPI nội bộ vẫn dùng `/api/v1/qa/**` (do gateway strip prefix `/ai`).
- Khi gọi trực tiếp FastAPI tại `http://localhost:8090` (Swagger), dùng internal path `/api/v1/qa/**`.
- Go vẫn giữ nguyên code chat/retrieval/auth; không xóa module, route hay bảng cũ.
- FE gọi trực tiếp FastAPI qua gateway cho RAG; không đi qua Go proxy.

---

## 1. Envelope chung

### 1.1. Success

```json
{
  "success": true,
  "statusCode": 200,
  "message": "Thao tác thành công",
  "result": {}
}
```

### 1.2. Paginated

```json
{
  "success": true,
  "statusCode": 200,
  "message": "Lấy danh sách thành công",
  "result": [],
  "pagination": {
    "total": 100,
    "page": 1,
    "limit": 20,
    "totalPages": 5
  }
}
```

### 1.3. Error

```json
{
  "success": false,
  "statusCode": 400,
  "message": "Dữ liệu đầu vào không hợp lệ",
  "path": "/api/v1/ai/qa/sync",
  "errors": ["input: String should have at least 1 character"]
}
```

Quy tắc:

- HTTP status luôn bằng `statusCode` trong body.
- `5xx` không lộ chi tiết nội bộ, stack trace, prompt hoặc raw LLM response.
- Thời gian dùng ISO-8601 UTC, ví dụ `2026-12-17T10:00:00Z`.
- `id` là UUID dạng chuỗi.
- FastAPI serialize external response bằng camelCase; internal Python/DB vẫn snake_case.

### 1.4. Mã lỗi

| statusCode | Ý nghĩa |
|---|---|
| 400 | Business validation sai |
| 401 | Thiếu/sai/hết hạn access token |
| 403 | Không đủ quyền hoặc không phải chủ sở hữu |
| 404 | Không tìm thấy tài nguyên |
| 409 | Trùng dữ liệu (email/username…) |
| 422 | Request body sai schema |
| 500 | Lỗi hệ thống |
| 502 | Lỗi kết nối AI provider/backend |

---

## 2. Xác thực & JWT

### 2.1. Nguyên tắc

- Go Services phát hành access token/refresh token.
- FastAPI xác thực JWT bằng cùng secret với Go, lấy từ `JWT_SECRET` qua `get_settings()`.
- Không hardcode secret, không đọc key từ file trong code, không commit `.env`.
- FastAPI không gọi Go mỗi request để introspect token.
- FastAPI chỉ chấp nhận token có `token_type = "access"`; token `refresh` bị từ chối.

### 2.2. JWT claims chuẩn

Header:

| Field | Giá trị |
|---|---|
| `alg` | `HS256` |
| `typ` | `JWT` |

Payload:

| Claim | Kiểu | Bắt buộc | Mô tả |
|---|---|---|---|
| `sub` | string UUID | Có | User ID, trùng `user_id` |
| `user_id` | string UUID | Có | User ID |
| `role` | `"user" \| "admin"` | Có | Vai trò |
| `token_type` | `"access" \| "refresh"` | Có | Loại token |
| `iat` | number | Có | Issued at |
| `exp` | number | Có | Expiration |

Quy tắc:

- `sub` và `user_id` phải khớp; nếu lệch → 401.
- `role` phải là `user` hoặc `admin`.
- `exp` hết hạn → 401.
- Endpoint auth dùng header `Authorization: Bearer <accessToken>`.
- Refresh token nằm trong cookie `refreshToken` (HttpOnly, SameSite=Lax, Path=/).

---

## 3. Kiểu dữ liệu dùng chung

### 3.1. User

```ts
interface User {
  id: string;
  email: string;
  username: string;
  fullName: string | null;
  avatarUrl: string | null;
  role: 'user' | 'admin';
  isActive: boolean;
  createdAt: string;
  updatedAt: string;
}
```

Không trả `passwordHash` trong bất kỳ response nào.

### 3.2. AuthResult

```ts
interface AuthResult {
  accessToken: string;
  user: User;
}
```

### 3.3. RagMode

```ts
type RagMode = 'content' | 'scenario';
```

### 3.4. RagCitation

```ts
interface RagCitation {
  citationId: number;
  nodeId: string;
  documentId: string;
  documentName: string | null;
  parentId: string | null;
  title: string | null;
  citation: string;
  content: string;
}
```

Không trả metadata retrieval nội bộ như `labels`, `source_article_id`, `granularity`, `relation_type`, `relation_direction`, `hop`, `via_node_id`, `rank`.

### 3.5. RelevantDocument

```ts
interface RelevantDocument {
  documentId: string;
  documentName: string | null;
  number: string | null;
  title: string | null;
  citation: string | null;
  effectiveFrom: string | null;
  status: string | null;
}
```

### 3.6. RagConversation

```ts
interface RagConversation {
  id: string;
  userId: string | null;
  title: string;
  mode: RagMode;
  createdAt: string;
  updatedAt: string;
}
```

### 3.7. RagMessage

```ts
type RagMessageSender = 'user' | 'assistant';

interface RagMessage {
  id: string;
  conversationId: string;
  sender: RagMessageSender;
  content: string;
  citations: RagCitation[] | null;
  metadata: Record<string, unknown> | null;
  createdAt: string;
}
```

### 3.8. RagUsage

```ts
interface RagUsage {
  latencyMs: number;
}
```

### 3.9. QaConversationCreateRequest

```ts
interface QaConversationCreateRequest {
  title?: string;   // optional, default "Cuộc trò chuyện mới", trim, 1–255 ký tự nếu truyền
  mode?: RagMode;   // optional, default "content" — mode khởi tạo/mặc định
}
```

### 3.10. QaConversationUpdateRequest

```ts
interface QaConversationUpdateRequest {
  title: string; // bắt buộc, trim trước khi lưu, 1–255 ký tự
}
```

- `title` rỗng hoặc chỉ toàn khoảng trắng → `422 VALIDATION_ERROR`.

---

## 4. API — Go Auth Service (active)

### 4.1. Auth

#### `POST /api/v1/auth/register` — 201

Request:

```json
{
  "email": "a@b.com",
  "username": "alice",
  "password": "Secret123",
  "fullName": "Alice"
}
```

- `email`: bắt buộc, email hợp lệ, unique.
- `username`: bắt buộc, 3–50 ký tự, unique.
- `password`: bắt buộc, tối thiểu 8 ký tự.
- `fullName`: tùy chọn.

Response `result`: `AuthResult`; đồng thời set cookie `refreshToken`.
Lỗi: `409` nếu email/username tồn tại; `422` nếu sai schema.

#### `POST /api/v1/auth/login` — 200

Request:

```json
{ "username": "alice", "password": "Secret123" }
```

Response `result`: `AuthResult`; set cookie `refreshToken`.
Lỗi: `401` nếu sai thông tin.

#### `POST /api/v1/auth/refresh` — 200

Không body; đọc cookie `refreshToken`.

Response `result`:

```json
{ "accessToken": "..." }
```

Lỗi: `401` nếu cookie thiếu/sai/hết hạn.

#### `POST /api/v1/auth/logout` — 200

Xóa cookie `refreshToken`.
Response `result`: `null`.

#### `GET /api/v1/auth/me` — 200

Cần Bearer.
Response `result`: `User`.

### 4.2. User / Profile

#### `PUT /api/v1/user/profile` — 200

Cần Bearer. Request optional, ít nhất 1 trường:

```json
{ "fullName": "Alice Nguyễn", "avatarUrl": "https://..." }
```

Response `result`: `User`.

#### `PUT /api/v1/user/password` — 200

Cần Bearer.

```json
{ "oldPassword": "Secret123", "newPassword": "NewSecret456" }
```

Lỗi: `400` nếu `oldPassword` sai.
Response `result`: `null`.

### 4.3. Admin

Cần Bearer + role `admin`; ngược lại `403`.

#### `GET /api/v1/admin/users` — 200

Query: `page`, `limit`, `search?`.
Response: `Paginated<User>`.

#### `PUT /api/v1/admin/users/:id/status` — 200

```json
{ "isActive": false }
```

Response `result`: `User`.
Lỗi: `404` nếu không có user.

#### `GET /api/v1/admin/analytics` — 200

Response `result`:

```json
{
  "totalUsers": 120,
  "totalConversations": 340,
  "totalQuestions": 1500,
  "totalMessages": 1800,
  "userMessages": 1500,
  "botMessages": 300
}
```

### 4.4. Health

#### `GET /api/v1/health` — 200

Không cần auth.

Response `result`:

```json
{
  "status": "healthy",
  "time": "ok"
}
```

---

## 5. API — FastAPI RAG Service (active)

> Public path FE gọi: `/api/v1/ai/qa/**`
> Internal FastAPI path: `/api/v1/qa/**`

### 5.1. Stream debug/test

**Public:** `POST /api/v1/ai/qa/stream`
**Internal FastAPI:** `POST /api/v1/qa/stream`

- Auth: **Không cần auth**
- Response: `text/event-stream` (SSE)
- Side effect: **Chỉ ghi file JSON run store** `rag_runs/<run_code>.json`
- **Không ghi database**

Request:

```json
{
  "input": "Người 14 tuổi gây thiệt hại thì ai phải bồi thường?",
  "mode": "scenario"
}
```

| Field | Kiểu | Bắt buộc | Mặc định | Ghi chú |
|---|---|---|---|---|
| `input` | string | Có | — | 1–5000 ký tự, trim trước khi xử lý |
| `mode` | `RagMode` | Không | `content` | `content` \| `scenario` |

SSE events:

| Event | Khi nào | Data |
|---|---|---|
| `meta` | Đầu pipeline | `{ "mode": RagMode }` |
| `step` | Mỗi bước pipeline | `{ "step": StepName, "status": StepStatus, "data": Record<string, unknown> }` |
| `delta` | Có token/câu trả lời | `{ "text": string }` |
| `done` | Kết thúc thành công | `{ "answer": string, "citations": RagCitation[], "relevantLaws": RagCitation[], "relevantDocuments": RelevantDocument[], "usage": RagUsage }` |
| `error` | Lỗi pipeline | `{ "errorCode": string, "message": string, "runId": string \| null }` |

Quy ước:

- SSE event name: lower-case (`meta`, `step`, `delta`, `done`, `error`).
- JSON key trong `data`: **camelCase**.
- Giá trị `step`: giữ **snake_case**.

```ts
type StepName =
  | 'retrieval'
  | 'rule_retrieval'
  | 'fact_extraction'
  | 'verification'
  | 'generation';

type StepStatus =
  | 'started'
  | 'running'
  | 'completed'
  | 'failed'
  | 'skipped';
```

Payload `step.data`:

- `retrieval`:

```json
{
  "relevantLaws": [],
  "relevantDocuments": []
}
```

- `rule_retrieval`:

```json
{
  "relevantLawCount": 0,
  "articleCount": 0,
  "ruleCount": 0,
  "ruleIds": [],
  "pendingRuleIds": [],
  "truncated": false
}
```

- `fact_extraction`:

```json
{
  "ruleIds": [],
  "predicateCount": 0,
  "facts": {},
  "missingFacts": [],
  "evidenceCount": 0,
  "errorCode": null,
  "message": null
}
```

- `verification`: JSON object summary verification, key camelCase.
- `generation`: reserved cho bước sinh câu trả lời/citations.

Ví dụ SSE:

```text
event: meta
data: {"mode":"scenario"}

event: step
data: {"step":"retrieval","status":"completed","data":{"relevantLaws":[],"relevantDocuments":[]}}

event: delta
data: {"text":"Theo quy định..."}

event: done
data: {"answer":"...","citations":[],"relevantLaws":[],"relevantDocuments":[],"usage":{"latencyMs":1234.5}}
```

### 5.2. Sync

**Public:** `POST /api/v1/ai/qa/sync`
**Internal FastAPI:** `POST /api/v1/qa/sync`

- Auth: **Bắt buộc Bearer access token**
- Side effect:
  - Ghi PostgreSQL: `rag_conversations`, `rag_messages`, `rag_runs`, `rag_run_steps`.
  - Ghi file JSON run store: `rag_runs/<run_code>.json` đầy đủ như hiện tại.
  - Không lưu `prompt` vào database; JSON run store vẫn giữ đầy đủ các field hiện tại.

Request:

```json
{
  "input": "Người 14 tuổi gây thiệt hại thì ai phải bồi thường?",
  "mode": "scenario",
  "conversationId": null
}
```

| Field | Kiểu | Bắt buộc | Mặc định | Ghi chú |
|---|---|---|---|---|
| `input` | string | Có | — | 1–5000 ký tự, trim trước khi xử lý |
| `mode` | `RagMode` | Không | `content` | `content` \| `scenario` |
| `conversationId` | string UUID \| null | Không | `null` | Không truyền → tạo conversation mới |

Ghi chú:

- `mode` là field request-level, gửi ở từng request `/qa/stream` hoặc `/qa/sync`; `rag_runs.mode` lưu đúng mode của từng run.
- `rag_conversations.mode` chỉ là mode khởi tạo/mặc định của hội thoại, không ràng buộc mọi câu hỏi trong hội thoại đó.
- `conversationId` đã tồn tại có thể được tạo trước qua `POST /api/v1/ai/qa/conversations`; nếu không truyền `conversationId`, `/qa/sync` vẫn auto-create conversation để backward compatibility.
- Nếu `conversationId` đã soft-delete, xem như `404`; không phải chủ sở hữu → `403`.

Response 200:

```json
{
  "success": true,
  "statusCode": 200,
  "message": "Trả lời thành công",
  "result": {
    "conversationId": "uuid",
    "userMessageId": "uuid",
    "assistantMessageId": "uuid",
    "runId": "uuid",
    "runCode": "20261217_101500_ab12cd34",
    "mode": "scenario",
    "answer": "...",
    "relevantLaws": [],
    "citations": [],
    "relevantDocuments": [],
    "usage": {
      "latencyMs": 1234.5
    }
  }
}
```

Hành vi:

1. Xác thực JWT; `userId` lấy từ `sub`/`user_id`.
2. Nếu `conversationId` không có → tạo `rag_conversations` mới với `user_id = userId`.
3. Nếu có `conversationId` → kiểm tra tồn tại, chưa soft-delete và thuộc `userId`; không thuộc → `403`; không tồn tại hoặc đã soft-delete → `404`.
4. Tạo `rag_runs` trạng thái `running`.
5. Chạy pipeline RAG `content|scenario`, lưu từng step đã chạy vào `rag_run_steps` theo `step_order`.
6. Lưu `rag_messages` user + assistant; cập nhật `rag_runs.status = success`, `answer_text`, `latency_ms`, `completed_at`; cập nhật `rag_conversations.updated_at`.
7. Ghi file JSON run store đầy đủ.
8. Trả snapshot cuối; không trả `steps`, `prompt`, `raw_response`.

Lỗi pipeline:

- `rag_runs.status = failed`, lưu `error_message`, `completed_at`; các step đã chạy vẫn được lưu.
- Vẫn ghi JSON run store trạng thái lỗi.
- Client nhận `ErrorResponse` (500/502), không nhận answer dở dang.

### 5.3. Tạo hội thoại

**Public:** `POST /api/v1/ai/qa/conversations`
**Internal FastAPI:** `POST /api/v1/qa/conversations`

- Auth: **Bắt buộc Bearer access token**.
- Request body: optional `QaConversationCreateRequest`; body `{}` được chấp nhận.
- Defaults: `title = "Cuộc trò chuyện mới"`, `mode = "content"`.
- Tạo record `rag_conversations` với `user_id = userId` (lấy từ JWT), trả `201` `SuccessResponse<RagConversation>`.

Request (ví dụ):

```json
{
  "title": "Hỏi về BLDS 2015",
  "mode": "scenario"
}
```

Lỗi: `401` nếu thiếu/sai token; `422` nếu body sai schema hoặc `title` rỗng/chỉ khoảng trắng; `500` lỗi hệ thống.

### 5.4. Danh sách hội thoại

**Public:** `GET /api/v1/ai/qa/conversations`
**Internal FastAPI:** `GET /api/v1/qa/conversations`

- Auth: Bắt buộc Bearer.
- Query: `page` (default 1), `limit` (default 20, max 100).

Response 200: `Paginated<RagConversation>`.

Quy tắc:

- Sắp xếp `updatedAt` giảm dần.
- Chỉ lấy conversation của `userId`.
- Chỉ lấy conversation chưa soft-delete (`deleted_at IS NULL`).

### 5.5. Lịch sử tin nhắn

**Public:** `GET /api/v1/ai/qa/conversations/:id/messages`
**Internal FastAPI:** `GET /api/v1/qa/conversations/:id/messages`

- Auth: Bắt buộc Bearer.
- Query: `page` (default 1), `limit` (default 50, max 100).

Response 200: `Paginated<RagMessage>`.

Quy tắc:

- Sắp xếp `createdAt` tăng dần.
- `404` nếu conversation không tồn tại hoặc đã soft-delete.
- `403` nếu không phải chủ sở hữu.

### 5.6. Đổi tên hội thoại

**Public:** `PATCH /api/v1/ai/qa/conversations/:id`
**Internal FastAPI:** `PATCH /api/v1/qa/conversations/:id`

- Auth: **Bắt buộc Bearer access token**.
- Chỉ chủ sở hữu được đổi tên; chỉ áp dụng cho conversation active (`deleted_at IS NULL`).
- Request body: `QaConversationUpdateRequest`.

Request:

```json
{
  "title": "Tên hội thoại mới"
}
```

Hành vi:

- Trim `title` trước khi lưu.
- Cập nhật `rag_conversations.title` và `updated_at = now()`.
- Không đổi `mode`, không đổi/lưu messages, runs, citations.

Response 200: `SuccessResponse<RagConversation>`.

Lỗi:

- `401` nếu thiếu/sai token.
- `403` nếu không phải chủ sở hữu.
- `404` nếu không tồn tại hoặc đã soft-delete.
- `422` nếu body sai schema hoặc `title` rỗng/chỉ khoảng trắng.
- `500` lỗi hệ thống.

### 5.7. Xóa hội thoại

**Public:** `DELETE /api/v1/ai/qa/conversations/:id`
**Internal FastAPI:** `DELETE /api/v1/qa/conversations/:id`

- Auth: Bắt buộc Bearer.
- Chỉ chủ sở hữu được xóa.
- Soft delete only: set `rag_conversations.deleted_at = now()`; **không hard delete**.
- Conversation đã soft-delete được xem như không tồn tại bởi các API user.

Response 200: `result = null`.

Lỗi:

- `401` nếu thiếu/sai token.
- `403` nếu không phải chủ sở hữu.
- `404` nếu không tồn tại hoặc đã soft-delete.
- `422` nếu `id` sai định dạng.
- `500` lỗi hệ thống.

### 5.8. Danh sách run của hội thoại

**Public:** `GET /api/v1/ai/qa/conversations/:id/runs`
**Internal FastAPI:** `GET /api/v1/qa/conversations/:id/runs`

- Auth: Bắt buộc Bearer.
- Query: `page` (default 1), `limit` (default 20, max 100).
- Quyền: chủ sở hữu conversation hoặc admin (`role == "admin"`).

Response 200: `Paginated<QaRunSummary>`.

Mỗi item gồm:

```json
{
  "runCode": "20261230_101500_ab12cd34",
  "assistantMessageId": "uuid | null",
  "mode": "scenario",
  "status": "success",
  "latencyMs": 1234.5,
  "createdAt": "2026-12-30T10:15:00Z",
  "completedAt": "2026-12-30T10:15:03Z"
}
```

Quy tắc:

- Sắp xếp `createdAt` giảm dần.
- `404` nếu conversation không tồn tại hoặc đã soft-delete.
- `403` nếu không phải chủ sở hữu và không phải admin.

### 5.9. Chi tiết một run

**Public:** `GET /api/v1/ai/qa/runs/:runCode`
**Internal FastAPI:** `GET /api/v1/qa/runs/:runCode`

- Auth: Bắt buộc Bearer.
- Quyền: chủ sở hữu conversation của run hoặc admin.

Response 200: `SuccessResponse<QaRunDetail>`.

```json
{
  "runCode": "20261230_101500_ab12cd34",
  "conversationId": "uuid",
  "assistantMessageId": "uuid | null",
  "mode": "scenario",
  "status": "success",
  "input": "câu hỏi",
  "answer": "câu trả lời",
  "latencyMs": 1234.5,
  "errorMessage": null,
  "createdAt": "2026-12-30T10:15:00Z",
  "completedAt": "2026-12-30T10:15:03Z",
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

Quy tắc:

- `steps` sắp xếp theo `stepOrder` tăng dần.
- `outputData` của step `fact_extraction` gồm `facts`, `missing_facts`, `evidence`, `grounding_dropped`, `predicate_names`, `extraction_contract_version`.
- `outputData` của step `verification` gồm `summary`, `results`, `verified_results`.
- Không trả file path nội bộ, prompt hoặc raw response.
- `404` nếu run không tồn tại.
- `403` nếu không có quyền xem.

### 5.10. Danh sách run toàn hệ thống (admin)

**Public:** `GET /api/v1/ai/qa/admin/runs`
**Internal FastAPI:** `GET /api/v1/qa/admin/runs`

- Auth: Bắt buộc Bearer + `role == "admin"`.
- Query: `page`, `limit`, `mode` (`content|scenario`), `status` (`success|failed|running`), `user` (tìm theo email/username/họ tên), `fromDate`, `toDate`.
- Response 200: `Paginated<QaAdminRunSummary>` gồm `runCode`, `conversationId`, `userId`, `userEmail`, `userUsername`, `userFullName`, `assistantMessageId`, `mode`, `status`, `latencyMs`, `inputPreview`, `errorMessage`, `createdAt`, `completedAt`.
- `403` nếu không phải admin.

### 5.11. Thống kê run và feedback (admin)

**Public:** `GET /api/v1/ai/qa/admin/stats`
**Internal FastAPI:** `GET /api/v1/qa/admin/stats`

- Auth: Bắt buộc Bearer + `role == "admin"`.
- Query: `days` (default 7, min 1, max 90) — số ngày lấy xu hướng.
- Response 200: `SuccessResponse<QaAdminStats>` gồm:
  - Run: `totalRuns`, `successRuns`, `failedRuns`, `runningRuns`, `contentRuns`, `scenarioRuns`, `avgLatencyMs`, `runsWithVerification`, `runsWithMissingFacts`.
  - Feedback: `feedbackTotal`, `feedbackUp`, `feedbackDown`, `feedbackByReason` (map lý do → số lượng).
  - Xu hướng: `dailyRuns` (`[{date, total, success, failed}]`), `dailyFeedback` (`[{date, up, down}]`), `trendDays`.
- `403` nếu không phải admin.

### 5.12. Feedback cho câu trả lời assistant

**Public:** `PUT /api/v1/ai/qa/messages/:id/feedback`
**Internal FastAPI:** `PUT /api/v1/qa/messages/:id/feedback`

- Auth: Bắt buộc Bearer; chỉ owner hội thoại được feedback message `assistant` của mình.
- Request body `QaFeedbackUpsertRequest`: `rating` (`up|down`), `reason` optional (`sai_can_cu|thieu_du_kien|ket_luan_sai|khong_lien_quan|khac`), `comment` optional (tối đa 1000 ký tự).
- Upsert theo `(userId, messageId)`; rating `up` tự bỏ `reason`.
- Response 200: `SuccessResponse<QaFeedback>` gồm `id`, `messageId`, `conversationId`, `rating`, `reason`, `comment`, `createdAt`, `updatedAt`.
- `404` nếu message không tồn tại/không phải assistant/không thuộc owner; `422` nếu dữ liệu sai.

**Public:** `DELETE /api/v1/ai/qa/messages/:id/feedback`
**Internal FastAPI:** `DELETE /api/v1/qa/messages/:id/feedback`

- Auth: Bắt buộc Bearer; chỉ owner.
- Response 200: `SuccessResponse<null>`.
- `404` nếu message không hợp lệ/không thuộc owner.

`GET /qa/conversations/:id/messages` trả thêm `feedback` (feedback của user hiện tại) trên mỗi message assistant; message user có `feedback = null`.

### 5.13. Health FastAPI (CPU/RAM)

**Public:** `GET /api/v1/ai/health` (root `/health` cũng được đăng ký)
**Internal FastAPI:** `GET /api/v1/health`

- Không yêu cầu auth.
- Response 200: `SuccessResponse<QaHealthStatus>` gồm `status`, `appName`, `appVersion`, `servicesReady`, `neo4jConnected`, và các field nullable `cpuPercent`, `ramUsedMb`, `ramTotalMb`, `ramPercent`, `uptimeSeconds`.
- Metrics có thể `null` nếu môi trường không đọc được (ví dụ thiếu `psutil`).

---

## 6. Legacy APIs

### 6.1. Legacy Go chat APIs — giữ nguyên, FE không dùng

- `GET /api/v1/chat/conversations`
- `POST /api/v1/chat/conversations`
- `PATCH /api/v1/chat/conversations/:id`
- `DELETE /api/v1/chat/conversations/:id`
- `GET /api/v1/chat/conversations/:id/messages`
- `POST /api/v1/chat/conversations/:id/messages`

Không xóa code, route, module hoặc bảng Go.

### 6.2. Legacy FastAPI QA APIs — giữ nguyên, deprecated

Public path cũ qua gateway:

- `POST /api/v1/ai/qa/ask/sync` → internal `/api/v1/qa/ask/sync`
- `POST /api/v1/ai/qa/test` → internal `/api/v1/qa/test`

Không dùng cho FE mới. Contract mới dùng:

- `POST /api/v1/ai/qa/sync`
- `POST /api/v1/ai/qa/stream`
- `POST /api/v1/ai/qa/conversations`
- `GET /api/v1/ai/qa/conversations`
- `GET /api/v1/ai/qa/conversations/:id/messages`
- `PATCH /api/v1/ai/qa/conversations/:id`
- `DELETE /api/v1/ai/qa/conversations/:id`

---

## 7. Database Schema (PostgreSQL)

Một PostgreSQL instance dùng chung. Quyền sở hữu bảng:

| Bảng | Owner | Trạng thái |
|---|---|---|
| `users` | Go Services | Active — giữ nguyên |
| `conversations` | Go Services | Legacy — giữ nguyên, không xóa/sửa schema |
| `messages` | Go Services | Legacy — giữ nguyên, không xóa/sửa schema |
| `rag_conversations` | FastAPI | Active |
| `rag_messages` | FastAPI | Active |
| `rag_runs` | FastAPI | Active |
| `rag_run_steps` | FastAPI | Active |

Quy tắc:

- Go dùng GORM `AutoMigrate` cho bảng Go.
- FastAPI dùng SQLAlchemy 2.x + Alembic cho bảng `rag_*`; không dùng `create_all` khi chạy app.
- Go không ghi bảng `rag_*`; FastAPI không ghi bảng `users`, `conversations`, `messages`.
- Không xóa hoặc đổi schema các bảng Go cũ.

### 7.1. Go tables (giữ nguyên — tham chiếu)

#### `users`

| Cột | Kiểu | Ràng buộc |
|---|---|---|
| `id` | uuid | PK, default `gen_random_uuid()` |
| `email` | varchar(255) | unique, not null |
| `username` | varchar(50) | unique, not null |
| `password_hash` | varchar(255) | not null |
| `full_name` | varchar(255) | null |
| `avatar_url` | text | null |
| `role` | varchar(20) | not null, default `'user'` (`user\|admin`) |
| `is_active` | boolean | not null, default true |
| `created_at` | timestamptz | not null, default now() |
| `updated_at` | timestamptz | not null, default now() |
| `deleted_at` | timestamptz | null, indexed |

#### `conversations` (legacy)

| Cột | Kiểu | Ràng buộc |
|---|---|---|
| `id` | uuid | PK |
| `user_id` | uuid | FK → users.id, not null, ON DELETE CASCADE |
| `title` | varchar(255) | not null, default `'Cuộc trò chuyện mới'` |
| `created_at` | timestamptz | not null |
| `updated_at` | timestamptz | not null |
| `deleted_at` | timestamptz | null, indexed |

#### `messages` (legacy)

| Cột | Kiểu | Ràng buộc |
|---|---|---|
| `id` | uuid | PK |
| `conversation_id` | uuid | FK → conversations.id, not null, ON DELETE CASCADE |
| `sender` | varchar(10) | not null (`user\|bot`) |
| `content` | text | not null |
| `metadata` | jsonb | null |
| `created_at` | timestamptz | not null |

Ghi chú: `extracted_hierarchy`/`related_nodes` trong contract cũ đã bị comment trong Go entity nên không có cột thực tế; không thêm/sửa bảng Go trong phạm vi V2.

### 7.2. FastAPI tables (`rag_*`)

#### `rag_conversations`

| Cột | Kiểu | Ràng buộc |
|---|---|---|
| `id` | uuid | PK, default `gen_random_uuid()` |
| `user_id` | uuid | nullable, indexed — không FK sang `users` để tách migration |
| `title` | varchar(255) | not null, default `'Cuộc trò chuyện mới'` |
| `mode` | varchar(20) | not null, default `'content'` (`content\|scenario`) |
| `created_at` | timestamptz | not null, default now() |
| `updated_at` | timestamptz | not null, default now() |
| `deleted_at` | timestamptz | null, indexed |

#### `rag_messages`

| Cột | Kiểu | Ràng buộc |
|---|---|---|
| `id` | uuid | PK, default `gen_random_uuid()` |
| `conversation_id` | uuid | FK → rag_conversations.id, not null, ON DELETE CASCADE, indexed |
| `sender` | varchar(10) | not null (`user\|assistant`) |
| `content` | text | not null |
| `citations` | jsonb | null — chỉ assistant |
| `metadata` | jsonb | null — mode, relevantDocuments, usage… |
| `created_at` | timestamptz | not null, default now() |

#### `rag_runs`

| Cột | Kiểu | Ràng buộc |
|---|---|---|
| `id` | uuid | PK, default `gen_random_uuid()` |
| `run_code` | varchar(64) | unique, not null — `YYYYMMDD_HHMMSS_<8hex>` |
| `conversation_id` | uuid | FK → rag_conversations.id, nullable, ON DELETE SET NULL, indexed |
| `user_message_id` | uuid | FK → rag_messages.id, nullable, ON DELETE SET NULL |
| `assistant_message_id` | uuid | FK → rag_messages.id, nullable, ON DELETE SET NULL |
| `mode` | varchar(20) | not null (`content\|scenario`) |
| `status` | varchar(20) | not null (`running\|success\|failed`) |
| `input_text` | text | not null |
| `answer_text` | text | null |
| `config_snapshot` | jsonb | null |
| `latency_ms` | double precision | null |
| `error_message` | text | null |
| `created_at` | timestamptz | not null, default now() |
| `completed_at` | timestamptz | null |

#### `rag_run_steps`

| Cột | Kiểu | Ràng buộc |
|---|---|---|
| `id` | uuid | PK, default `gen_random_uuid()` |
| `run_id` | uuid | FK → rag_runs.id, not null, ON DELETE CASCADE, indexed |
| `step_name` | varchar(50) | not null (`retrieval\|rule_retrieval\|fact_extraction\|verification\|generation`) |
| `step_order` | smallint | not null |
| `status` | varchar(20) | not null (`completed\|skipped\|failed`) |
| `input_data` | jsonb | null |
| `output_data` | jsonb | null |
| `stats` | jsonb | null |
| `latency_ms` | double precision | null |
| `error_message` | text | null |
| `created_at` | timestamptz | not null, default now() |

Ràng buộc bổ sung:

- Unique `(run_id, step_order)`.
- Index `rag_run_steps(run_id, step_order)`.
- Index `rag_messages(conversation_id, created_at)`.
- Index `rag_conversations(user_id, updated_at DESC)`.

Quy tắc dữ liệu:

- `rag_run_steps.input_data/output_data` **không chứa `prompt`** hoặc raw prompt.
- File JSON run store vẫn lưu đầy đủ như hiện tại (bao gồm prompt/raw fields).
- Khi pipeline lỗi giữa chừng: vẫn lưu `rag_runs` status `failed` và các `rag_run_steps` đã chạy.

Quy tắc CRUD hội thoại (`rag_conversations`):

- Create = `POST /api/v1/ai/qa/conversations` (hoặc auto-create trong `/qa/sync` khi không truyền `conversationId`).
- Read = `GET /api/v1/ai/qa/conversations` và `GET /api/v1/ai/qa/conversations/:id/messages`.
- Update = `PATCH /api/v1/ai/qa/conversations/:id` (chỉ đổi tên/title).
- Delete = `DELETE /api/v1/ai/qa/conversations/:id` (soft delete).
- Soft delete semantics: `deleted_at` nullable; active = `NULL`; deleted = `NOT NULL`; không hard delete.
- Các cột `rag_conversations.title`, `updated_at`, `deleted_at` đã tồn tại trong schema; **không cần migration mới** cho các endpoint CRUD này.
- `rag_conversations.mode` chỉ là mode khởi tạo/mặc định; `rag_runs.mode` là mode theo từng câu hỏi/run.
- Lọc admin tương lai có thể dùng `deleted_at IS NULL` / `IS NOT NULL`; chưa thêm admin endpoint trong phạm vi V2.

### 7.3. Quy tắc tránh N+1 query với ORM

- Danh sách conversation/messages: query chính có `LIMIT/OFFSET` + query count riêng; không lazy-load quan hệ trong vòng lặp.
- Dùng `selectinload`/`joinedload` cho quan hệ cần đọc hoặc query batch theo `IN`.
- Không gọi repository/DB trong vòng lặp từng message/step; load citations/steps bằng một query batch.
- Khi tạo sync: lưu theo batch transaction hợp lý; tránh mỗi step mở transaction riêng nếu có thể dùng một transaction hoặc gom theo giai đoạn.
- API list trả `RagMessage.citations` từ cột `rag_messages.citations` (đã denormalize JSONB), không join lại `rag_run_steps` cho từng message.

---

## 8. Persistence matrix

| Luồng | Auth | DB `rag_*` | JSON run store | `prompt` trong DB | `prompt` trong JSON |
|---|---|---|---|---|---|
| `POST /api/v1/ai/qa/stream` | Không | Không | Có | Không áp dụng | Có, giữ như hiện tại |
| `POST /api/v1/ai/qa/sync` | Bắt buộc | Có: conversation/message/run/steps | Có | Không | Có, giữ như hiện tại |

---

## 9. Biến môi trường

### 9.1. Dataset generation — chỉ dùng offline

Các biến này chỉ dùng cho script/notebook sinh dataset, **không gắn với API QA**:

```env
LLM_PROVIDER=
LLM_MODEL=
LLM_TEMPERATURE=
LLM_MAX_OUTPUT_TOKENS=
LLM_TIMEOUT_SECONDS=
GEMINI_API_KEY=
OPENAI_API_KEY=
```

Dùng cho:

- `scripts/generate_synthetic_legal_qa.py`
- `scripts/generate_answers_with_verification.py`
- notebook sinh data
- script validation/judge offline
- `SyntheticQAGenerationService`

### 9.2. FastAPI — QA runtime

QA runtime dùng đúng nhóm cấu hình hiện có của legal model:

```env
LEGAL_MODEL_NAME=qwen3-4b-Instruct-2507-Legal-V1
LEGAL_BASE_URL=http://localhost:8085/v1
LEGAL_API_KEY=
```

- `LEGAL_BASE_URL`: endpoint OpenAI-compatible của legal model.
- `LEGAL_API_KEY`: tùy chọn, key riêng cho legal model; không dùng chung key dataset.
- `src/rag/rag_service.py` đọc trực tiếp 3 biến này.

Các biến runtime khác của FastAPI:

| Biến | Ý nghĩa | Ví dụ |
|---|---|---|
| `APP_PORT` | Cổng FastAPI | `8090` |
| `API_PREFIX` | Prefix API nội bộ | `/api/v1` |
| `CORS_ORIGINS` | Origin FE | `http://localhost:3003` |
| `DB_HOST` / `DB_PORT` / `DB_USER` / `DB_PASSWORD` / `DB_NAME` / `DB_SSLMODE` | PostgreSQL dùng chung với Go | như trên |
| `JWT_SECRET` | Cùng giá trị với Go để verify access token | người dùng cấu hình |
| `NEO4J_URI` / `NEO4J_USERNAME` / `NEO4J_PASSWORD` / `NEO4J_DATABASE` | Neo4j GraphRAG | `bolt://localhost:7687` |
| `RAG_RUN_STORE_DIR` | Thư mục ghi JSON run store | `src/rag/rag_runs` |

Không có `QA_LLM_*`, không có `QA_OPENAI_*`.

### 9.3. Go Services

| Biến | Ý nghĩa | Ví dụ |
|---|---|---|
| `APP_PORT` | Cổng Go Services | `8080` |
| `GIN_MODE` | `debug` \| `release` | `debug` |
| `DB_HOST` / `DB_PORT` / `DB_USER` / `DB_PASSWORD` / `DB_NAME` / `DB_SSLMODE` | PostgreSQL dùng chung | `localhost` / `5432` / `legalai` / `legalai` / `legalai` / `disable` |
| `JWT_SECRET` | Secret ký JWT, dùng chung với FastAPI | cấu hình ngoài code |
| `JWT_ACCESS_TTL_MINUTES` | Hạn access token | `15` |
| `JWT_REFRESH_TTL_HOURS` | Hạn refresh token | `168` |
| `CORS_ALLOWED_ORIGINS` | Origin FE | `http://localhost:3003` |
| `AI_BACKEND_URL` | Base URL FastAPI | `http://localhost:8090` |
| `AI_BACKEND_TIMEOUT_SECONDS` | Timeout gọi AI | `60` |
| `COOKIE_SECURE` | Cookie Secure flag | `false` |

### 9.4. Frontend

| Biến | Ý nghĩa | Giá trị |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | Base URL public qua gateway | `http://localhost:8080/api/v1` |
| `PORT` | Cổng Next.js | `3003` |

Ghi chú: FE không cần biết cấu hình `LEGAL_*` hay `LLM_*`; FE chỉ gọi API server qua gateway.

---

## 10. Ghi chú triển khai & tương thích

- Không xóa file/code cũ của Go/Frontend; phần cũ đánh dấu `legacy`/`deprecated` và để developer tự comment.
- FastAPI serialize external camelCase cho REST và SSE; internal DB/Python/run store JSON vẫn snake_case.
- `API_CONTRACT.md` cũ được giữ lại; các bảng/endpoint Go còn dùng thực tế (`users`, `conversations`, `messages`, auth/user/admin/health) được ghi chú/đồng bộ theo V2.
- Gateway giữ nguyên route `/api/v1/ai/` → FastAPI `/api/v1/`.
- Không thêm endpoint xem chi tiết run/steps trong V2; DB vẫn lưu đầy đủ để truy vấn nội bộ/eval.
