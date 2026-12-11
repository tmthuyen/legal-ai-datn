# V12 — RAG Streaming Chat + Audit Persistence

> **Trạng thái**: Phase 1 đã xong. CHƯA THỰC HIỆN phase 2.

> **Nhắc nhở**: Phase 2 chưa thực hiện và lưu database

> **Người thực hiện**: AI agent.

> **Thời gian**: 2026-12-10.

> **Phạm vi**: FastAPI + Frontend + Nginx. Không sửa Go BFF.

## 1. Mục tiêu

Xây dựng luồng hỏi đáp pháp luật RAG streaming trực tiếp từ FastAPI ra frontend, không đi qua Go BFF.

Chia 2 phiên bản:

1. **Phase 1 — Basic streaming, không lưu DB**
   - UI chat streaming cơ bản.
   - FastAPI endpoint `POST /api/v1/ai/qa/test` (qua gateway `/api/v1/ai/`).
   - Body: `{ input, mode }`.
   - `mode = content | scenario`.
   - Response SSE, cuối cùng có `answer` + citations/relevant_laws đã dùng.
   - Frontend gắn Bearer token từ auth store vào header.
   - Không lưu database.
   - Dùng shadcn `Select` để chọn `content` / `scenario`.

2. **Phase 2 — RAG pipeline + sessions/runs/messages/steps**
   - FastAPI endpoint `POST /api/v1/ai/qa` (qua gateway `/api/v1/ai/`).
   - Lưu session, message, run, steps, facts, verification, citations.
   - Quản lý sessions RAG riêng, không dùng conversations/messages của Go.
   - UI có danh sách session, load lại lịch sử, xem citations.
   - Streaming vẫn lưu partial answer khi đứt kết nối.

## 2. Phạm vi

### Backend FastAPI

- `backend/src/api/api_schemas.py`
- `backend/src/api/routes/qa.py`
- `backend/src/api/server.py`
- `backend/src/rag/rag_service.py`
- `backend/src/common/container.py`
- `backend/src/common/setting_config.py`
- `backend/src/db/*` (mới)
- `backend/pyproject.toml`

### Frontend

- `frontend/src/app/(main)/qa/page.tsx`
- `frontend/src/app/(main)/qa/qa-client.tsx`
- `frontend/src/lib/qa-stream.ts` hoặc `frontend/src/apis/qa.api.ts`
- `frontend/src/shared/types/qa.types.ts`
- `frontend/src/components/legal/qa-citation-list.tsx` (nếu cần)

### Gateway

- `gateway/nginx.conf`

### Không sửa

- Go `services/server` cho Phase 1.
- Không dùng bảng `conversations` / `messages` của Go cho legal QA mới.

## 3. Kiến trúc

```mermaid
graph TD
    FE["Frontend Next.js"] -->|SSE /api/v1/ai/qa/test| NG["Nginx"]
    FE -->|SSE /api/v1/ai/qa| NG
    NG -->|/api/v1/ai/ -> /api/| AI["FastAPI RAG"]
    AI -->|Retrieval| NEO[("Neo4j / Qdrant")]
    AI -->|Stream| LLM["Llama / OpenAI"]
    AI -->|Phase 2 write audit| PG[("PostgreSQL schema rag")]
    FE -->|Auth/user/admin| GO["Go Services"]
```

Nguyên tắc:

- FastAPI là nơi xử lý RAG và stream.
- Phase 1: FastAPI không ghi DB.
- Phase 2: FastAPI sở hữu schema `rag`, tự ghi audit.
- Go không tham gia luồng legal QA mới.
- Frontend gọi FastAPI trực tiếp qua Nginx.

## 4. API contract

### 4.1. Phase 1 — Test streaming

External:

```http
POST /api/v1/ai/qa/test
Content-Type: application/json
Accept: text/event-stream
Authorization: Bearer <accessToken>
```

Body:

```json
{
  "input": "Người 14 tuổi gây thiệt hại thì ai phải bồi thường?",
  "mode": "scenario"
}
```

`mode`:

- `content`: hỏi nội dung pháp lý, không trích xuất facts.
- `scenario`: tình huống, có thể trích xuất facts/verification nếu relevant_laws có rules.

SSE events:

```text
event: meta
data: {"mode":"scenario"}

event: step
data: {"step":"retrieval","status":"completed","data":{...}}

event: delta
data: {"text":"Theo "}

event: delta
data: {"text":"Điều 586 ..."}

event: done
data: {
  "answer": "...",
  "citations": [...],
  "relevant_laws": [...],
  "usage": {...}
}

event: error
data: {"code":"...","message":"..."}
```

