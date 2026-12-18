# V26 — Frontend/Next.js triển khai API Contract V2: QA sync chính, stream debug, history, citation viewer

> Trạng thái: **Chờ duyệt** (đã cập nhật theo feedback)
> Người thực hiện: **@ui-agent** — bắt buộc load skill `ui-ux-pro-max`; dùng shadcn/ui có sẵn, tái sử dụng component
> Thời gian thực hiện: 2026-12-17
> Branch: `fea/qa-data`
> Base SHA: `c36c7f33f53bb01ef7b11fb6ca8d1a75aec4fab2`
> Module liên quan: `frontend/src/shared/types/qa.types.ts`, `frontend/src/lib/qa-stream.ts`, `frontend/src/lib/qa-api.ts`, `frontend/src/app/(main)/qa/*`, `frontend/src/app/(main)/qa-debug/*`, `frontend/src/components/legal/*`, `frontend/src/components/common/SmartScrollButon.tsx`, `frontend/src/components/loading/spining.tsx`, hooks TanStack Query
> Phạm vi: Làm logic gọi API sync/stream/history theo contract; UI hỏi đáp chính `/qa` dùng **sync API**; giữ trang `/qa-debug` riêng cho UI stream debug/test; quản lý hội thoại/tin nhắn/lịch sử; viewer trích dẫn tương tác (inline marker + card list, hover preview + mở modal/sheet/sidebar).
> Không làm: **không viết tests mới, không sửa test**; không dùng stream làm luồng UI chính; không xóa trang stream debug `/qa-debug`; không sửa backend/gateway/contract; không hardcode token/URL; không làm citation dạng flat text đơn thuần.

---

## 1. Yêu cầu và ràng buộc

### 1.1. API contract

- Public path FE gọi qua gateway (base `NEXT_PUBLIC_API_BASE_URL` = `http://localhost:8080/api/v1`):
  - Sync: `POST /ai/qa/sync` — có auth; **luồng chính của `/qa`**; ghi DB.
  - Stream: `POST /ai/qa/stream` — debug/test, không auth/không DB; dùng riêng cho **trang `/qa-debug`**.
  - History:
    - `GET /ai/qa/conversations`
    - `GET /ai/qa/conversations/:id/messages`
    - `DELETE /ai/qa/conversations/:id`
- Response external camelCase; SSE data camelCase; `step` value snake_case; envelope `success`, `statusCode`, `message`, `result`, `pagination`.
- Tuân thủ đúng types trong `docs/contracts/API_CONTRACT_V2.md` mục 3 và 5; không bịa field/thêm type lệch contract.

### 1.2. Luồng UI bắt buộc

- **UI hỏi đáp chính `/qa` dùng sync** (`/ai/qa/sync`, có auth): gửi câu hỏi và nhận answer + citations sau khi xử lý xong; loading dùng component loading chung hiện có (`Spining`/shared), không tạo style loading riêng; **không dùng websocket**.
- **Trang `/qa-debug`** giữ UI stream hiện tại (chuyển từ `/qa` hoặc giữ tương đương), gọi `/ai/qa/stream`; hiển thị dần `delta`, xử lý `meta`, `step`, `done`, `error`; **không đưa vào menu chính**.
- Quản lý hội thoại/messages/lịch sử dùng các history APIs; không tự chế API mới.
- Trích dẫn:
  - Inline citation marker `[n]` clickable/hoverable trong answer assistant, tương ứng `citationId`.
  - Hover marker/card → preview nội dung luật (tiêu đề + đoạn `content`).
  - Click marker/card → mở modal/dialog/sheet/sidebar xem đầy đủ `nodeId`, `documentName`, `parentId` nếu có.
  - Bên dưới answer có **danh sách card citation** tương tác; phong cách **NotebookLM / paper citations**; không flat UI.
  - Có accessibility: focus ring, keyboard, aria-label; responsive desktop/mobile; hỗ trợ dark/light theo theme hiện có.
- Chat dùng lại component scroll-to-bottom hiện có `frontend/src/components/common/SmartScrollButon.tsx`.

### 1.3. Giả định contract cần lưu ý

- `/qa` dùng sync nên conversation/message được lưu vào DB; history APIs đọc chính dữ liệu đã lưu đó. `/qa-debug` dùng stream và theo contract V2 **không auth, không ghi DB**; luồng stream mới không tự động tạo conversation/message trong DB. Không tự ý thay đổi contract/backend trong plan này.

### 1.4. Rules frontend

- Next.js + TypeScript + Shadcn UI + Tailwind; tái sử dụng component hiện có, không tạo UI lạ không thuộc chủ đề pháp luật.
- Không dùng `any` mới; ưu tiên type rõ ràng theo `qa.types.ts`.
- Không hardcode URL/token; dùng env/auth store hiện có.
- Không viết test mới; không sửa test.
- Không sửa `frontend/src/components/ui/*` trừ khi cần bổ sung component shadcn và không làm hỏng component dùng chung.
- Bắt buộc load skill `ui-ux-pro-max` trước khi code UI; dùng shadcn/ui.

