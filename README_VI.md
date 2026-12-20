# Legal AI — Trợ đáp pháp lý Việt Nam có kiểm chứng

<p>
  <img alt="Next.js" src="https://img.shields.io/badge/Next.js-000000?logo=nextdotjs&logoColor=white">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white">
  <img alt="Go" src="https://img.shields.io/badge/Go-00ADD8?logo=go&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white">
  <img alt="Neo4j" src="https://img.shields.io/badge/Neo4j-4581C3?logo=neo4j&logoColor=white">
  <img alt="Qdrant" src="https://img.shields.io/badge/Qdrant-DC244C?logo=qdrant&logoColor=white">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white">
  <img alt="Docker" src="https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white">
</p>

## Tên đề tài

**Ứng dụng kỹ thuật biểu diễn tri thức cấu trúc phân cấp của luật và suy luận kiểm chứng bằng phản ví dụ vào hệ thống trợ đáp pháp lý.**

Đây là đồ án nghiên cứu **biểu diễn tri thức pháp luật theo cấu trúc phân cấp** và **suy luận luật có kiểm chứng**. Hệ thống tổ chức điều luật cùng các liên kết pháp lý, truy xuất quy định liên quan, đối chiếu dữ kiện với điều kiện của rule, rồi hỗ trợ tạo câu trả lời có căn cứ và trích dẫn.

> Đây là nguyên mẫu nghiên cứu, không thay thế luật sư hoặc tư vấn pháp lý chính thức.

## Mục tiêu và phạm vi

- Biểu diễn văn bản pháp luật theo cấu trúc `Document → Part → Chapter → Section → SubSection → Article → Clause → Point`.
- Kết hợp tìm kiếm ngữ nghĩa, từ khóa và quan hệ trên đồ thị để tìm quy định liên quan.
- Mô hình hóa điều kiện pháp lý thành predicates/rules để có thể kiểm tra và truy vết kết quả.
- Hạn chế kết luận khi dữ kiện hoặc căn cứ pháp luật chưa đủ; cung cấp trích dẫn để người dùng kiểm tra lại.
- Nguồn luật và phạm vi văn bản được quản lý trong `backend/data/documents_config.json`; README không cố định số lượng văn bản.

## Luồng hệ thống

LLM hỗ trợ hiểu câu hỏi, trích xuất dữ kiện và diễn đạt câu trả lời. Việc đối chiếu điều kiện rule được thực hiện bằng logic có cấu trúc; câu trả lời cần bám theo luật và kết quả kiểm chứng thay vì để mô hình tự tạo căn cứ.

```mermaid
flowchart TD
    A[Văn bản pháp luật] --> B[Phân tích cấu trúc]
    B --> C[Đồ thị tri thức pháp luật]
    D[Câu hỏi hoặc tình huống] --> E[Truy xuất điều luật liên quan]
    C --> E
    E --> F[Trích xuất dữ kiện]
    F --> G[Đối chiếu facts với conditions và rules]
    G --> H[Kiểm chứng căn cứ và kết quả]
    H --> I[Câu trả lời có giải thích và trích dẫn]
```

## Giao diện và demo

- **Ảnh giao diện:** Chưa có ảnh chụp UI trong repository. Khi bổ sung, đặt tại `docs/assets/demo/` rồi nhúng ảnh trang hỏi đáp và phần hiển thị citations tại đây.
- **Video demo:** Chưa có video trong repository. Khi bổ sung, đặt video/GIF tại `docs/assets/demo/` hoặc thêm link tới nơi lưu trữ video tại đây.

## Công nghệ và kiến trúc

| Thành phần       | Công nghệ / vai trò                                                                                                    |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------- |
| Giao diện        | Next.js, React, TypeScript                                                                                             |
| Gateway          | Nginx định tuyến request tới giao diện, Go Services hoặc FastAPI                                                       |
| Dịch vụ ứng dụng | Go, Gin, JWT; xác thực và các API người dùng                                                                           |
| Dịch vụ AI       | Python, FastAPI; retrieval, reasoning và QA                                                                            |
| Đồ thị pháp luật | Neo4j                                                                                                                  |
| Tìm kiếm vector  | Qdrant (cấu hình mặc định); mã nguồn cũng hỗ trợ Chroma                                                                |
| Dữ liệu quan hệ  | PostgreSQL                                                                                                             |
| Embedding        | Sentence Transformers, mặc định `darklethelong/vnlegal-lal`                                                            |
| Mô hình trả lời  | Endpoint tương thích OpenAI API qua `LEGAL_BASE_URL` (model mặc định trong env mẫu: `qwen3-4b-Instruct-2507-Legal-V1`) |
| Thí nghiệm       | PyTorch, Transformers/PEFT, pandas, NumPy và Jupyter Notebook; không bắt buộc cho API runtime                          |

