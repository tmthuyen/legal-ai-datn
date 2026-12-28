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

Đây là đồ án nghiên cứu và xây dựng nguyên mẫu hệ thống trợ đáp pháp lý tiếng Việt, kết hợp biểu diễn tri thức pháp luật theo cấu trúc phân cấp, truy xuất lai trên đồ thị và tìm kiếm vector, kiểm chứng điều kiện pháp lý bằng rule có cấu trúc và sinh câu trả lời có trích dẫn. Hệ thống hướng tới việc giảm ảo giác trích dẫn và hạn chế kết luận khi thiếu căn cứ.

> Đây là nguyên mẫu nghiên cứu, không thay thế luật sư hoặc tư vấn pháp lý chính thức.

## Giới thiệu

Hệ thống sử dụng bộ văn bản pháp luật Việt Nam được quản lý trong `backend/data/documents_config.json`, gồm 6 văn bản: Hiến pháp 2013, Bộ luật Dân sự 2015, Nghị định 21/2021, Nghị định 19/2019, Nghị quyết 02/2022 và Luật Hôn nhân và Gia đình 2014.

Tri thức pháp luật hiện được biểu diễn thành **3.996 node** và **1.045 Article**, tổ chức theo cấu trúc phân cấp từ văn bản đến điểm và lưu trong Neo4j. Các Article được sinh embedding theo ngữ cảnh và lưu trong Qdrant để phục vụ tìm kiếm ngữ nghĩa.

Hệ thống hỏi đáp có hai chế độ:

- `content`: truy xuất điều luật liên quan và trả lời câu hỏi pháp lý thông thường.
- `scenario`: truy xuất điều luật, lấy rule liên quan, trích xuất dữ kiện từ tình huống, kiểm chứng điều kiện rule rồi mới sinh câu trả lời có giải thích và trích dẫn.

## Mục tiêu và phạm vi

- Biểu diễn văn bản pháp luật theo cấu trúc `Document → Part → Chapter → Section → SubSection → Article → Clause → Point` thay cho cắt đoạn phẳng.
- Kết hợp tìm kiếm ngữ nghĩa, tìm kiếm từ khóa BM25 và quan hệ trên đồ thị tri thức để tìm quy định liên quan.
- Mô hình hóa điều kiện pháp lý thành rule/predicate để có thể kiểm tra, truy vết và giải thích kết quả.
- Hạn chế kết luận khi dữ kiện hoặc căn cứ pháp luật chưa đủ; cung cấp trích dẫn để người dùng kiểm tra lại.
- Sử dụng các tình huống ngoại lệ, thiếu dữ kiện và thiếu căn cứ trong bộ dữ liệu đánh giá/huấn luyện nhằm kiểm tra độ ổn định của suy luận.
- Phạm vi hiện tại chưa bao gồm kiểm tra tự động thời gian hiệu lực của văn bản khi runtime; hệ thống mới lưu và trả về metadata hiệu lực.

## Kiến trúc hệ thống

![Kiến trúc hệ thống Legal AI](assets/legal-architecture.drawio.png)

*Hình 1: Kiến trúc tổng thể của hệ thống Legal AI.*

Hệ thống được tổ chức thành các lớp: người dùng truy cập qua giao diện Next.js hoặc API; Nginx đóng vai trò gateway định tuyến request tới Go Services và Python FastAPI. Go Services phụ trách xác thực, người dùng và các API nghiệp vụ; FastAPI phụ trách retrieval, rule verification và hỏi đáp pháp lý. Dữ liệu được lưu trong PostgreSQL, Qdrant và Neo4j; mô hình ngôn ngữ được gọi qua endpoint tương thích OpenAI API như `llama-server` hoặc dịch vụ bên ngoài. Toàn bộ hệ thống có thể chạy bằng Docker Compose với 7 service: Neo4j, Qdrant, PostgreSQL, backend, Go Services, frontend và Nginx.

## Phương pháp và luồng xử lý

### Biểu diễn tri thức pháp luật

Văn bản pháp luật sau khi phân tích cấu trúc được chuyển thành các node phân cấp trong đồ thị Neo4j. Các quan hệ chính gồm quan hệ cấu trúc `CONTAINS` (node cha chứa node con) và các quan hệ tham chiếu như `REFERENCES`, `IMPLEMENTS`, `INTERPRETED_BY`, `AMENDS`, `REPEALS`, `REPLACED_BY`, `RELATED_TO`.