### 4.2. Phase 2 — Streaming có lưu DB

External:

```http
POST /api/v1/ai/qa
Content-Type: application/json
Accept: text/event-stream
Authorization: Bearer <accessToken>
```

Body:

```json
{
  "input": "...",
  "mode": "scenario",
  "session_id": "uuid-or-null"
}
```

`session_id` null → tạo session mới.

SSE `done` bổ sung:

```json
{
  "session_id": "...",
  "run_id": "...",
  "user_message_id": "...",
  "assistant_message_id": "...",
  "answer": "...",
  "citations": [...],
  "usage": {...}
}
```

### 4.3. Session APIs

```http
GET    /api/v1/ai/qa/sessions
POST   /api/v1/ai/qa/sessions
GET    /api/v1/ai/qa/sessions/{id}
GET    /api/v1/ai/qa/sessions/{id}/messages
DELETE /api/v1/ai/qa/sessions/{id}
```

Tất cả yêu cầu Bearer token.

## 5. FastAPI route mapping

FastAPI hiện có `settings.api_prefix = /api`.

Internal FastAPI routes:

```text
POST /api/v1/qa/test
POST /api/v1/qa
GET  /api/v1/qa/sessions
GET  /api/v1/qa/sessions/{id}
GET  /api/v1/qa/sessions/{id}/messages
DELETE /api/v1/qa/sessions/{id}
```

Nginx external mapping (dùng location `/api/v1/ai/` hiện có):

```nginx
# /api/v1/ai/qa/test -> FastAPI /api/v1/qa/test
# /api/v1/ai/qa      -> FastAPI /api/v1/qa
location /api/v1/ai/ {
    proxy_pass http://ai_api/api/v1/;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;

    proxy_buffering off;
    proxy_cache off;
    proxy_read_timeout 3600s;
    proxy_set_header Connection "";
}
```

Vì `location /api/v1/ai/` dài hơn `/api/v1/` nên request `/api/v1/ai/qa/test` sẽ vào FastAPI, không vào Go.

## 6. RAG pipeline

### 6.1. Mode

```python
mode: Literal["content", "scenario"]
```

- `content`
  - retrieval
  - LLM answer
  - không fact extraction
  - `facts = []`
  - `verification = []`

- `scenario`
  - retrieval
  - lấy rules từ relevant_laws nếu có
  - nếu có rules:
    - fact extraction
    - verification
  - nếu không có rules:
    - `facts = []`
    - `verification = []`
  - LLM answer

### 6.2. Event từ `rag_service.py`

Hiện tại `run_pipeline()` chỉ yield `delta` và `done`.

Cần đổi thành:

```python
yield {"event": "meta", "data": {"mode": mode}}
yield {"event": "step", "data": {"step": "retrieval", "status": "completed", "data": retrieval}}
yield {"event": "step", "data": {"step": "fact_extraction", "status": "completed", "data": {"facts": facts}}}
yield {"event": "step", "data": {"step": "verification", "status": "completed", "data": {"verification": verification}}}
yield {"event": "delta", "data": {"text": token}}
yield {"event": "done", "data": {"answer": answer, "citations": citations, ...}}
```

### 6.3. Citations trong `done`

Sau khi stream xong:

1. Ghép `answer = "".join(parts)`.
2. Lấy `citation_ids = extract_citation_ids(answer)`.
3. Lọc `relevant_laws` theo `citation_id` có trong answer.
4. Trả `citations` + `relevant_laws` đã dùng.

Không trả toàn bộ relevant_laws nếu answer không cite.

### 6.4. Type policy cho payload động

Không dùng Pydantic cho `steps`, `facts`, `verification`, `retrieval`, `citations`.

Các payload này dùng `dict` để tránh phải sửa schema mỗi khi pipeline thay đổi.

Python aliases:

```python
from typing import Any

JsonDict = dict[str, Any]
JsonList = list[JsonDict]

StepPayload = JsonDict
FactsPayload = JsonList
VerificationPayload = JsonList
RetrievalPayload = JsonDict
CitationsPayload = JsonList
```

Quy ước tối thiểu:

```python
step = {
    "seq": 1,
    "name": "retrieval",
    "status": "completed",
    "input": {},
    "output": {},
    "error": {},
    "started_at": "...",
    "ended_at": "...",
    "duration_ms": 120,
}
```

- `steps`: `list[dict]`
- `facts`: `list[dict]`
- `verification`: `list[dict]`
- `retrieval`: `dict`
- `citations`: `list[dict]`
- `answer`: `str`

