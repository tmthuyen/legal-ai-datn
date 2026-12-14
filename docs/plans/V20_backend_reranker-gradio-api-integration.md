# V20 — Tích hợp tùy chọn Reranker qua Gradio Space API (`gradio_api`) và cấu hình mặc định `local`

> Ngày cập nhật: 2026-12-14  
> File liên quan: `backend/config/config.json`, `backend/src/api/api_schemas.py`, `backend/src/common/setting_config.py`, `backend/src/common/container.py`, `backend/src/retrieval/reranker.py`, `backend/src/retrieval/retrieval_service.py`, `backend/tests/unit/retrieval/test_reranker.py`, `backend/scripts/test_post_flat_rerank.py`

## 1. Tóm tắt thay đổi

Bổ sung tùy chọn `reranker_backend` cho `CrossEncoderReranker` để chuyển qua lại giữa chạy model trên máy (`local`) và gọi Hugging Face Space qua `gradio_client` (`gradio_api`), đồng thời ghép `citation` + `title` vào đầu văn bản khi chấm điểm trong `_format_candidate_passage` mà không làm thay đổi `content` gốc.

Mặc định hiện tại để **`reranker_backend = "local"`** (trong `backend/config/config.json`, `ConfigData` và `Settings`) để giữ nguyên hành vi nạp `BAAI/bge-reranker-v2-m3` cục bộ.

---

## 2. Hướng dẫn đổi sang dùng Gradio Space API (`gradio_api`)

Khi chạy trên máy yếu hoặc muốn giảm tải RAM/CPU lúc demo, đổi sang Space API theo một trong hai cách:

### Cách 1: Sửa trong `backend/config/config.json` (khởi động lại backend)

Đổi `reranker_backend` thành `"gradio_api"` và kiểm tra `reranker_api_space`, `reranker_api_name`:

```json
{
  "reranker_enabled": true,
  "reranker_backend": "gradio_api",
  "reranker_api_space": "tmtdev/bge-reranker-v2-m3-api",
  "reranker_api_name": "/rerank",
  "reranker_model_name": "BAAI/bge-reranker-v2-m3"
}
```

> Lưu ý: `container.py` ưu tiên lấy cấu hình từ `config/config.json` (`ConfigData`) trước, nếu thiếu mới lấy từ `Settings` / `.env`. Muốn cấu hình qua biến môi trường thì đặt `RERANKER_BACKEND=gradio_api`, `RERANKER_API_SPACE`, `RERANKER_API_NAME` trong `backend/.env` (khi trường tương ứng trong `config.json` không set).

### Cách 2: Đổi trực tiếp qua API khi server đang chạy

Gửi request `PUT /config` (route cấu hình trong `backend/src/api/routes/config_route.py`):

```json
{
  "reranker_backend": "gradio_api",
  "reranker_api_space": "tmtdev/bge-reranker-v2-m3-api",
  "reranker_api_name": "/rerank"
}
```

`RetrievalService._resolve_reranker(config_data)` kiểm tra cache theo khóa `(backend, api_space, model_name, device)` nên đổi cấu hình xong có thể áp dụng ngay cho các truy vấn sau.

---

## 3. Các điểm kỹ thuật đã xử lý trong code

- **`backend/src/retrieval/reranker.py`**
  - `_format_candidate_passage(node)`: tự thêm `citation` và `title` lên đầu đoạn gửi qua Cross-Encoder nếu trong phần đầu nội dung chưa có; giữ nguyên `node["content"]` để không gây lặp khi format `LEGAL_CONTEXT`.
  - `_extract_gradio_logits(payload, texts)`: Space có thể trả `results` đã sort theo score giảm dần, nên ưu tiên đọc `debug.logits` (đúng thứ tự input) hoặc map ngược lại theo từng chuỗi `text` trong `texts` để không lệch điểm giữa các điều luật.
  - Fallback khi `backend == "gradio_api"`: nếu Space bị sleep, timeout hoặc lỗi mạng, `rerank()` ghi log warning và giữ nguyên thứ tự Stage 1 kèm hậu tố `+rerank_fallback` trong `retrieval_source` thay vì làm sập request.
- **`backend/src/retrieval/retrieval_service.py` & `backend/src/common/container.py`**
  - Truyền `backend`, `api_space`, `api_name` từ `ConfigData` / `Settings` xuống `CrossEncoderReranker`.
  - Khi `reranker_backend == "gradio_api"`, lỗi kết nối lúc startup chỉ log warning và thử kết nối lại khi có query; với `local` vẫn raise lỗi nếu load model thất bại.

---