```mermaid
flowchart LR
    U[Người dùng] --> FE[Next.js]
    FE --> GW[Nginx Gateway]
    GW --> GO[Go / Gin<br/>Auth và user APIs]
    GW --> API[FastAPI<br/>Legal QA]
    GO --> PG[(PostgreSQL)]
    API --> PG
    API --> N[(Neo4j<br/>Knowledge Graph)]
    API --> Q[(Qdrant<br/>Vector Search)]
    API --> LLM[OpenAI-compatible LLM]
```

## Cấu trúc repository

```text
backend/             FastAPI, graph/retrieval/reasoning, dữ liệu, tests và notebooks
frontend/            Ứng dụng Next.js
services/server/     Go Services (Gin)
gateway/             Cấu hình Nginx
docs/contracts/      Contract về flow QA và API
docs/plans/          Kế hoạch và tiến độ theo phiên bản
docker-compose.yml   PostgreSQL, Qdrant và Nginx
```

## Chạy môi trường phát triển

### Yêu cầu

- Python 3.10 trở lên, Go 1.23 trở lên và Node.js.
- Docker Compose.
- Neo4j 5 đã chạy và có dữ liệu pháp luật của dự án.
- Dịch vụ LLM tương thích OpenAI API; địa chỉ được cấu hình bằng `LEGAL_BASE_URL`.
- CUDA/GPU chỉ cần cho một số thí nghiệm hoặc fine-tuning; không phải yêu cầu mặc định để chạy các service.

Docker Compose hiện chỉ khởi động PostgreSQL, Qdrant và Nginx; không khởi động Neo4j, Go, FastAPI, frontend hoặc dịch vụ LLM.

### Cấu hình

Từ thư mục gốc, sao chép các file mẫu:

```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item services\server\.env.example services\server\.env
Copy-Item frontend\.env.example frontend\.env.local
```

Điền cấu hình thật trong các file `.env`, đặc biệt là kết nối Neo4j, endpoint LLM và `JWT_SECRET`. Go và FastAPI phải dùng cùng giá trị `JWT_SECRET`. Không commit các file `.env`.

Frontend hiện cần gọi API qua Nginx tại `http://localhost/api/v1`; kiểm tra `NEXT_PUBLIC_API_BASE_URL` trong `frontend/.env.local`. File mẫu hiện để `http://localhost:8080/api/v1`, trong khi Nginx chạy ở cổng 80, nên hai cấu hình này chưa đồng nhất.

### Khởi động

1. Khởi động dịch vụ hạ tầng:
   - AI API: http://localhost:8090/api/v1/ai
   - Go API: http://localhost:8080/api/v1
   - Nginx: http://localhost/api/v1
   - Frontend call: <host_name>/api/v1

   ```bash
   docker compose -p legal-ai up -d
   ```

2. Trong terminal thứ nhất, chạy backend:

   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -e ".[dev]"
   alembic upgrade head
   uvicorn src.api.server:app --host 0.0.0.0 --port 8090 --reload
   ```

3. Trong terminal thứ hai, chạy Go Services:

   ```powershell
   cd services\server
   go run ./cmd/api
   ```

4. Trong terminal thứ ba, chạy frontend:

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

- Health check: http://localhost/api/v1/health
- FastAPI Swagger UI: http://localhost:8090/docs

## Kiểm thử

```powershell
# backend
cd backend
python -m pytest

# Go Services
cd services\server
go test ./...

# frontend
cd frontend
npm test
npm run lint
npm run type-check
```

## API documentation

- FastAPI Swagger: `http://localhost:8090/docs`
- API public qua Nginx: `http://localhost/api/v1/ai/qa/**` (FastAPI) và `http://localhost/api/v1/**` (Go Services).
- Health endpoint của Go Services: `http://localhost/api/v1/health`.
- Contract endpoint, request/response, auth và schema database: [API Contract V2](docs/contracts/API_CONTRACT_V2.md).

## Đóng góp

Đọc [quy tắc phát triển](docs/RULES.md) và kiểm tra [kế hoạch hiện tại](docs/plans/PLAN_INDEX.md) trước khi thay đổi. Không commit file `.env` hoặc thông tin xác thực.

## License

Repository hiện chưa khai báo license bằng file `LICENSE`.

## Tài liệu

- [Luồng QA hiện hành](docs/contracts/FLOW_V2.md)
- [Contract input/output pipeline](docs/contracts/CONTRACT_V2.md)
- [API và database contract](docs/contracts/API_CONTRACT_V2.md)
- [Quy tắc phát triển](docs/RULES.md)
- [Danh mục và tiến độ plans](docs/plans/PLAN_INDEX.md)

Chi tiết pipeline dữ liệu nằm trong `backend/docs/` và `backend/notebooks/`. Hãy kiểm tra hướng dẫn theo từng pipeline trước khi chạy vì chúng có thể yêu cầu dữ liệu hoặc dịch vụ ngoài.
