# Spec: Danh mục tính năng cập nhật — Legal AI

> Phiên bản: 1.0 — 2026-12-30
> Trạng thái: Đã triển khai code cho nhóm đã làm; chờ smoke live
> Phạm vi: tổng hợp các tính năng đã triển khai trong đợt cập nhật (V31–V32), các tính năng đề xuất chưa làm, và các tính năng đã chốt bỏ.
> Tài liệu liên quan:
> - `docs/contracts/API_CONTRACT_V2.md`
> - `docs/plans/V31_backend_qa-verification-persistence-and-run-viewer.md`
> - `docs/plans/V32_backend_feedback-admin-analytics-health.md`

---

## 1. Quy ước trạng thái

| Ký hiệu | Ý nghĩa |
| --- | --- |
| **Đã làm** | Đã có code backend/frontend và test/build tương ứng |
| **Đề xuất** | Đã từng nêu trong phân tích tính năng nhưng chưa triển khai |
| **Đã bỏ** | Đã chốt không làm, không đưa vào backlog |

---

## 2. Tính năng đã triển khai

### 2.1. Nhóm QA & hội thoại

| Mã | Tính năng | Mô tả | Actor | Trạng thái |
| --- | --- | --- | --- | --- |
| QA-01 | Hỏi đáp RAG | Gọi pipeline hỏi đáp pháp luật, hỗ trợ mode `content` và `scenario` | User đã đăng nhập | Đã làm |
| QA-02 | Lưu hội thoại & tin nhắn | Lưu conversation, message user/assistant, citations vào PostgreSQL | User | Đã làm |
| QA-03 | CRUD hội thoại | Tạo, liệt kê, đổi tên, xoá mềm hội thoại; lưu message theo hội thoại | Owner | Đã làm |
| QA-04 | Sửa fact extraction params | Đọc đúng `task_params.legal_fact_extraction` thay vì key sai; fallback `task_cfg.params` | Hệ thống | Đã làm |
| QA-05 | Lưu đầy đủ facts & verification | Lưu `facts`, `missing_facts`, `evidence`, `grounding_dropped`, `predicate_names`, `results`, `verified_results` vào `rag_run_steps.output_data` | Hệ thống | Đã làm |
| QA-06 | Xem run theo hội thoại | API danh sách run của một hội thoại, phân trang | Owner hoặc admin | Đã làm |
| QA-07 | Xem chi tiết run | API chi tiết run kèm các step; owner hoặc admin | Owner hoặc admin | Đã làm |
| QA-08 | Panel Căn cứ pháp lý | Hiển thị `relevantLaws` / `relevantDocuments` trên `/qa`, mặc định collapsed | User | Đã làm |
| QA-09 | Khối Kết quả kiểm chứng | Chỉ hiện với `scenario`; collapsed, lazy-load run detail; hiển thị summary/facts/rule hoặc thông báo lý do không có kết quả | User | Đã làm |
| QA-10 | Copy câu trả lời | Copy nội dung câu trả lời kèm citations, có trạng thái đã copy | User | Đã làm |
| QA-11 | Citation viewer | Xem chi tiết điều luật/trích dẫn từ câu trả lời | User | Đã có sẵn (không làm mới) |

### 2.2. Nhóm Feedback câu trả lời

| Mã | Tính năng | Mô tả | Actor | Trạng thái |
| --- | --- | --- | --- | --- |
| FB-01 | Đánh giá 👍/👎 | Hai nút Hữu ích / Chưa tốt dưới message assistant trên `/qa` | User | Đã làm |
| FB-02 | Giới hạn owner | Chỉ chủ hội thoại được tạo/sửa/xoá feedback; `userId` lấy từ JWT | Owner | Đã làm |
| FB-03 | Một feedback/user/message | Ràng buộc unique `(user_id, message_id)`, hành vi upsert | Hệ thống | Đã làm |
| FB-04 | Bấm lại để bỏ | Bấm lại nút đang chọn sẽ xoá feedback | User | Đã làm |
| FB-05 | Lý do khi 👎 | Chọn lý do cố định: `sai_can_cu`, `thieu_du_kien`, `ket_luan_sai`, `khong_lien_quan`, `khac` | User | Đã làm |
| FB-06 | Comment tối đa 1000 ký tự | Textarea góp ý thêm, trim, tối đa 1000 ký tự | User | Đã làm |
| FB-07 | Reload giữ trạng thái | API messages trả feedback của current user cho message assistant | Hệ thống | Đã làm |
| FB-08 | Migration feedback | Bảng `rag_message_feedback` + Alembic `v26_create_rag_message_feedback` | Hệ thống | Đã làm |