Nội dung đầy đủ của Article được lưu ở trường `full_text`; embedding được sinh bằng mô hình `darklethelong/vnlegal-lal` theo phương pháp context-enriched và lưu vào Qdrant. Cách tổ chức này giúp hệ thống vừa truy xuất theo cấu trúc pháp lý, vừa tìm kiếm theo ngữ nghĩa và giữ được ngữ cảnh của điều luật.

### Truy xuất và xếp hạng

Luồng truy xuất của hệ thống kết hợp:

- Trích xuất thông tin truy vấn pháp lý từ câu hỏi người dùng.
- Tìm kiếm lai giữa dense retrieval trên Qdrant (embedding `darklethelong/vnlegal-lal`) và sparse retrieval BM25, kết hợp bằng weighted RRF với trọng số mặc định 0,7 cho semantic và 0,3 cho BM25.
- Mở rộng ngữ cảnh theo cấu trúc phân cấp và quan hệ pháp lý trên đồ thị Neo4j.
- Xếp hạng lại ứng viên bằng cross-encoder `BAAI/bge-reranker-v2-m3`.
- Tinh gọn ngữ cảnh theo chiến lược `post_flat` với ngân sách ký tự và giới hạn số mục trên mỗi Article.

### Luồng stage 1 và post_flat

Trong các thí nghiệm end-to-end, hệ thống so sánh 3 luồng:

| Luồng | Cách xử lý |
| --- | --- |
| `no_retrieval` | Gọi trực tiếp LLM, không truy xuất văn bản pháp luật. |
| `stage1_old` | Luồng truy xuất cũ: tạo candidate pool bằng hybrid RRF, duyệt đồ thị rồi bung toàn bộ nội dung Điều cha, hậu duệ và node quan hệ liên quan; không nén ngữ cảnh. |
| `post_flat_v2` | Luồng hiện hành: hybrid RRF (0,7 semantic / 0,3 BM25) → `GraphTraverse` mở rộng cấu trúc phân cấp và quan hệ pháp lý → gom Khoản/Điểm theo ngân sách 4.500 ký tự, `post_flat_top_k = 6`, `per_article_cap = 2` → rerank bằng cross-encoder. |

Trong giai đoạn rerank, hệ thống dùng `BAAI/bge-reranker-v2-m3` với `rerank_stage = post_flat`, độ sâu ứng viên 30, `max_length = 2304` và trộn điểm theo `minmax` với `alpha = 0,4` (kết hợp điểm stage 1 và điểm reranker). Ngân sách `post_flat` được cấp theo hai tầng: giữ các mảnh trúng trực tiếp trong Top-K trước, sau đó mới đính kèm node quan hệ bằng phần ký tự còn dư.

Ở tầng retrieval, benchmark còn dùng hai mốc `stage1_hybrid_pool` (candidate pool trước rerank) và `stage1_hybrid_rerank` (sau rerank). Đây là các mốc đánh giá của tầng truy xuất, không đồng nhất với luồng end-to-end `stage1_old`.

![Pipeline tổng quát](assets/allpipeline.png)

*Hình 2: Pipeline từ văn bản pháp luật đến truy xuất và sinh câu trả lời.*

Sơ đồ mô tả luồng tổng quát từ thu thập và phân tích văn bản pháp luật, xây dựng đồ thị tri thức và vector store, đến truy xuất lai, xếp hạng lại và sinh câu trả lời. Trong triển khai hiện tại, thành phần vector store là Qdrant và thành phần sinh câu trả lời là LLM được gọi qua endpoint tương thích OpenAI API.

### Hai chế độ hỏi đáp

![Luồng hỏi đáp content và scenario](assets/reasoning-qa.png)

*Hình 3: Luồng hỏi đáp thường và hỏi đáp có kiểm chứng.*

Với chế độ `content`, hệ thống chỉ thực hiện truy xuất điều luật liên quan rồi gọi LLM để trả lời theo ngữ cảnh pháp lý đã truy xuất. Với chế độ `scenario`, sau bước truy xuất hệ thống tiếp tục lấy rule liên quan, gom tập predicate cần kiểm tra, trích xuất dữ kiện từ tình huống, kiểm chứng rule theo nhiều bước và chỉ sinh câu trả lời có giải thích kèm kết quả kiểm chứng. Trường hợp không lấy được rule hoặc không có kết quả kiểm chứng phù hợp, hệ thống quay về luồng hỏi đáp thường thay vì tự tạo kết quả kiểm chứng giả.

### Kiểm chứng bằng rule

![Pipeline rule verification](assets/rule-pipeline.png)

*Hình 4: Luồng trích xuất dữ kiện và kiểm chứng rule pháp lý.*

