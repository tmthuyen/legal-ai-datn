# Spec: Lưu trữ Hội thoại, Tin nhắn và Chi tiết Run/Steps cho RAG Pháp luật

## Assumptions (Giả định)

1. **Database dùng chung:** Hệ thống sử dụng cùng một instance **PostgreSQL** với `services/server` (Golang), nhưng dùng **các bảng độc lập** (tiền tố `rag_`) để không xung đột với `conversations` và `messages` hiện tại của Golang.
2. **Định danh người dùng:** `user_id` (UUID) được truyền từ lớp gọi (API/Gateway hoặc `None` nếu là phiên ẩn danh/test nội bộ), không tạo bảng `users` mới ở Python backend.
3. **Thay thế/Bổ sung `RAGRunStore`:** `RAGRunStore` hiện tại ghi file JSON vào `src/rag/rag_runs/`. Thiết kế mới sẽ lưu vào PostgreSQL (có thể giữ fallback JSON nếu cần, hoặc cấu hình qua settings).
4. **Dữ liệu từng bước:** Các bước trong `LegalRAGService.run_pipeline` và `run_pipeline_sync` gồm: `retrieval`, `rule_retrieval`, `fact_extraction`, `verification`, `generation` (sinh câu trả lời & citations).

→ Nếu có giả định nào chưa đúng, hãy phản hồi để điều chỉnh trước khi sang bước Plan.

---

## 1. Objective

Thiết kế và chuẩn hóa hệ thống lưu trữ hội thoại, tin nhắn và nhật ký thực thi chi tiết (runs & steps) cho luồng hỏi đáp pháp luật RAG (`backend/src/rag/rag_service.py`) trên cùng database PostgreSQL với service Golang nhưng hoàn toàn độc lập về schema/bảng.

### Thiết kế Database (4 bảng độc lập, tiền tố `rag_`)

1. **`rag_conversations`** — Phiên hội thoại hỏi đáp RAG
   - `id` (`UUID`, PK, `gen_random_uuid()`)
   - `user_id` (`UUID`, nullable, indexed) — liên kết logic tới user (không nhất thiết FK cứng nếu muốn tách biệt migration)
   - `title` (`VARCHAR(255)`, not null, default `'Cuộc trò chuyện mới'`)
   - `mode` (`VARCHAR(20)`, not null, default `'content'`) — `'content'` | `'scenario'`
   - `created_at`, `updated_at`, `deleted_at` (`TIMESTAMPTZ`)

2. **`rag_messages`** — Tin nhắn trong hội thoại RAG
   - `id` (`UUID`, PK, `gen_random_uuid()`)
   - `conversation_id` (`UUID`, FK -> `rag_conversations.id` ON DELETE CASCADE, indexed)
   - `sender` (`VARCHAR(10)`, not null) — `'user'` | `'assistant'`
   - `content` (`TEXT`, not null)
   - `citations` (`JSONB`, nullable) — danh sách trích dẫn luật (chỉ có ở tin nhắn `assistant`)
   - `metadata` (`JSONB`, nullable) — thông tin phụ (vd: `mode`, `relevant_documents`)
   - `created_at` (`TIMESTAMPTZ`, not null)

3. **`rag_runs`** — Mỗi lần thực thi pipeline RAG cho một câu hỏi
   - `id` (`UUID`, PK, `gen_random_uuid()`)
   - `run_code` (`VARCHAR(64)`, unique, not null) — giữ tương thích mã `YYYYMMDD_HHMMSS_<hex>` của `RAGRunStore`
   - `conversation_id` (`UUID`, FK -> `rag_conversations.id` ON DELETE SET NULL, nullable, indexed)
   - `user_message_id` (`UUID`, FK -> `rag_messages.id` ON DELETE SET NULL, nullable)
   - `assistant_message_id` (`UUID`, FK -> `rag_messages.id` ON DELETE SET NULL, nullable)
   - `mode` (`VARCHAR(20)`, not null) — `'content'` | `'scenario'`
   - `status` (`VARCHAR(20)`, not null) — `'running'` | `'success'` | `'failed'`
   - `input_text` (`TEXT`, not null)
   - `answer_text` (`TEXT`, nullable)
   - `config_snapshot` (`JSONB`, nullable) — snapshot `ConfigData` tại thời điểm chạy
   - `latency_ms` (`DOUBLE PRECISION`, nullable)
   - `error_message` (`TEXT`, nullable)
   - `created_at`, `completed_at` (`TIMESTAMPTZ`)

4. **`rag_run_steps`** — Chi tiết từng bước của một `rag_run`
   - `id` (`UUID`, PK, `gen_random_uuid()`)
   - `run_id` (`UUID`, FK -> `rag_runs.id` ON DELETE CASCADE, not null, indexed)
   - `step_name` (`VARCHAR(50)`, not null) — `'retrieval'` | `'rule_retrieval'` | `'fact_extraction'` | `'verification'` | `'generation'`
   - `step_order` (`SMALLINT`, not null) — thứ tự thực thi (1, 2, 3...)
   - `status` (`VARCHAR(20)`, not null) — `'completed'` | `'skipped'` | `'failed'`
   - `input_data` (`JSONB`, nullable)
   - `output_data` (`JSONB`, nullable) — chứa kết quả đặc thù của bước (vd: `relevant_laws`, `facts`, `verified_results`, `citations`)
   - `stats` (`JSONB`, nullable) — thống kê bước (vd: `rule_retrieval_stats`, `attempts`, `usage`)
   - `latency_ms` (`DOUBLE PRECISION`, nullable)
   - `error_message` (`TEXT`, nullable)
   - `created_at` (`TIMESTAMPTZ`, not null)