### 2.3. Nhóm Admin

| Mã | Tính năng | Mô tả | Actor | Trạng thái |
| --- | --- | --- | --- | --- |
| AD-01 | Dashboard tổng quan | Card user, hội thoại, câu hỏi từ Go analytics | Admin | Đã làm |
| AD-02 | Thống kê run QA | Tổng run, thành công, thất bại, running, nội dung/scenario, latency TB, run có kiểm chứng, run thiếu dữ kiện | Admin | Đã làm |
| AD-03 | Thống kê feedback | Tổng feedback, 👍, 👎, tỷ lệ hài lòng, số lượng theo lý do | Admin | Đã làm |
| AD-04 | Trend 7/30 ngày | Chọn 7 hoặc 30 ngày; biểu đồ run và feedback theo ngày bằng shadcn Chart, có bảng dữ liệu fallback | Admin | Đã làm |
| AD-05 | Danh sách run toàn hệ thống | Lọc theo mode, status, user (email/username/họ tên), khoảng ngày; phân trang | Admin | Đã làm |
| AD-06 | Xem chi tiết run | Sheet chi tiết run + steps từ trang admin | Admin | Đã làm |
| AD-07 | Cấu hình runtime | Xem/sửa JSON cấu hình thô qua `/config` | Admin | Đã làm |
| AD-08 | Trang health hệ thống | Hiển thị trạng thái dịch vụ, kết nối, tài nguyên CPU/RAM/uptime; nút làm mới | Admin | Đã làm |
| AD-09 | Quản lý người dùng | Trang quản lý user hiện có của hệ thống | Admin | Đã có sẵn (không thuộc đợt này) |

### 2.4. Nhóm Health & giám sát

| Mã | Tính năng | Mô tả | Actor | Trạng thái |
| --- | --- | --- | --- | --- |
| HL-01 | Health tổng quát | `/health` trả `status`, `appName`, `appVersion`, `servicesReady`, `neo4jConnected` | Public | Đã làm |
| HL-02 | CPU/RAM/Uptime | `/health` trả thêm `cpuPercent`, `ramUsedMb`, `ramTotalMb`, `ramPercent`, `uptimeSeconds` | Public | Đã làm |
| HL-03 | Chịu lỗi metrics | Thiếu/lỗi `psutil` vẫn trả 200, các field metrics `null` | Hệ thống | Đã làm |
| HL-04 | Admin health UI | Card CPU/RAM/uptime, progress bar có nhãn text, `—` khi null | Admin | Đã làm |

### 2.5. Nhóm hạ tầng & tài liệu hỗ trợ

| Mã | Hạng mục | Trạng thái |
| --- | --- | --- |
| IN-01 | Migration `v26_create_rag_message_feedback` | Đã làm |
| IN-02 | Cập nhật `docs/contracts/API_CONTRACT_V2.md` (feedback, admin stats, health) | Đã làm |
| IN-03 | Test backend: feedback, admin stats, run persistence, health metrics | Đã làm |
| IN-04 | Kiểm tra frontend: type-check, ESLint, build | Đã làm |
| IN-05 | Smoke test live PostgreSQL/Docker với dữ liệu thật | Chưa làm |

---

## 3. Tính năng đề xuất nhưng chưa triển khai

Các tính năng dưới đây đã từng được nêu trong phân tích, hiện **chưa có code** và không nằm trong phạm vi đợt cập nhật này.

| Mã | Tính năng | Độ lớn | Model/API | Ghi chú |
| --- | --- | --- | --- | --- |
| P-01 | Hỏi bổ sung dữ kiện còn thiếu | M | Dùng LLM hiện tại | Gọi lại pipeline với câu hỏi bổ sung |
| P-02 | Scenario Builder | M | Không cần model mới nếu chỉ dựng form từ rule | Cân nhắc bỏ nếu retrieval sai làm gợi ý sai |
| P-03 | So sánh `content` vs `scenario` | M | Dùng LLM + embedding/reranker hiện có | Chạy pipeline 2 lần và so sánh kết quả |
| P-04 | Báo cáo phân tích vụ việc | M | Dùng LLM hiện tại cho diễn giải, ghép dữ liệu bằng code | Kết hợp facts/rules/verification/citations |
| P-05 | So sánh 2 điều luật/phương án | M | Diff văn bản không cần model; so sánh ngữ nghĩa dùng LLM hiện tại | Cần endpoint mới |
| P-06 | Giải thích kết quả kiểm chứng | M | Template không cần model; diễn giải tự nhiên dùng LLM hiện tại | Có thể làm template trước |
| P-07 | Trang chi tiết văn bản pháp luật | M/L | Không cần model | Dữ liệu từ Neo4j + UI |
| P-08 | Legal Explorer đầy đủ | L | Không cần LLM; tìm kiếm dùng embedding `vnlegal-lal` | Cây phân cấp + quan hệ graph |
| P-09 | Streaming QA có lưu DB | L | Dùng LLM hiện tại | Hiện streaming V2 chưa auth/DB |
| P-10 | Trang danh sách feedback riêng | S/M | Không cần model | Hiện chỉ có thống kê tổng hợp trên dashboard |