Rule pháp lý được mô hình hóa với các thành phần điều kiện `when`, ngoại lệ `unless` và kết luận `then`. Fact Extractor dùng LLM để chuyển tình huống đầu vào thành tập dữ kiện có evidence; Rule Evaluator đối chiếu dữ kiện với predicate và trả về các trạng thái như `NOT_APPLICABLE`, `EXCEPTED`, `COMPLIANT`, `VIOLATED`, `DERIVED` hoặc `INDETERMINATE`.

Khi dữ kiện đầu vào thiếu hoặc không đủ căn cứ, Rule Evaluator trả về trạng thái `INDETERMINATE`, ghi nhận `missing_facts` và không kết luận vượt quá dữ kiện hiện có. Bộ dữ liệu đánh giá/huấn luyện cũng bao gồm các tình huống ngoại lệ, thiếu dữ kiện và thiếu căn cứ để kiểm tra hành vi này.

### Sinh câu trả lời và trích dẫn

LLM nhận câu hỏi, ngữ cảnh pháp lý đã truy xuất và (nếu có) kết quả kiểm chứng để sinh câu trả lời. Prompt quy định cách đánh số nguồn và yêu cầu trích dẫn bằng marker `[n]`; sau khi sinh, hệ thống trích xuất citation từ câu trả lời và lưu run record để phục vụ kiểm tra. Khi không đủ căn cứ, prompt hướng dẫn mô hình từ chối kết luận hoặc nêu rõ thông tin còn thiếu.

## Công nghệ sử dụng

| Thành phần | Công nghệ / vai trò |
| --- | --- |
| Giao diện | Next.js, React, TypeScript |
| Gateway | Nginx định tuyến request tới giao diện, Go Services hoặc FastAPI |
| Dịch vụ ứng dụng | Go, Gin, GORM, JWT; xác thực, người dùng và API nghiệp vụ |
| Dịch vụ AI | Python, FastAPI; truy xuất, suy luận, kiểm chứng và hỏi đáp |
| Đồ thị pháp luật | Neo4j 5 |
| Tìm kiếm vector | Qdrant (mặc định); mã nguồn vẫn hỗ trợ cấu hình Chroma |
| Dữ liệu quan hệ | PostgreSQL |
| Embedding | Sentence Transformers; mặc định `darklethelong/vnlegal-lal` |
| Reranker | Cross-encoder `BAAI/bge-reranker-v2-m3` |
| Mô hình trả lời | Endpoint tương thích OpenAI API qua `LEGAL_BASE_URL`; mặc định dùng `Qwen3-4B-Instruct-2507` bản GGUF qua `llama-server` |
| Thí nghiệm | PyTorch, Transformers/PEFT, pandas, NumPy và Jupyter Notebook; không bắt buộc cho API runtime |

## Giao diện và demo

![Giao diện hỏi đáp Legal AI](assets/ui-qa.png)

*Hình 5: Giao diện hỏi đáp pháp lý và phần hiển thị trích dẫn.*

Giao diện Next.js cung cấp các chức năng hỏi đáp pháp lý, hỏi đáp dạng stream, xem lịch sử hội thoại và quản lý tài khoản. Khi người dùng gửi tình huống pháp lý, giao diện hiển thị câu trả lời kèm danh sách điều luật, nguồn trích dẫn và thời gian xử lý để người dùng đối chiếu.

## Cấu trúc repository

```text
.
├── assets/                     Sơ đồ kiến trúc, pipeline, hình ảnh giao diện
├── backend/                    FastAPI, đồ thị, truy xuất, suy luận, dữ liệu, scripts, experiments
├── frontend/                   Ứng dụng Next.js
├── services/server/            Go Services (Gin, GORM)
├── gateway/                    Cấu hình Nginx cho môi trường host và Docker
├── docs/                       Contracts, plans, reports, quy tắc phát triển
├── docker-compose.yml          Neo4j, Qdrant, PostgreSQL, backend, Go Services, frontend, Nginx
├── .env.example                Mẫu biến môi trường cho Docker Compose
├── backend/.env.example        Mẫu biến môi trường cho FastAPI
├── services/server/.env.example Mẫu biến môi trường cho Go Services
├── frontend/.env.example       Mẫu biến môi trường cho Next.js
├── setup.md                    Hướng dẫn cài đặt chi tiết
└── huong_dan_chay_source.txt   Hướng dẫn chạy nhanh từ source
```

## Cài đặt và chạy

Hướng dẫn chi tiết nằm trong `setup.md`. Có hai cách chạy chính.

### Chạy toàn bộ bằng Docker