---

## 2. File được phép sửa/tạo

- `frontend/src/shared/types/qa.types.ts` (mới) — types chính xác theo contract.
- `frontend/src/lib/qa-stream.ts` — sửa SSE client, bỏ import lỗi hiện có, endpoint stream mới, types event; giữ lại cho trang debug.
- `frontend/src/lib/qa-api.ts` (mới) — client sync + history APIs, parse envelope/pagination.
- `frontend/src/hooks/tankstack/useQaHistory.ts` (mới) — TanStack Query hooks cho conversations/messages/delete (có thể tách file nếu cần nhưng chỉ trong hooks/tankstack).
- `frontend/src/app/(main)/qa/qa-client.tsx` — UI QA sync-first chính cho `/qa` + history + citation.
- `frontend/src/app/(main)/qa/page.tsx` — chỉ sửa nếu cần layout/metadata.
- `frontend/src/app/(main)/qa-debug/*` (mới) — page/client cho UI stream debug/test, gọi `/ai/qa/stream`.
- `frontend/src/components/legal/rag-citation.tsx` (mới) — inline citation marker + hover popover + modal/sheet/sidebar viewer.
- `frontend/src/components/legal/rag-citation-list.tsx` (mới) — danh sách card citation bên dưới answer.
- `frontend/src/components/legal/rag-conversation-sidebar.tsx` (mới) — quản lý hội thoại/lịch sử.
- `frontend/src/components/legal/rag-message.tsx` (mới) — render user/assistant message, answer + inline marker + card list.
- `frontend/src/components/common/SmartScrollButon.tsx` — tái sử dụng cho chat; chỉ sửa nếu thực sự cần và phải báo cáo lại.
- `frontend/src/components/loading/spining.tsx` — tái sử dụng làm loading chung; chỉ sửa nếu thực sự cần và phải báo cáo lại.
- `frontend/src/components/legal/legal-citation.tsx` — chỉ tái sử dụng/refactor nếu cần, không phá component cũ.
- `frontend/src/shared/utils/legal.ts` — chỉ sửa nếu cần đồng bộ type citation.
- `frontend/src/components/ui/*` — chỉ bổ sung nếu thiếu component shadcn cần dùng.

Không sửa: `frontend/src/**/*.test.*`, `backend/**`, `services/**`, `gateway/**`, `docs/contracts/**`, `frontend/package.json` trừ khi bắt buộc và phải báo trước.

---

## 3. Phases / Tasks

### Phase 1 — Types & API clients (sync + stream + history)

- [x] Tạo `qa.types.ts` với các type đúng contract: `QaMode`, `RagCitation`, `RelevantDocument`, `RagConversation`, `RagMessage`, `RagMessageSender`, `RagUsage`, `QaSyncRequest`, `QaSyncResult`, `QaStreamRequest`, `StepName`, `StepStatus`, `QaStreamEvent`/payload `meta`, `step`, `delta`, `done`, `error`.
- [x] Sửa `qa-stream.ts` (giữ lại cho `/qa-debug`):
  - [x] bỏ `import { R } from 'vitest...'` hiện có.
  - [x] gọi đúng `POST ${API_BASE_URL}/ai/qa/stream`; không bắt buộc token (stream no auth).
  - [x] parse SSE robust theo `\n\n`, hỗ trợ event/data nhiều dòng; trả typed callbacks; xử lý abort/error.
- [x] Tạo `qa-api.ts`:
  - [x] `syncQa` gọi `/ai/qa/sync` có auth — luồng chính của `/qa`.
  - [x] `listQaConversations`, `getQaMessages`, `deleteQaConversation` gọi history APIs có auth; type response `Paginated`.
  - [x] Dùng axiosClient/env hiện có; không double camelCase gây lệch field.
- [x] Không dùng `any` mới; không hardcode token/URL.

### Phase 2 — `/qa` sync UI chính + quản lý hội thoại

- [x] Cập nhật `qa-client.tsx` dùng sync API (`syncQa`, có auth) làm luồng hỏi đáp chính của `/qa`; không dùng stream UI cho `/qa`.
- [x] Gửi request, chờ response, hiển thị answer + citations sau khi xử lý xong; loading dùng component chung `Spining`/shared, không tạo style loading riêng; không dùng websocket; không thêm fake step progress.
- [x] Sau khi sync thành công: refresh history và select conversation đang dùng (theo `conversationId` trả về), cập nhật danh sách messages.
- [x] Layout mới:
  - [x] Sidebar/drawer danh sách hội thoại: chọn hội thoại, tạo hội thoại mới (reset state), xóa có confirm; hiển thị title/mode/updatedAt; loading/empty/error dùng component chung.
  - [x] Khu vực chat: danh sách messages user/assistant; nút gửi; câu hỏi gợi ý; lỗi rõ ràng; dùng lại `SmartScrollButon` để scroll-to-bottom.
  - [x] Khi chọn hội thoại lịch sử: gọi `GET /ai/qa/conversations/:id/messages`, render messages; có load more nếu paginated.