---

## 4. Tính năng đã chốt bỏ — không làm

Các mục dưới đây **không triển khai** và **không đưa vào backlog**.

| Mã | Tính năng bị bỏ | Lý do/chốt |
| --- | --- | --- |
| D-01 | OCR PDF/ảnh scan | Cần model/API OCR riêng, ngoài hạ tầng hiện tại |
| D-02 | Voice input/output (STT/TTS) | Cần API STT/TTS riêng, ngoài hạ tầng hiện tại |
| D-03 | LLM judge chấm điểm độc lập | Cần model/API riêng, không bắt buộc cho web |
| D-04 | Phân loại ý định/NER chuyên sâu | Không bắt buộc, không đủ nguồn lực |
| D-05 | Tóm tắt văn bản pháp luật dài | Bỏ khỏi backlog |
| D-06 | Tóm tắt hội thoại / gợi ý câu hỏi tiếp | Bỏ do model 4B context không gánh được hội thoại dài |
| D-07 | Guardrail coverage retrieval/rule | Đã chốt không làm |
| D-08 | Tự động lưu `conversation.mode` | Giữ cơ chế hiện tại, không sửa |
| D-09 | Tìm kiếm/lọc/gim hội thoại | Đã chốt không làm |
| D-10 | Audit log | Ngoài phạm vi |
| D-11 | Quản lý người dùng nâng cao | Ngoài phạm vi |
| D-12 | Quản lý graph/corpus trên admin | Ngoài phạm vi |
| D-13 | Evaluation dashboard | Ngoài phạm vi |

---

## 5. Phân loại tổng hợp

### 5.1. Theo nhóm chức năng

| Nhóm | Đã làm | Đề xuất chưa làm | Đã bỏ |
| --- | --- | --- | --- |
| QA & hội thoại | QA-01 → QA-10 | P-01, P-02, P-03, P-04, P-05, P-06, P-09 | D-07, D-08 |
| Feedback | FB-01 → FB-08 | P-10 | — |
| Admin | AD-01 → AD-09 | — | D-10, D-11, D-12, D-13 |
| Health & giám sát | HL-01 → HL-04 | — | — |
| Legal knowledge | QA-11 (đã có sẵn) | P-07, P-08 | — |
| AI mở rộng | — | — | D-01 → D-06 |
| Hạ tầng/tài liệu | IN-01 → IN-04 | IN-05 (smoke live) | — |

### 5.2. Theo độ lớn công việc

| Độ lớn | Đã làm | Đề xuất chưa làm |
| --- | --- | --- |
| S | QA-04, QA-05, QA-06, QA-07, QA-08, QA-10, FB-01 → FB-08, AD-07, AD-08, HL-01 → HL-04, IN-01 → IN-04 | P-10 |
| M | QA-09, AD-01 → AD-06 | P-01, P-02, P-03, P-04, P-05, P-06 |
| L | — | P-07, P-08, P-09 |

### 5.3. Theo model/API

| Nhóm | Các tính năng |
| --- | --- |
| Không cần model | QA-04, QA-05, QA-06, QA-07, QA-08, QA-10, FB-01 → FB-08, AD-01 → AD-09, HL-01 → HL-04, IN-01 → IN-04, P-07, P-10 |
| Dùng LLM hiện tại | P-01, P-03 (phần ngữ nghĩa), P-04 (phần diễn giải), P-06 (phần diễn giải), P-09 |
| Dùng embedding/reranker sẵn có | QA-01 (retrieval), P-03, P-08 |
| Cần model/API riêng | D-01, D-02, D-03, D-04 (**đã bỏ, không làm**) |

---

## 6. Ghi chú kiểm chứng

- Backend unit test đã pass cho nhóm đã làm: feedback, admin stats, run persistence, health metrics (`17 passed`).
- Frontend đã pass type-check, ESLint các file sửa và production build.
- Alembic head hiện tại: `v26_create_rag_message_feedback`.
- Chưa có smoke live trên PostgreSQL/Docker thật; cần chạy `alembic upgrade head` và kiểm tra thủ công luồng feedback, dashboard 7/30 ngày, `/admin/health`.
- Chưa commit/push theo yêu cầu.