```powershell
Copy-Item .env.example .env
docker compose -p legal-ai up -d --build
```

Sau khi backend khởi động, import dữ liệu lần đầu nếu Neo4j/Qdrant còn trống:

```powershell
docker compose -p legal-ai exec backend python experiments/embedding/graph/import_neo4j.py --dry-run
docker compose -p legal-ai exec backend python experiments/embedding/graph/import_neo4j.py
docker compose -p legal-ai exec backend python scripts/migrate_chroma_to_qdrant.py --url http://qdrant:6333 --recreate
```

Nếu dùng LLM local trên máy host, chạy `llama-server` tại cổng `8085`; backend trong Docker gọi qua `http://host.docker.internal:8085/v1`. Có thể thay bằng API tương thích OpenAI bên ngoài bằng cách chỉnh `LEGAL_LLM_TYPE`, `LEGAL_BASE_URL` và `LEGAL_API_KEY` trong `.env` ở root.

### Chạy hạ tầng Docker và ứng dụng trên host

```powershell
docker compose -p legal-ai up -d neo4j qdrant postgres nginx
```

Sau đó chạy lần lượt backend FastAPI, Go Services và frontend theo hướng dẫn trong `setup.md`. Các file `.env` được tạo từ các file `.env.example` tương ứng; không commit file `.env` hoặc thông tin xác thực thật.

Các địa chỉ kiểm tra:

- Frontend qua Nginx: `http://localhost`
- Frontend trực tiếp: `http://localhost:3003`
- FastAPI: `http://localhost:8090`
- FastAPI Swagger UI: `http://localhost:8090/docs`
- FastAPI health check: `http://localhost:8090/health`
- Go Services health check: `http://localhost/api/v1/health`

## Kết quả thực nghiệm

Phần dưới đây tổng hợp các kết quả chính từ các thí nghiệm nội bộ của dự án.

### Retrieval và Embedding

Kết quả đánh giá embedding `darklethelong/vnlegal-lal` bản context-enriched trên 1.045 Article:

| Tập đánh giá | Hit@1 | Hit@30 | MRR@10 |
| --- | ---: | ---: | ---: |
| `zalo_blds_scope` | 67.69% | 95.38% | 0.7797 |
| `qa_civil_family_test` | 51.23% | 93.44% | 0.6313 |

So sánh các cấu hình truy xuất trên cùng benchmark kiểm soát `v3`:

| Tập đánh giá | Cấu hình | Hit@1 | Hit@5 | MRR@10 | Tổng thời gian trung vị |
| --- | --- | ---: | ---: | ---: | ---: |
| `qa_civil_family_test` | BM25 | 34.77% | 59.77% | 0.4539 | 137,3 ms |
| `qa_civil_family_test` | Hybrid (Dense + BM25 RRF) | 42.82% | 72.41% | 0.5616 | 262,9 ms |
| `qa_civil_family_test` | Hybrid + `BAAI/bge-reranker-v2-m3` | 48.28% | 72.13% | 0.5822 | 608,1 ms |
| `zalo_blds_scope` | BM25 | 63.08% | 81.54% | 0.7073 | 128,0 ms |
| `zalo_blds_scope` | Hybrid (Dense + BM25 RRF) | 70.77% | 89.23% | 0.7860 | 244,9 ms |
| `zalo_blds_scope` | Hybrid + `BAAI/bge-reranker-v2-m3` | 69.23% | 84.62% | 0.7707 | 554,2 ms |

Trên `qa_civil_family_test`, rerank tăng Hit@1 từ 42,82% lên 48,28% và MRR@10 từ 0.5616 lên 0.5822, đổi lại thời gian trung vị tăng từ 262,9 ms lên 608,1 ms. Trên `zalo_blds_scope`, rerank không cải thiện so với hybrid thuần (Hit@1 giảm từ 70,77% xuống 69,23%) và tốn thêm thời gian, nên hybrid thuần vẫn là lựa chọn hợp lý khi ưu tiên tốc độ trên tập này.

`GraphTraverse` không được tách thành ablation riêng trong bảng trên mà nằm trong luồng `post_flat_v2`. Trên Neo4j thật với 65 câu `zalo_blds_scope`, bước Graph + Flat tốn trung vị 140,79 ms; tỉ lệ giữ node quan hệ ở `retrieval_top_k = 5` đạt 84,91% trên `zalo_blds_scope` và 84,44% trên `qa_civil_family_test`.

### RAG End-to-End và tối ưu ngữ cảnh

Kết quả so sánh 3 luồng end-to-end trên hai tập đánh giá:

| Tập đánh giá | Luồng | Thành công | Nêu đúng Điều luật (toàn bộ mẫu) | Prompt token TB | LLM trung vị | E2E trung vị | Lỗi tràn context |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 testcase | `no_retrieval` | 100/100 | 8.00% | 83,7 | 2,36 s | — | 0% |
| 100 testcase | `stage1_old` | 82/100 | 63.00% (76.83% trên 82 câu sống) | 6.755 | 10,89 s | 11,88 s | 18% |
| 100 testcase | `post_flat_v2` | 100/100 | 77.00% | 2.401 | 7,78 s | 8,14 s | 0% |
| 278 câu hỏi thực tế | `no_retrieval` | 278/278 | 16.19% | 272,3 | 3,50 s | — | 0% |
| 278 câu hỏi thực tế | `stage1_old` | 221/278 | 52.16% (65.61% trên 221 câu sống) | 6.043,5 | 12,20 s | 13,65 s | 20,5% |
| 278 câu hỏi thực tế | `post_flat_v2` | 278/278 | 63.31% | 2.609,1 | 8,85 s | 9,49 s | 0% |

So với `stage1_old`, `post_flat_v2` giảm prompt token trung bình 64,45% trên 100 testcase và 56,83% trên 278 câu hỏi thực tế; tăng tốc E2E trung vị lần lượt 1,46× và 1,44×; đồng thời đưa tỉ lệ lỗi tràn context từ 18%/20,5% về 0%. Trên tập giao không lỗi (82 câu và 221 câu), tỉ lệ nêu đúng Điều luật của `stage1_old` → `post_flat_v2` lần lượt là 76,83% → 78,05% và 65,61% → 62,90%.

### Trích xuất dữ kiện pháp lý

Kết quả đánh giá trên 350 dòng dữ liệu với 1.160 gold facts:

| Chỉ số | Giá trị |
| --- | ---: |
| Precision | 0.8966 |
| Recall | 0.9638 |
| F1 | 0.9290 |
| Exact match | 0.6686 |
| Value accuracy | 0.9929 |

### Suy luận và kiểm chứng

So sánh kết quả hỏi đáp khi không bật và có bật kiểm chứng:

| Nhóm chỉ số | Chỉ số | Không kiểm chứng | Có kiểm chứng |
| --- | --- | ---: | ---: |
| Chất lượng & độ tin cậy | Faithfulness | 91.03% | 86.30% |
| Chất lượng & độ tin cậy | Citation Recall | 91.82% | 88.69% |
| Năng lực suy luận tình huống | Multi-hop Reasoning | 35.71% | 50.00% |
| Năng lực suy luận tình huống | Exception Reasoning | 50.00% | 83.33% |

Các chỉ số Multi-hop và Exception được đánh giá trên tập con nhỏ nên cần diễn giải thận trọng; kết quả chủ yếu phản ánh xu hướng cải thiện của luồng kiểm chứng trên các tình huống suy luận nhiều bước và xử lý ngoại lệ.

## Kiểm thử

```powershell
# Backend
cd backend
python -m pytest

# Go Services
cd services\server
go test ./...

# Frontend
cd frontend
npm test
npm run lint
npm run type-check
```

## API documentation

- FastAPI Swagger UI: `http://localhost:8090/docs`
- API public qua Nginx: `http://localhost/api/v1/ai/qa/**` (FastAPI) và `http://localhost/api/v1/**` (Go Services).
- Health endpoint của Go Services: `http://localhost/api/v1/health`.
- Health endpoint của FastAPI: `http://localhost:8090/health`.
- Contract endpoint, request/response, xác thực và schema database: [API Contract V2](docs/contracts/API_CONTRACT_V2.md).

## Đóng góp

- Thuyendev
- other

Đọc [quy tắc phát triển](docs/RULES.md) và kiểm tra [kế hoạch hiện tại](docs/plans/PLAN_INDEX.md) trước khi thay đổi. Không commit file `.env` hoặc thông tin xác thực.

## License

Repository hiện chưa khai báo license bằng file `LICENSE`.

## Tài liệu

- [Hướng dẫn setup](setup.md)
- [Hướng dẫn chạy source](huong_dan_chay_source.txt)
- [Luồng QA hiện hành](docs/contracts/FLOW_V2.md)
- [Contract input/output pipeline](docs/contracts/CONTRACT_V2.md)
- [API và database contract](docs/contracts/API_CONTRACT_V2.md)
- [Quy tắc phát triển](docs/RULES.md)
- [Danh mục và tiến độ plans](docs/plans/PLAN_INDEX.md)