Chỉ dùng Pydantic cho HTTP request cố định:

```python
class QaRequest(BaseModel):
    input: str
    mode: Literal["content", "scenario"]
    session_id: str | None = None
```

Không dùng Pydantic cho SSE `data`, steps, facts, verification, citations.

## 7. Frontend Phase 1

### 7.1. Route

Tạo page:

```text
/qa
```

Có thể đặt dưới `(main)` để dùng layout hiện tại.

### 7.2. UI

- `Select` shadcn chọn mode:
  - `content` — Hỏi nội dung pháp lý
  - `scenario` — Hỏi tình huống
- `Textarea` nhập câu hỏi.
- `Button` gửi / dừng.
- Vùng answer stream.
- Danh sách citations/relevant_laws sau khi done.
- Hiển thị step đang chạy: `retrieval`, `fact_extraction`, `verification`, `llm_stream`.

### 7.3. Token

Lấy token từ auth store:

```ts
const accessToken = useAuthStore((state) => state.accessToken);
```

Gắn header:

```ts
headers: {
  "Content-Type": "application/json",
  Accept: "text/event-stream",
  ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
}
```

### 7.4. Stream util

Không hardcode endpoint.

```ts
const QA_API_BASE = process.env.NEXT_PUBLIC_QA_API_BASE_URL ?? '/api/v1/ai';

export async function streamQaTest(params: {
  input: string;
  mode: 'content' | 'scenario';
  accessToken: string | null;
  signal?: AbortSignal;
  onEvent: (event: string, data: unknown) => void;
}) {
  const response = await fetch(`${QA_API_BASE}/qa/test`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...(params.accessToken
        ? { Authorization: `Bearer ${params.accessToken}` }
        : {}),
    },
    body: JSON.stringify({
      input: params.input,
      mode: params.mode,
    }),
    signal: params.signal,
  });

  if (!response.ok || !response.body) {
    throw new Error(`QA stream failed: ${response.status}`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split('\n\n');
    buffer = blocks.pop() ?? '';

    for (const block of blocks) {
      const lines = block.split('\n');
      let event = 'message';
      const dataLines: string[] = [];

      for (const line of lines) {
        if (line.startsWith('event:')) {
          event = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trim());
        }
      }

      if (dataLines.length > 0) {
        params.onEvent(event, JSON.parse(dataLines.join('\n')));
      }
    }
  }
}
```

Component giữ state:

```ts
type JsonObject = Record<string, unknown>;

const [answer, setAnswer] = useState('');
const [steps, setSteps] = useState<JsonObject[]>([]);
const [citations, setCitations] = useState<JsonObject[]>([]);
const abortRef = useRef<AbortController | null>(null);
```

Khi `delta`: `setAnswer(prev => prev + data.text)`.
Khi `done`: set citations, answer cuối.
Khi `error`: hiển thị lỗi.

### 7.5. Không làm quá trừu tượng

- Một util `streamQaTest`.
- Một component `QaClient`.
- Không tạo generic event bus / plugin system.
- Không hardcode URL, token, mode.

## 8. Database Phase 2

Dùng PostgreSQL hiện có, schema riêng:

```sql
CREATE SCHEMA IF NOT EXISTS rag;
```

Chỉ 3 bảng:

```text
rag.sessions
rag.messages
rag.runs
```

Steps, facts, verification, citations lưu JSONB trong `rag.runs`.

### 8.1. `rag.sessions`

```sql
CREATE TABLE rag.sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID,
    title VARCHAR(255) NOT NULL DEFAULT 'Cuộc trò chuyện mới',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_rag_sessions_user
    ON rag.sessions(user_id, updated_at DESC);
```

Mô tả:

- Một session là một cuộc hội thoại RAG.
- Session thuộc về `user_id`.
- Không liên quan `conversations` của Go.

### 8.2. `rag.messages`

```sql
CREATE TABLE rag.messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL REFERENCES rag.sessions(id) ON DELETE CASCADE,
    run_id UUID,

    role VARCHAR(20) NOT NULL,
    -- user | assistant

    content TEXT NOT NULL DEFAULT '',
    status VARCHAR(20) NOT NULL DEFAULT 'completed',
    -- pending | streaming | completed | failed | cancelled

    mode VARCHAR(20) NOT NULL DEFAULT 'content',
    -- content | scenario

    metadata JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_rag_messages_session
    ON rag.messages(session_id, created_at);

CREATE INDEX idx_rag_messages_run
    ON rag.messages(run_id);

CREATE UNIQUE INDEX uq_rag_messages_run_role
    ON rag.messages(run_id, role)
    WHERE run_id IS NOT NULL;
```

