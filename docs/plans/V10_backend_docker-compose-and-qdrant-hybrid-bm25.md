# V10 — Docker Compose (Qdrant + PostgreSQL) & Qdrant Native Hybrid (Dense + Sparse BM25)

> **Trạng thái:** Hoàn thành 100% (Đã nạp 1.045 điều luật `dense + bm25`)  
> **Thời gian:** 2026-12-05  
> **Phạm vi (Scope):** `docker-compose.yml`, `backend/src/vector/**`, `backend/src/retrieval/**`, `backend/src/common/container.py`, `backend/src/eval/runner_eval.py`, `backend/src/graph/sync_verifier.py`, `backend/scripts/migrate_chroma_to_qdrant.py`  
> **Next index theo `PLAN_INDEX.md`:** `10`  
> **Kế thừa:** [V9_backend_migrate-chromadb-to-qdrant.md](./V9_backend_migrate-chromadb-to-qdrant.md) (đã chuyển Dense Vector sang Qdrant).

---

## 1. Mục Tiêu Đã Triển Khai

1. **Hạ tầng Docker Compose cho Qdrant & PostgreSQL (`docker-compose.yml`):**
   - Dựng container `legal-ai-qdrant` (cổng `6333` HTTP/Dashboard và `6334` gRPC, volume `qdrant_storage`) để cả nhóm dùng chung và thao tác trực quan qua Web Dashboard `http://localhost:6333/dashboard/`.
   - Dựng container `legal-ai-postgres` (`postgres:15-alpine`, cổng `5432`, user/password/db `legalai`) khớp với cấu hình của `services/server`.
2. **Đưa BM25 Lexical lên Qdrant (Named Vectors: `dense` + `bm25`):**
   - Lưu cả **Dense Vector** (`darklethelong/vnlegal-lal`, 1024d Cosine) và **Sparse Vector** (`bm25` với `Modifier.IDF`) trên cùng 1 Point (`UUID5` từ `node_id`) trong collection `legal_articles`.
   - Tách bộ mã hóa tiếng Việt pháp lý thành module dùng chung (`sparse_bm25.py`), thực hiện Hybrid Search qua `Prefetch` + `Fusion.RRF` trực tiếp trên Qdrant engine thay vì giữ index `BM25Okapi` trên RAM Python.

---

## 2. Chi Tiết Thiết Kế & Triển Khai

### 2.1. Docker Compose & Biến Môi Trường

- **`docker-compose.yml` (thư mục gốc):**
  - `qdrant`: `qdrant/qdrant:latest`, ports `6333:6333`, `6334:6334`, volume `qdrant_storage:/qdrant/storage`.
  - `postgres`: `postgres:15-alpine`, port `${DB_PORT:-5432}:5432`, healthcheck `pg_isready`.
- **`backend/.env.example` & `backend/.env`:**
  - Cập nhật `VECTOR_BACKEND=qdrant`, `QDRANT_COLLECTION=legal_articles`, `QDRANT_URL=http://localhost:6333` (chế độ comment trong `.env` khi chạy local file, bỏ comment khi chạy Docker).

### 2.2. Bộ Mã Hóa Sparse BM25 (`backend/src/vector/sparse_bm25.py`)

- `tokenize_vietnamese_legal()`: Chuẩn hóa Unicode NFC, tách âm tiết và sinh bigram cho thuật ngữ pháp lý tiếng Việt (`bồi_thường`, `thiệt_hại`, `đặt_cọc`...).
- `token_to_sparse_id()`: Băm token sang ID 31-bit tất định bằng `zlib.crc32(token.encode("utf-8")) & 0x7FFFFFFF`.
- `encode_bm25_documents()`: Tính trọng số bão hòa BM25 TF ($k_1 = 1.5, b = 0.75$) theo độ dài tài liệu và `avgdl` để nhân với `Modifier.IDF` của Qdrant.
- `encode_bm25_query()`: Sinh `(indices, values)` cho câu truy vấn.

### 2.3. Nâng Cấp `QdrantVectorStore` (`backend/src/vector/qdrant_store.py`)

- **Schema collection mới:**
  - `vectors_config={"dense": VectorParams(size=dimension, distance=Distance.COSINE)}`
  - `sparse_vectors_config={"bm25": SparseVectorParams(modifier=Modifier.IDF)}`
- **Các phương thức tìm kiếm:**
  - `query()`: Dense search trên `"dense"`, chuẩn hóa Cosine `[-1, 1]` $\rightarrow$ `[0.0, 1.0]`.
  - `query_sparse()`: Sparse BM25 search trên `"bm25"`.
  - `query_hybrid()`: Hybrid Search dùng `Prefetch` (`using="dense"` + `using="bm25"`) và `FusionQuery(fusion=Fusion.RRF)`.
- **Tương thích ngược:** Hỗ trợ đọc cả collection cũ (unnamed vector), `get()` trích xuất vector `"dense"` dạng phẳng, và `_QdrantCollectionProxy` hỗ trợ `.count()` / `.get()` cho `runner_eval.py`.

### 2.4. Đấu Nối Retrieval, DI & Migration

- **`backend/src/retrieval/hybrid.py`:**
  - `BM25Searcher` nhận `vector_store`; khi `has_sparse_bm25=True` sẽ truy vấn `query_sparse()` trên Qdrant và bỏ qua việc dựng `BM25Okapi` trên RAM (vẫn giữ `BM25Okapi` fallback khi `vector_store=None`).
  - `HybridSearcher` ưu tiên gọi `query_hybrid()` (Qdrant Native `Prefetch + Fusion.RRF`) và trả về đúng Unified Data Contract.
