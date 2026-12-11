# PLAN INDEX

> File thống kê/tổng hợp plans trong `docs/plans/`. Mục đích: giúp agent biết index hiện tại và next index, tránh trùng/sai số thứ tự.

## Quy tắc đặt tên plan

Theo `AGENTS.md` (repo hiện tại):  
- Đặt tên: `V{index}_{scope}_{task_name}.md`
- `{index}`: số thứ tự liên tục (0,1,2,...)
- `{scope}`: ∈ `backend` | `frontend` | `cicd` | `ai`
- `{task_name}`: slug `kebab-case`
- Tiêu đề: `# V{index} — <mô tả>`
- Lưu tại: `docs/plans/`
- Khi tạo plan mới: đọc file này → `next_index = max(index)+1`, đặt tên `V{next_index}_{scope}_{task_name}.md`, sau đó cập nhật index này.

> Chỉ rename file sau khi có xác nhận từ người dùng.

## Danh sách plan hiện có

| Index | Scope | Task name | Tên file | Trạng thái | Mô tả ngắn | File liên quan |
|---|---|---|---|---|---|---|
| 0 | init | init-plan | [V0_init-plan.md](./V0_init-plan.md) | — (rỗng) | Khởi tạo | — |
| 1 | backend | retrieval-target-validation | [V1_retrieval_target_validation.md](./V1_retrieval_target_validation.md) | Đang triển khai | Pipeline retrieval (parse/validate/resolve) | `scripts/test_retrieval.py`, `src/graph/*` |
| 2 | backend | retrieval-api | [V2_retrieval_api.md](./V2_retrieval_api.md) | Hoàn thành | FastAPI server cho Retrieval | `src/api/*` |
| 3 | cicd | ci-cd-split-workflows | [V3_cicd_ci-cd-split-workflows.md](./V3_cicd_ci-cd-split-workflows.md) | Hoàn thành | Chia CI/CD thành 6 workflow | `.github/workflows/*` |
| 4 | services | services-frontend-integration | [V4_services_frontend_integration.md](./V4_services_frontend_integration.md) | Hoàn thành (Golang `services/` done; FE ở V5) | Tích hợp Golang Services & NextJS Frontend | `services/*`, `frontend/*` |
| 5 | frontend | legal-ai-ui | [V5_frontend_legal-ai-ui.md](./V5_frontend_legal-ai-ui.md) | Hoàn thành | Giao diện Legal AI kết nối Services (auth/chat/profile/admin) | `frontend/*` |
| 6 | backend | refactor-services-server-modular | [V6_backend_refactor-services-server-modular.md](./V6_backend_refactor-services-server-modular.md) | Hoàn thành | Refactor services/server sang cấu trúc modules/infra/shared | `services/server/*` |
| 7 | backend | fast-retrieval-graph-traverse | [V7_backend_fast-retrieval-graph-traverse.md](./V7_backend_fast-retrieval-graph-traverse.md) | Hoàn thành code (chờ smoke live Neo4j) | `retrieve_hybrid_and_graph` không LLM, tách GraphTraverse, xoá dead code, API có type | `backend/src/retrieval/*`, `backend/src/api/*`, `backend/src/common/container.py` |
| 8 | backend | rule-graph-context-export | [V8_backend_rule-graph-context-export.md](./V8_backend_rule-graph-context-export.md) | Hoàn thành; 14 node HNGĐ thiếu trong graph hiện tại | Một script: đọc toàn bộ rule hoặc một rule, map node Graph; chế độ đơn bổ sung predicates/catalogs | `backend/scripts/inspect_legal_rules.py` |
| 9 | backend | migrate-chromadb-to-qdrant | [V9_backend_migrate-chromadb-to-qdrant.md](./V9_backend_migrate-chromadb-to-qdrant.md) | Hoàn thành (100% verified) | Di chuyển vector store từ ChromaDB sang Qdrant, đồng bộ 1.045 điều luật, UUID5 deterministic mapping | `backend/src/vector/*`, `backend/src/common/*`, `backend/scripts/*`, `backend/tests/*` |
| 10 | backend | synthetic-data-generation | [V10_backend_synthetic-data-generation.md](./V10_backend_synthetic-data-generation.md) | Đang triển khai (contract v1.0; OpenAI/Gemini provider, checkpoint/resume, chờ pilot) | Sinh synthetic Legal QA từ rule-ref provisions (OpenAI/Gemini, content+scenario, citation-grounded, checkpoint) | `backend/src/generation/*`, `backend/scripts/generate_synthetic_legal_qa.py`, `backend/scripts/validate_synthetic_legal_qa.py`, `backend/src/common/setting_config.py`, `backend/pyproject.toml` |
| 10 | backend | docker-compose-and-qdrant-hybrid-bm25 | [V10_backend_docker-compose-and-qdrant-hybrid-bm25.md](./V10_backend_docker-compose-and-qdrant-hybrid-bm25.md) | Hoàn thành (23/23 tests & sync PASS) | Dựng `docker-compose.yml` (Qdrant + Postgres), đưa Sparse BM25 lên Qdrant (`Modifier.IDF`, `Fusion.RRF`) | `docker-compose.yml`, `backend/src/vector/*`, `backend/src/retrieval/hybrid.py` |
| 11 | backend | fair-reranker-benchmark | [V11_backend_fair-reranker-benchmark.md](./V11_backend_fair-reranker-benchmark.md) | Hoàn thành benchmark v3 trên GPU T4 | Khóa đầu vào/pool, kiểm tra cache và lưu kết quả v3 | `backend/src/eval/runner_eval.py`, `backend/src/retrieval/reranker.py`, `backend/experiments/EXPERIMENT_TRACKING.md` |
| 12 | backend | rag-streaming-chat | [V12_backend_rag-streaming-chat.md](./V12_backend_rag-streaming-chat.md) | Phase 1 code xong; chờ test LLM/Nginx | RAG streaming trực tiếp FastAPI -> frontend; audit sessions/runs/messages/steps | `backend/src/api/routes/qa.py`, `backend/src/rag/rag_service.py`, `frontend/src/app/(main)/qa/*`, `gateway/nginx.conf` |
| 13 | backend | stage1-weighted-rrf | [V13_backend_stage1-weighted-rrf.md](./V13_backend_stage1-weighted-rrf.md) | Hoàn thành (đã chốt số liệu & cập nhật `70/30` vào API) | Chia val/test QA, tối ưu Stage 1 (`Weighted RRF 70/30`), A/B `512` vs `2304` trên test và áp dụng `70/30` cho `HybridSearcher` | `backend/src/retrieval/hybrid.py`, `backend/src/common/setting_config.py`, `backend/src/common/container.py`, `backend/experiments/EXPERIMENT_TRACKING.md` |
| 14 | backend | fusion | [V14_backend_fusion.md](./V14_backend_fusion.md) | Hoàn thành (đã chốt số liệu Val/Test & 3 bộ LLM vào `EXPERIMENT_TRACKING.md`) | Chuẩn hóa 3 bộ câu hỏi tình huống, chọn Score Fusion & depth trên Val, chạy xác nhận trên Test + 3 bộ bổ sung | `backend/scripts/prepare_synthetic_eval_datasets.py`, `backend/src/retrieval/reranker.py`, `backend/src/eval/runner_eval.py`, `backend/experiments/EXPERIMENT_TRACKING.md` |
| 15 | backend | rule-fact-extraction-pipeline | [V15_backend_rule-fact-extraction-pipeline.md](./V15_backend_rule-fact-extraction-pipeline.md) | Đã triển khai code + test offline; chưa chạy live LLM | Rule retrieval → predicate union → fact extraction → verification → QA with verification prompt | `backend/src/reasoning/rule_service.py`, `backend/src/reasoning/fact_extractor.py`, `backend/src/rag/rag_service.py`, `backend/src/rag/task_registry.py`, `backend/src/common/container.py` |
| 16 | backend | post-flat-rerank-dynamic-config | [V16_backend_post-flat-rerank-dynamic-config.md](./V16_backend_post-flat-rerank-dynamic-config.md) | Hoàn thành tầng Retrieval + A/B test; chờ nối `RAGUtil` | Gom ứng viên sạch từ `descendants`, rerank sau flat bằng `BAAI/bge-reranker-v2-m3` và nối `ConfigData` động | `backend/src/retrieval/*`, `backend/src/api/*`, `backend/src/common/container.py`, `backend/scripts/test_post_flat_rerank.py` |

> **Ghi chú naming cần xác nhận:** `V4_services_frontend_integration.md` dùng `scope = services` (ngoài tập `backend|frontend|cicd|ai` trong AGENTS.md) và `task_name` có dấu `_` thay vì kebab-case. Đề xuất đổi thành `V4_frontend_services-integration.md` hoặc tách scope rõ ràng — **chỉ rename sau khi user xác nhận**, sau đó cập nhật lại dòng này.

## Next index

- **Max index:** 16
- **next_index:** 17

## Cách dùng bởi agent

1. Đọc `docs/plans/PLAN_INDEX.md` trước khi tạo plan mới.  
2. Tính `next_index = max(index)+1`, chọn `scope` hợp lý (`backend/frontend/cicd/ai`), đặt `task_name` kebab-case.  
3. Tạo `V{next_index}_{scope}_{task_name}.md`, tuân thủ cấu trúc AGENTS.md.  
4. Cập nhật bảng này.  
5. **Chỉ commit khi được yêu cầu**.  
6. Nếu phát hiện sai số thứ tự/trùng → đề xuất sắp xếp lại, **chỉ rename sau xác nhận user**.