Mô tả:

- Mỗi run có 1 message `user` và 1 message `assistant`.
- `run_id` là khóa liên kết.
- Assistant message được tạo rỗng trước khi stream, cập nhật dần.

### 8.3. `rag.runs`

```sql
CREATE TABLE rag.runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL REFERENCES rag.sessions(id) ON DELETE CASCADE,
    user_id UUID,

    request_id VARCHAR(64) UNIQUE NOT NULL,

    mode VARCHAR(20) NOT NULL DEFAULT 'content',
    -- content | scenario

    status VARCHAR(20) NOT NULL DEFAULT 'running',
    -- running | streaming | completed | failed | cancelled

    input_text TEXT NOT NULL,
    answer_text TEXT,

    steps JSONB NOT NULL DEFAULT '[]',
    facts JSONB NOT NULL DEFAULT '[]',
    verification JSONB NOT NULL DEFAULT '[]',
    citations JSONB NOT NULL DEFAULT '[]',

    error JSONB NOT NULL DEFAULT '{}',
    model_name VARCHAR(100),
    token_usage JSONB NOT NULL DEFAULT '{}',

    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    first_token_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_rag_runs_session
    ON rag.runs(session_id, started_at DESC);
```

### 8.4. JSONB schemas (tham khảo — chưa chốt type)

Các payload dưới đây chỉ là quy ước tối thiểu. Code dùng `dict`/`list[dict]`, không dùng Pydantic, để có thể thêm field mà không phá schema.

- `steps`: `list[dict]`
- `facts`: `list[dict]`
- `verification`: `list[dict]`
- `retrieval`: `dict`
- `citations`: `list[dict]`
- `answer`: `str`

`steps` (`list[dict]`):

```json
[
  {
    "seq": 1,
    "name": "retrieval",
    "status": "completed",
    "input": {},
    "output": {
      "relevant_laws": [],
      "relevant_documents": []
    },
    "error": {},
    "started_at": "...",
    "ended_at": "...",
    "duration_ms": 120
  }
]
```

`facts`:

```json
[
  {
    "key": "tort.caused_by_high_danger_source",
    "value": true,
    "confidence": 0.95
  }
]
```

`verification`:

```json
[
  {
    "fact_key": "tort.caused_by_high_danger_source",
    "status": "passed",
    "rule_id": "BLDS_D601_K2_K3_01",
    "evidence": {}
  }
]
```

`citations`:

```json
[
  {
    "citation_id": 1,
    "node_id": "BLDS_2015_D586",
    "citation": "Điều 586 Bộ luật Dân sự 2015",
    "content": "...",
    "score": 0.91,
    "source": "hybrid",
    "used_in_answer": true
  }
]
```

### 8.5. Quan hệ

```text
rag.sessions 1-n rag.messages
rag.sessions 1-n rag.runs
rag.runs     1-n rag.messages (qua messages.run_id)
```

Mỗi run:

```text
1 user message
1 assistant message
```

### 8.6. Ghi DB khi stream

1. Tạo `rag.runs` status `running`.
2. Tạo message `user`, status `completed`.
3. Tạo message `assistant`, status `streaming`, content rỗng.
4. Mỗi step xong:
   - append vào `runs.steps`.
   - facts/verification update ngay vào `runs.facts` / `runs.verification`.
5. Mỗi delta:
   - cộng buffer.
   - mỗi 500ms hoặc 200 ký tự:
     - update `messages.content`.
     - update `runs.answer_text`.
6. Done:
   - `answer = "".join(parts)`.
   - update message content/status `completed`.
   - update run answer/status/completed_at/token_usage.
   - update session `updated_at`.
7. Lỗi/đứt kết nối:
   - status `failed` / `cancelled`.
   - lưu partial answer.
   - lưu error.

Không mở transaction dài suốt quá trình stream. Mỗi lần update là một transaction ngắn.

## 9. Auth

Phase 1:

- Frontend gắn Bearer token.
- FastAPI nhận header, chưa bắt buộc validate.

Phase 2:

- FastAPI validate JWT bằng secret dùng chung với Go.
- Lấy `user_id` từ token.
- Session API kiểm tra quyền sở hữu.

Không gọi lại Go `/auth/me` cho mỗi stream.

## 10. Phase 1 tasks

### P1.1 Backend