- [x] Responsive mobile/desktop; dùng shadcn `Sheet`/`Card`/`Button`/`Badge`/`Textarea` hiện có; giữ theme hiện tại.

### Phase 2b — `/qa-debug` stream debug page

- [x] Tạo/cập nhật `frontend/src/app/(main)/qa-debug/*`: chuyển UI stream hiện tại từ `/qa` sang `/qa-debug` hoặc giữ tương đương; **giữ nguyên trang debug, không xóa**.
- [x] Gọi `POST ${API_BASE_URL}/ai/qa/stream`; parse SSE `meta`/`step`/`delta`/`done`/`error`; có stop/abort.
- [x] Không auth, không ghi DB theo contract; không đưa `/qa-debug` vào menu chính.

### Phase 3 — Citation viewer tương tác (inline marker + card list)

- [x] `rag-citation.tsx`:
  - [x] parse/render citation marker `[n]` tương ứng `citationId`; clickable + hoverable trong answer.
  - [x] Hover → Popover/Hover card preview `citation`, `title`, đoạn `content`.
  - [x] Click → Dialog/Sheet/sidebar xem đầy đủ nội dung luật, `nodeId`, `documentName`, `parentId` nếu có.
  - [x] Fallback nếu citation không khớp id; keyboard/aria; focus ring.
- [x] `rag-citation-list.tsx`: danh sách **card citation** bên dưới answer assistant, dạng card/badge tương tác (không flat text), phong cách NotebookLM/paper citations, cùng hover preview/modal/sidebar.
- [x] `rag-message.tsx`: render assistant answer + inline citations + card citation list; render user message; giữ style hiện tại.
- [x] Bắt buộc dùng skill `ui-ux-pro-max` và shadcn/ui để bố cục đẹp, đồng bộ.

### Phase 4 — History hooks & đồng bộ trạng thái

- [x] `useQaHistory.ts`: query conversations, messages theo conversationId, delete mutation; invalidate cache đúng; xử lý auth/401/403/404.
- [x] Khi delete conversation đang chọn → reset/selected conversation xử lý an toàn; thông báo lỗi/thành công bằng component hiện có (sonner nếu có).
- [x] Dùng lại `SmartScrollButon` cho chat và `spining`/shared cho loading; không tạo style loading riêng.
- [x] Không thêm API/field ngoài contract.

### Phase 5 — Verify & review handoff

- [x] Chạy type-check/lint; không viết test mới.
- [x] Tự soát UI: `/qa` dùng sync làm luồng chính (không stream, không websocket), `/qa-debug` giữ stream; citation có inline marker + card list với hover preview và modal/sheet/sidebar.
- [x] Giao `@reviewer` kiểm tra: đúng contract types/API, tuân thủ RULES code, comment/docstring, đúng UI sync chính + stream debug, citation tương tác không flat.
- [x] Nếu reviewer FAIL → quay lại sửa theo feedback.

---

## 4. Tiêu chí nghiệm thu

- [x] Types frontend khớp camelCase/contract V2; không bịa field.
- [x] `qa-api.ts` có client sync/history đúng endpoint/auth; response envelope/pagination đúng.
- [x] `qa-stream.ts` gọi `/ai/qa/stream` đúng, parse SSE đúng, xử lý abort/error; không còn import vitest lỗi; client giữ lại cho debug.
- [x] `/qa` dùng **sync** làm luồng hỏi đáp chính, có auth, nhận answer + citations sau khi xử lý xong; loading dùng component chung `Spining`/shared; không style loading riêng; **không dùng websocket**; không fake step progress.
- [x] Sau sync thành công, refresh history và select conversation tương ứng.
- [x] `/qa-debug` giữ UI stream hiện tại, gọi `/ai/qa/stream`, không auth/không DB, không nằm trong menu chính; không xóa trang này.
- [x] UI quản lý hội thoại/messages/lịch sử qua history APIs; có chọn/xóa/load messages; chat dùng lại `SmartScrollButon`.
- [x] Citation marker `[n]` clickable/hoverable trong answer + card citation list bên dưới answer; hover xem preview nội dung luật; click mở modal/sheet/sidebar; phong cách NotebookLM/paper citations; không flat UI.
- [x] Dùng shadcn/ui + skill `ui-ux-pro-max`; responsive, accessible.
- [x] Không tạo/sửa test; không sửa backend/gateway/contract; không hardcode token/URL.
- [x] `@reviewer` verdict PASS.

---

## 5. Verify commands

Chạy từ `frontend/`:

```powershell
npm run type-check
npm run lint
```

Không chạy/không tạo test mới trừ khi developer yêu cầu riêng.