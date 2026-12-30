# V32 — Feedback, Admin Analytics & Health CPU/RAM

> Trạng thái: **Đã triển khai — chờ review/smoke live**
> Người thực hiện: agent
> Cập nhật: 2026-12-30
> Module liên quan: `backend/src/rag/*`, `backend/src/api/*`, `backend/src/utils/system_metrics.py`, `backend/alembic/versions/*`, `backend/tests/unit/*`, `frontend/src/shared/types/qa.types.ts`, `frontend/src/lib/*`, `frontend/src/hooks/tankstack/*`, `frontend/src/components/legal/rag-message.tsx`, `frontend/src/components/ui/chart.tsx`, `frontend/src/app/(admin-layout)/admin/*`, `docs/contracts/API_CONTRACT_V2.md`
> Phạm vi: feedback 👍/👎 cho assistant message, thống kê feedback + trend 7/30 ngày trên dashboard admin bằng shadcn Chart, health CPU/RAM/uptime.

---

## 1. Quyết định đã chốt

- Feedback chỉ gắn với message `assistant` trên `/qa`, owner-only, 1 feedback/user/message (upsert).
- Feedback gồm `rating` (`up`/`down`), lý do cố định khi `down` (`sai_can_cu`, `thieu_du_kien`, `ket_luan_sai`, `khong_lien_quan`, `khac`), comment optional tối đa 1000 ký tự.
- Admin chỉ xem thống kê tổng hợp feedback; chưa làm trang danh sách feedback riêng.
- Admin analytics giữ card hiện có, bổ sung feedback + trend 7/30 ngày bằng shadcn Chart (Recharts wrapper), không gọi Recharts trực tiếp, không hardcode màu inline.
- Health mở rộng `/health` với `cpuPercent`, `ramUsedMb`, `ramTotalMb`, `ramPercent`, `uptimeSeconds`; giữ `/health` không role guard.
- Migration mới `rag_message_feedback`; không sửa bảng cũ.
- Không thêm LLM/model/API ngoài; không làm audit log/quản lý user nâng cao/graph-corpus/evaluation dashboard.

## 2. Công việc

### Phase 1 — DB & migration
- [x] Thêm ORM `RagMessageFeedback` vào `backend/src/rag/model_db.py`.
- [x] Thêm Alembic revision `v26_create_rag_message_feedback.py` (down_revision `v25_create_rag_tables`, bảng + unique + index).

### Phase 2 — Backend feedback
- [x] Schemas `QaFeedbackUpsertRequest`, `QaFeedbackResponse`; thêm `feedback` vào `RagMessageResponse`.
- [x] Repository: lấy assistant message owner, upsert/delete feedback, map feedback theo message, stats feedback + daily counts.
- [x] Service: `upsert_message_feedback`, `delete_message_feedback`, attach feedback vào `list_messages`.
- [x] Routes: `PUT /qa/messages/{message_id}/feedback`, `DELETE /qa/messages/{message_id}/feedback`.

### Phase 3 — Backend admin analytics
- [x] Mở rộng `get_admin_stats` + `GET /qa/admin/stats?days=7|30` với feedback counts/reasons + daily trend runs/feedback.
- [x] Giữ admin guard hiện có.

### Phase 4 — Backend health
- [x] Thêm `psutil` dependency; tạo `src/utils/system_metrics.py` (an toàn khi thiếu psutil).
- [x] Mở rộng `HealthData` + `/health` route; giữ không role guard.

### Phase 5 — Frontend feedback
- [x] Types/API/hooks feedback; UI 👍/👎 + form lý do/comment dưới message assistant; reload giữ trạng thái.

### Phase 6 — Frontend admin analytics & health
- [x] Dashboard dùng shadcn Chart cho trend runs/feedback 7/30 ngày, card feedback, bảng đếm lý do; loading/empty/error đúng UX.
- [x] Health page thêm card CPU/RAM/uptime.

### Phase 7 — Kiểm thử & tài liệu
- [x] Cập nhật `docs/contracts/API_CONTRACT_V2.md`.
- [x] Backend pytest: feedback (owner/upsert/non-owner/reason/delete/list), admin stats, health metrics.
- [x] Frontend: type-check, eslint, build.

## 3. Acceptance criteria

- Feedback lưu DB, owner-only, upsert/xoá đúng, reload còn trạng thái; feedback của user khác không lộ.
- Admin dashboard thấy thống kê feedback + chart trend 7/30 ngày, có fallback bảng cho accessibility.
- `/health` trả metrics CPU/RAM/uptime; `/admin/health` hiển thị đúng, có `—` nếu null.
- Không thay đổi payload `/qa/sync`/SSE, mode content/scenario, CitationSheet/run detail sheet.
- Migration upgrade/downgrade hợp lệ; không commit/push nếu chưa được yêu cầu.

## 4. Ghi chú triển khai

- Danh mục tính năng cập nhật (đã làm / đề xuất / đã bỏ): `docs/specs/SPEC-feature-inventory.md`.
- Plan chi tiết đã soạn tại `C:\Users\THUYEN\.opencode\plan\plan_feedback_admin_analytics_health.md`.