- [ ] Sửa `qa.py` dùng `body` / `payload` thống nhất.
- [ ] Thêm schema `QaRequest` gồm `input`, `mode`.
- [ ] Thêm route `POST /qa/test`.
- [ ] `rag_service.run_pipeline(input, mode)`.
- [ ] `mode=content` bỏ qua fact extraction.
- [ ] `mode=scenario` chỉ extract/verify nếu có rules.
- [ ] Yield `step`, `delta`, `done`, `error`.
- [ ] Dùng `dict`/`list[dict]` cho `steps`, `facts`, `verification`, `retrieval`, `citations`; không dùng Pydantic cho các payload động.
- [ ] `done` trả `answer`, `citations`, `relevant_laws`, `usage`.
- [ ] Đảm bảo SSE headers: `Cache-Control: no-cache`, `X-Accel-Buffering: no`.

### P1.2 Frontend

- [ ] Tạo `/qa` page.
- [ ] `Select` mode content/scenario.
- [ ] Textarea + Button gửi/dừng.
- [ ] Lấy token từ auth store.
- [ ] Util `streamQaTest` dùng fetch + SSE parser.
- [ ] Hiển thị stream answer.
- [ ] Hiển thị steps.
- [ ] Hiển thị citations sau done.
- [ ] Abort stream khi unmount hoặc bấm dừng.

### P1.3 Gateway

- [ ] Xác nhận location `/api/v1/ai/` → FastAPI `/api/` (đã có trong gateway).
- [ ] Kiểm tra `/api/v1/ai/qa/test` → FastAPI `/api/v1/qa/test`.
- [ ] `proxy_buffering off`, `proxy_cache off`, `proxy_read_timeout 3600s`.

### P1.4 Test

- [ ] Gọi curl SSE trực tiếp FastAPI.
- [ ] Gọi qua Nginx.
- [ ] Test `mode=content`.
- [ ] Test `mode=scenario`.
- [ ] Test thiếu token.
- [ ] Test abort giữa stream.
- [ ] Test Nginx không buffer.

## 11. Phase 2 tasks

### P2.1 Database

- [ ] Tạo schema `rag`.
- [ ] Tạo 3 bảng `sessions`, `messages`, `runs`.
- [ ] Tạo index.
- [ ] Thêm `asyncpg`/SQLAlchemy async vào `pyproject.toml`.
- [ ] Tạo repository DB.

### P2.2 FastAPI persistence

- [ ] Tạo run + user message + assistant placeholder trước khi stream.
- [ ] Ghi steps ngay khi xong từng bước.
- [ ] Ghi facts/verification ngay khi có.
- [ ] Flush partial answer mỗi 500ms/200 ký tự.
- [ ] Done: lưu answer cuối, citations, token usage.
- [ ] Disconnect: lưu partial, status cancelled.
- [ ] API sessions.

### P2.3 Frontend sessions

- [ ] Danh sách sessions.
- [ ] Tạo session mới.
- [ ] Chọn session để xem lịch sử.
- [ ] Load messages.
- [ ] Xoá session.
- [ ] Stream vào session hiện tại.
- [ ] Hiển thị citations của từng assistant message.

### P2.4 Test

- [ ] Stream xong → DB có session/run/2 messages/steps/citations.
- [ ] Stream lỗi → status failed, partial answer.
- [ ] Ngắt kết nối → status cancelled.
- [ ] Load lại session thấy lịch sử.
- [ ] `content` không có facts.
- [ ] `scenario` có facts nếu rules tồn tại.
- [ ] Kiểm tra không lẫn với bảng `conversations`/`messages` của Go.

## 12. Definition of Done

### Phase 1

- UI `/qa` stream được token từ FastAPI.
- Chọn `content` / `scenario` gửi đúng body.
- Token auth store nằm trong header.
- Kết thúc có `answer` + citations/relevant_laws.
- Không hardcode endpoint/token.
- Không ghi DB.

### Phase 2

- Có schema `rag` với 3 bảng.
- Mỗi lần hỏi tạo 1 run, 2 message, steps/facts/citations.
- Sessions RAG quản lý riêng.
- Partial answer được lưu khi stream đứt.
- UI load lại được lịch sử session.

## 13. Ghi chú triển khai

- Plan này đang lưu tại thư mục plan của agent.
- Khi chuyển agent, cần copy sang:
  `docs/plans/V12_backend_rag-streaming-chat.md`
- Cập nhật `docs/plans/PLAN_INDEX.md`:
  - index: 12
  - scope: backend
  - task_name: rag-streaming-chat
- Không commit/push nếu chưa được yêu cầu.