- **`backend/src/common/container.py` & `backend/src/eval/runner_eval.py`:** Truyền `vector_store` vào `BM25Searcher` và truyền `meta_path` cho `QdrantVectorStore`.
- **`backend/scripts/migrate_chroma_to_qdrant.py`:** Thêm cờ `--url` (hỗ trợ đẩy lên Docker `http://localhost:6333`), `--recreate` (tái tạo schema Named Vectors), dùng chung `compute_article_corpus_hash` từ `sync_verifier.py` và kiểm thử cả 3 chế độ tìm kiếm.

---

## 3. Kiểm Thử & Xác Thực

1. **Docker Compose config:**
   - `docker compose config --quiet` $\rightarrow$ **PASS** (`COMPOSE_OK=True`).
2. **Nạp dữ liệu & Sanity Check (`python scripts/migrate_chroma_to_qdrant.py`):**
   - Nạp thành công **1.045/1.045** Article vectors (`dense + bm25`), `corpus_hash = f93b85ba901d3517...`.
   - Truy vấn mẫu `"quy định về mang thai hộ vì mục đích nhân đạo"` trả về đúng Điều 94, 95, 96 Luật HNGĐ ở cả `[Dense Semantic]`, `[Sparse BM25]` và `[Qdrant Native Hybrid RRF]`.
3. **Lint & CI Checks:**
   - `black --check src` & `isort --check-only src` $\rightarrow$ **PASS**.
   - `python -m pytest tests/ -v` $\rightarrow$ **23/23 tests PASSED** (gồm test mới `test_qdrant_store_sparse_bm25_and_hybrid`).
   - `python -c "import src.api.server; print('BUILD_OK')"` $\rightarrow$ **BUILD_OK**.
   - `python src/graph/sync_verifier.py` $\rightarrow$ **1.045 điều đồng bộ 100%** (`nodes.json: 1045, Qdrant: 1045, NPZ: 1045`, `Errors: []`).

---

## 4. Danh Sách Tệp Thay Đổi & Tạo Mới

| Loại    | Đường dẫn tệp                                                     | Mô tả                                                                            |
| ------- | ----------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| **Mới** | `docker-compose.yml`                                              | Khởi tạo container `qdrant` (`6333`/`6334`) và `postgres` (`5432`).              |
| **Mới** | `backend/src/vector/sparse_bm25.py`                               | Tách từ tiếng Việt, băm CRC32 và tính BM25 TF cho Qdrant.                        |
| **Mới** | `docs/plans/V10_backend_docker-compose-and-qdrant-hybrid-bm25.md` | Tài liệu đặc tả và tổng kết V10.                                                 |
| **Sửa** | `backend/src/vector/qdrant_store.py`                              | Named Vectors (`dense` + `bm25`), `query_sparse()`, `query_hybrid()`.            |
| **Sửa** | `backend/src/retrieval/hybrid.py`                                 | Đấu nối `BM25Searcher` và `HybridSearcher` chạy trên Qdrant.                     |
| **Sửa** | `backend/src/common/container.py`                                 | Inject `vector_store` vào `BM25Searcher` và `meta_path` cho `QdrantVectorStore`. |
| **Sửa** | `backend/src/eval/runner_eval.py`                                 | Hỗ trợ benchmark `QdrantBM25` + `QdrantHybrid`.                                  |
| **Sửa** | `backend/src/graph/sync_verifier.py`                              | Ghi nhận `has_sparse_bm25` và truyền `meta_path`.                                |
| **Sửa** | `backend/scripts/migrate_chroma_to_qdrant.py`                     | Thêm `--url`, `--recreate`, dùng `compute_article_corpus_hash`.                  |
| **Sửa** | `backend/tests/unit/vector/test_qdrant_store.py`                  | Thêm unit test cho Sparse BM25 & Hybrid RRF.                                     |
| **Sửa** | `backend/.env` & `backend/.env.example`                           | Cấu hình biến môi trường Qdrant Docker URL.                                      |
| **Sửa** | `docs/plans/PLAN_INDEX.md`                                        | Cập nhật mục lục V10.                                                            |

---

## 5. Hướng Dẫn Thiết Lập & Nạp Dữ Liệu Lên Docker Qdrant

1. **Bật Docker Compose (Qdrant + PostgreSQL) tại thư mục gốc:**
   ```powershell
   docker compose up -d
   ```
2. **Cấu hình `backend/.env`:**
   ```env
   VECTOR_BACKEND=qdrant
   QDRANT_COLLECTION=legal_articles
   QDRANT_URL=http://localhost:6333
   ```
3. **Nạp 1.045 điều luật (Dense + Sparse BM25) lên Docker Qdrant:**
   _(Nếu máy chưa có file cache đủ 1.045 vectors, copy file `backend/data/embeddings/article_embeddings_darklethelong_vnlegal-lal_enriched.npz` trước để không phải encode lại trên CPU)_:

   ```powershell
   cd backend
   .\.venv\Scripts\Activate.ps1
   pip install -e ".[dev]"



   python scripts/migrate_chroma_to_qdrant.py --url http://localhost:6333 --recreate
   ```

4. **Kiểm tra đồng bộ & Mở Web Dashboard:**
   ```powershell
   python src/graph/sync_verifier.py
   ```
   Mở trình duyệt vào `http://127.0.0.1:6333/dashboard/` để xem collection `legal_articles` (`1,045 points`, đủ cả vector `dense` và `bm25`).
