# V13 — Tối ưu Stage 1 trên Validation và kiểm chứng A/B ngữ cảnh dài cho Reranker

> **Trạng thái:** Hoàn thành (đã chạy trên GPU T4, lưu kết quả vào `EXPERIMENT_TRACKING.md` và áp dụng `70/30` vào API)  
> **Người thực hiện:** Nhóm ĐATN  
> **Thời gian:** 2026-12-09 – 2026-12-10  
> **Phạm vi (Scope):** `backend/src/retrieval/hybrid.py`, `backend/src/eval/runner_eval.py`, `backend/src/common/setting_config.py`, `backend/src/common/container.py`, `backend/.env.example`, `backend/notebooks/09_benchmark_reranker_colab.ipynb`, `backend/tests/unit/test_eval_candidate_pool.py`, `backend/experiments/EXPERIMENT_TRACKING.md`  
> **Next index theo `PLAN_INDEX.md`:** `13`

## Mục tiêu

1. **Tối ưu Stage 1 không rò rỉ tập test:** Chia cố định `qa_civil_family_scope.json` (`348` câu) thành `val` (`30%`) và `test` (`70%`) phân tầng theo `hop_type` (`seed = 42`). Khắc phục việc `HybridSearcher` bỏ qua `weight_semantic / weight_bm25` khi dùng Qdrant, và chọn nguồn `candidate_pool` Stage 1 (`hybrid` vs `semantic` vs `weighted_rrf`) hoàn toàn trên `val`.
2. **Kiểm chứng A/B ngữ cảnh dài công bằng trên cùng `pool_hash`:** Trên tập `test` đã khóa `candidate_pool`, chạy đối chứng cùng `pool_hash` giữa cấu hình cắt ngắn chung (`max_length = 512`, `passage_char_limit = 1024`, cho cả 4 model) và cấu hình ngữ cảnh đầy đủ (`max_length = 2304`, không cắt ký tự đối với corpus hiện tại, `truncated_pairs = 0`, chỉ so trong nhóm 3 model hỗ trợ ngữ cảnh dài).

## Các bước

- [x] Khắc phục `HybridSearcher.search` để áp dụng đúng `weight_semantic != weight_bm25` qua Weighted RRF trên kết quả Qdrant Dense + Sparse BM25 (giữ nguyên Qdrant native `Fusion.RRF` khi trọng số bằng nhau).
- [x] Bổ sung chia tập phân tầng `stratified_split_queries` (`--split all|val|test`, `--val_ratio`, `--split_seed`) vào `runner_eval.py`.
- [x] Bổ sung `--pool_source` (`hybrid` | `semantic` | `weighted_rrf`), `--weight_semantic`, `--weight_bm25` và tham số override giới hạn độ dài Reranker (`--reranker_max_length`, `--reranker_query_char_limit`, `--reranker_passage_char_limit`) vào `runner_eval.py`, kèm kiểm tra khớp `pool_source` trong file pool đã lưu.
- [x] Cập nhật notebook đánh giá thành quy trình 2 pha: Pha A chọn Stage 1 trên `val`; Pha B1 (512 token, 4 model) & Pha B2 (A/B 2304 token, 3 model ngữ cảnh dài, cùng `pool_hash`) chạy xác nhận 1 lần trên `test`, kèm Paired Bootstrap 95% CI.
- [x] Viết unit test kiểm chứng chia tập `val/test`, Weighted RRF khi có Qdrant store và khóa `pool_source`.
- [x] Chạy hoàn tất thực nghiệm V12 trên GPU Tesla T4 (`Val 104` câu chọn `weighted_rrf_70_30` với trần `88.46%`; `Test 244` câu cùng `pool_hash = d4d200e82e9605c6` đạt trần `94.67%`, `bge-reranker-v2-m3 (2304)` đạt `Hit@5 = 79.51%`, vượt bản cắt `512` `+5.74%` và vượt 2 model Việt ngữ cảnh dài).
- [x] Cập nhật bảng số liệu V12 vào `backend/experiments/EXPERIMENT_TRACKING.md` và áp dụng mặc định `hybrid_weight_semantic = 0.7`, `hybrid_weight_bm25 = 0.3` cho API `/retrieval/hybrid-graph`.

## Phạm vi không bao gồm

- Không tune tham số hay chọn nguồn Stage 1 dựa trên tập `test`.
- Không đưa model giới hạn `512` token (`vietnamese-legal-reranker-bge-base`) vào bảng A/B `2304` token để luôn bảo toàn điều kiện `truncated_pairs = 0`.
