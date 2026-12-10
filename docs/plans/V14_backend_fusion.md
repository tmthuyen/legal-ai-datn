# V14 — Chuẩn hóa 3 bộ Scenario LLM, tối ưu Score Fusion & Depth trên Val và đánh giá xác nhận

> **Trạng thái:** Hoàn thành (đã chạy trên GPU T4 và cập nhật toàn bộ số liệu vào `EXPERIMENT_TRACKING.md`)  
> **Người thực hiện:** Nhóm ĐATN  
> **Thời gian:** 2026-12-10  
> **Phạm vi (Scope):** `backend/scripts/prepare_synthetic_eval_datasets.py`, `backend/data/eval/scenario_*_scope.json`, `backend/src/retrieval/reranker.py`, `backend/src/eval/runner_eval.py`, `backend/notebooks/09_benchmark_reranker_colab.ipynb`, `backend/tests/unit/retrieval/test_reranker.py`, `backend/tests/unit/test_eval_candidate_pool.py`  
> **Next index theo `PLAN_INDEX.md`:** `14`

## Mục tiêu

1. **Chuẩn hóa 3 bộ câu hỏi tình huống sinh bởi LLM (`583` câu):** Ánh xạ toàn bộ `relevant_laws[].node_id` (đang ở cấp Khoản/Điểm) qua chuỗi `parent_id` trong `nodes.json` về cấp `Article`, khử trùng lặp trong từng query, gắn tiền tố nguồn vào `query_id`, kiểm tra trùng lặp câu hỏi nội bộ và liên bộ, rồi xuất 3 file JSON tách biệt theo nguồn trong `backend/data/eval/` (`gptluna_v2` `248`, `gptluna_v3` `196`, `geminiflashlite_v3` `139`), giữ nguyên cảnh báo `review_status = auto_validated_needs_human_review`.
2. **Triển khai Score Fusion có chuẩn hóa theo query và duyệt lưới `(depth, mode, alpha)` không rò rỉ Test:**
   - Không cộng trực tiếp điểm RRF Stage 1 với logit/sigmoid thô của Cross-Encoder; chuẩn hóa Min-Max theo từng truy vấn (`minmax`) và hỗ trợ phương án đối chứng dựa trên thứ hạng (`rank_fusion`).
   - Chấm Cross-Encoder (`BAAI/bge-reranker-v2-m3`, `max_length = 2304`, không cắt ký tự) **đúng 1 lần** trên tập `Val = 104` với pool `Weighted RRF 70/30` sâu `30`, lưu cache logits để đánh giá nhanh toàn bộ lưới `depth in {15, 20, 30}` x `alpha in {0.0, 0.2, 0.3, 0.4, 0.5}` trên `Val`.
3. **Đóng băng cấu hình duy nhất từ `Val` và xác nhận 1 lần trên `Test = 244` + 3 bộ LLM:**
   - Quy tắc chọn định trước trên `Val`: tối đa hóa `MRR@10` (ưu tiên phụ theo thứ tự `Hit@5`, `Hit@1`, `depth` nhỏ hơn, `alpha` nhỏ hơn).
   - Chạy cấu hình đóng băng `(depth*, fusion_mode*, alpha*)` **1 lần** trên `Test = 244` (đo latency thực tế + Paired Bootstrap 95% CI so với Stage-1 `hybrid_pool`, `semantic` và V12 `bge-2304` `alpha=0.0, depth=30`), sau đó chạy cùng cấu hình độc lập trên từng nguồn LLM (không dùng kết quả LLM để tinh chỉnh ngược tham số).

## Các bước

- [x] Chuẩn hóa và kiểm chứng `3` bộ `scenario_qa.jsonl` thành `scenario_gptluna_v2_scope.json` (`248`), `scenario_gptluna_v3_scope.json` (`196`), `scenario_geminiflashlite_v3_scope.json` (`139`) qua `EvaluationDatasetLoader`.
- [x] Bổ sung `fuse_stage1_and_rerank_scores` (`none` | `minmax` | `rank_fusion`) vào `backend/src/retrieval/reranker.py`, giữ nguyên mặc định `none` để tương thích ngược.
- [x] Bổ sung `--rerank_fusion_mode`, `--rerank_fusion_alpha`, `--save_pool_logits`, `--eval_fusion_grid_logits` (`evaluate_fusion_grid_from_logits`, `select_best_fusion_config`) vào `backend/src/eval/runner_eval.py`.
- [x] Cập nhật notebook benchmark theo quy trình 3 pha (chọn tham số trên Val -> chạy Test 1 lần -> chạy bổ sung 3 bộ tình huống tách nguồn).
- [x] Viết unit test cho score fusion, đánh giá lưới từ logits đã lưu và script chuẩn hóa 3 bộ câu hỏi.
- [x] Chạy xác nhận trên GPU Tesla T4 và tổng hợp kết quả thực nghiệm V13 vào `backend/experiments/EXPERIMENT_TRACKING.md`.

## Phạm vi không bao gồm

- Không trộn 3 bộ câu hỏi LLM sinh vào tập `Test = 244` câu thật khi báo cáo chuẩn, và không dùng kết quả LLM để chọn lại `alpha` hay `depth`.
- Không thay đổi logic Graph Traversal (`graph_traverse.py`) hoặc cấu hình API trước khi có kết quả xác nhận trên `Test`.
