# AGENTS.md (backend)

Hướng dẫn chi tiết nằm ở `../AGENTS.md` (repo root) — đọc file đó trước.

## Nhắc nhanh

- Chạy mọi lệnh Python/script từ thư mục `backend/`; venv tại `backend\.venv` (đã cài editable nên `import src...` hoạt động).
- Windows: đặt `$env:PYTHONIOENCODING="utf-8"` trước khi chạy để tránh lỗi in tiếng Việt.
- Neo4j dùng `bolt://localhost:7687` (không dùng `neo4j://` cho instance đơn).
- Notebook chạy với cwd = `backend/notebooks`, đường dẫn là `../data/...`.
- Nhiều module còn rỗng (0 byte): xem mục "Trạng thái code" trong `../AGENTS.md` trước khi chạy lệnh theo README.

## Rules code (bổ sung)

- **Tái sử dụng util:** dùng các util/class có sẵn, không viết lặp logic. `FileUtil` (`src/utils/file_util.py`) chứa hàm thao tác file/folder (đọc/ghi JSON/JSONL/CSV, lấy đường dẫn `backend/`, `data/`, `models/`); thao tác file/folder phải dùng `FileUtil` hoặc util tương ứng.
- **Docstring:** mọi hàm/method phải có docstring mô tả chức năng; có `Args`, `Returns`, `Raises` khi phù hợp. Nội dung trung lập, mô tả hành vi của hàm; không viết ghi chú kiểu cập nhật/thay thế/sửa để làm gì, không giải thích cho cá nhân/team/agent.
- **Kiểu dữ liệu:** khai báo type rõ ràng cho tham số và giá trị trả về; không dùng `Any` khi có thể mô tả cụ thể hơn. Dữ liệu JSON có thể dùng `dict`/`dict[str, object]` khi cấu trúc động. Không dùng `hasattr` cho dữ liệu JSON/dict.
- **Gọi hàm/khởi tạo class:** truyền tham số theo tên (`ten_tham_so=gia_tri`) để rõ nghĩa; tránh truyền positional khi có nhiều tham số hoặc ngữ nghĩa không hiển nhiên.