---

## 2. Tech Stack

- **Language:** Python 3.11 (`backend/.venv`)
- **Database:** PostgreSQL (dùng chung instance với `services/server`)
- **ORM / Driver:** SQLAlchemy 2.x + `psycopg` (hoặc `psycopg2-binary`) — quản lý qua `backend/pyproject.toml`
- **Config:** `get_settings()` trong `src/common/setting_config.py`
- **Logging:** `setup_logger()` trong `src/utils/logger.py`

---

## 3. Commands

Mọi lệnh chạy từ thư mục `backend/`:

```powershell
# Kích hoạt môi trường ảo
.\.venv\Scripts\activate

# Cài đặt dependencies (sau khi thêm sqlalchemy/psycopg)
pip install -e ".[dev]"

# Chạy kiểm tra / test (khi có)
$env:PYTHONIOENCODING="utf-8"
pytest
```

---

## 4. Project Structure

```text
backend/
├── src/
│   ├── common/
│   │   ├── container.py          # Wiring DB session / repository / RAGRunStore
│   │   └── setting_config.py     # Thêm cấu hình PostgreSQL DSN nếu chưa có
│   ├── rag/
│   │   ├── rag_service.py        # Gọi lưu conversation, message, run và từng step
│   │   ├── rag_run_store.py      # Cập nhật hoặc bổ sung PostgresRAGRunStore
│   │   └── models.py (dự kiến)   # ORM models cho 4 bảng rag_*
│   └── api/
│       └── routes/               # (Nếu mở API lịch sử hội thoại RAG)
```

---

## 5. Code Style

- Tuân thủ `black` (line-length 88) và `isort` (profile black).
- Mọi class/method Python phải có docstring rõ ràng (tiếng Việt nhất quán với repo).
- Không dùng `os.getenv` trực tiếp trong `src/`, dùng `get_settings()`.
- Không dùng `import logging`, dùng `setup_logger()`.

```python
class RAGRunRepository:
    """Repository thao tác dữ liệu rag_runs và rag_run_steps trên PostgreSQL."""

    def create_run(self, run_code: str, mode: str, input_text: str) -> UUID:
        """Tạo bản ghi run mới với trạng thái running."""
        ...
```

---

## 6. Testing Strategy

- Unit test cho repository / store (mock session hoặc dùng SQLite/test DB) kiểm tra:
  - Tạo conversation & message.
  - Tạo run và lưu đủ các `rag_run_steps` theo đúng `step_order` cho cả `mode="content"` và `mode="scenario"`.
  - Xử lý lỗi khi một bước bị `failed` vẫn lưu được trạng thái lỗi mà không làm mất trace các bước trước đó.

---

## 7. Boundaries

- **Always:**
  - Dùng tiền tố `rag_` cho tất cả bảng mới.
  - Tách biệt hoàn toàn khỏi bảng `conversations` và `messages` của Golang.
  - Lưu được từng bước (`rag_run_steps`) ngay cả khi pipeline lỗi giữa chừng.
- **Ask first:**
  - Thay đổi schema bảng hoặc thêm thư viện mới vào `pyproject.toml`.
  - Quyết định có xóa/bỏ cơ chế ghi file JSON của `RAGRunStore` hay giữ song song.
- **Never:**
  - Sửa đổi bảng `conversations` hoặc `messages` hiện tại của `services/server` (Golang).
  - Commit file `.env` hoặc thông tin kết nối database.

---

## 8. Success Criteria

- [ ] 4 bảng `rag_conversations`, `rag_messages`, `rag_runs`, `rag_run_steps` được định nghĩa rõ ràng, độc lập trên cùng PostgreSQL database.
- [ ] Mỗi lần chạy `run_pipeline` hoặc `run_pipeline_sync` đều lưu được 1 `rag_runs` và N `rag_run_steps` tương ứng với các bước đã thực thi.
- [ ] Hội thoại và tin nhắn hỏi đáp RAG được lưu vào `rag_conversations` và `rag_messages`, liên kết được với `rag_runs`.
- [ ] Không ảnh hưởng đến luồng chat/truy xuất hiện tại của `services/server` (Golang).

---

## 9. Open Questions

1. **Migration:** Bạn muốn quản lý tạo bảng `rag_*` bằng Alembic bên Python, SQL script thuần, hay SQLAlchemy `create_all` khi khởi động?
2. **File JSON cũ:** Có cần giữ `RAGRunStore` ghi file JSON song song với PostgreSQL không, hay chuyển hẳn sang PostgreSQL?
3. **API lịch sử:** Giai đoạn này chỉ thiết kế tầng lưu trữ (DB + Store/Repository + tích hợp vào `rag_service.py`) hay cần thêm luôn API endpoints đọc lịch sử `rag_conversations` / `rag_runs`?
