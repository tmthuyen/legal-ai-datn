# V11 — Benchmark reranker có kiểm soát và tái lập

> **Trạng thái:** Đã hoàn thành benchmark kiểm soát; chuẩn bị chuyển sang pha tối ưu Stage 1
> **Thời gian:** 2026-12-09  
> **Phạm vi (Scope):** `backend/notebooks/09_benchmark_reranker_colab.ipynb`, `backend/src/eval/runner_eval.py`, `backend/src/retrieval/reranker.py`, `backend/src/common/setting_config.py`, `backend/tests/`, `backend/experiments/EXPERIMENT_TRACKING.md`  
> **Next index theo `PLAN_INDEX.md`:** `11`

## Mục tiêu

Chuẩn bị benchmark reranker có thể so sánh chất lượng xếp hạng trên cùng candidate pool và cùng nội dung đầu vào, phát hiện cache/pool không khớp, đồng thời giữ ZIP Colab đồng bộ với mã nguồn.

## Các bước

- [x] Viết kiểm thử hồi quy cho việc xác thực candidate pool và giới hạn đầu vào dùng chung.
- [x] Thêm xử lý để các model nhận cùng văn bản query/passage trước tokenize; thất bại rõ ràng nếu đầu vào vẫn bị tokenizer cắt.
- [x] Xác thực candidate pool theo dataset/query, bắt buộc hash nhất quán khi tổng hợp; tránh dùng cache kết quả cũ.
- [x] Cập nhật notebook để tạo run riêng và ghi nhận phiên bản môi trường/model, chỉ tổng hợp các kết quả tương thích.
- [x] Đồng bộ các tệp backend cần thiết vào `legal_ai_colab.zip`.
- [x] Chạy kiểm thử mục tiêu/toàn suite, kiểm tra notebook và xác minh nội dung ZIP.
- [x] Chạy hoàn tất benchmark kiểm soát `v3` trên Google Colab Tesla T4 (`run_id = 20261209_034251`) cho cả QA (`348` câu, `pool_hash = 83015543d39fa7bf`) và Zalo (`65` câu, `pool_hash = 69b91837bf34a063`), lưu kết quả và Paired Bootstrap 95% CI vào `backend/experiments/EXPERIMENT_TRACKING.md`.

## Kết quả chính của lượt `v3` (`512` token, `1024` ký tự, `Tesla T4 float16`, `batch_size = 16`)

- **QA (`348` câu, trần `Hit@30 = 91.09%`):** `BAAI/bge-reranker-v2-m3` đạt `Hit@1 = 48.28%`, `Hit@5 = 72.13%`, `MRR@10 = 0.5822` (`Rerank Med = 333.81 ms`), cải thiện có ý nghĩa thống kê `Hit@1` so với `hybrid_pool` (`42.82%`, $\Delta = +5.46$ điểm %, 95% CI `[+0.57, +10.34]`), và vượt có ý nghĩa thống kê `ViRanker` (`MRR = 0.5459`) lẫn `vietnamese-legal-reranker-bge-base` (`MRR = 0.5158`); tương đương thống kê với `Vietnamese_Reranker` (`MRR = 0.5740`, 95% CI `[-0.0251, +0.0410]`).
- **Zalo (`65` câu, trần `Hit@30 = 95.38%`):** `hybrid` / `hybrid_pool` đạt `Hit@1 = 70.77%`, `MRR@10 = 0.7860`; `BAAI/bge-reranker-v2-m3` đứng đầu nhóm Reranker (`Hit@1 = 69.23%`, `MRR@10 = 0.7707`, `Rerank Med = 295.66 ms`).
- **Hạn chế ghi nhận:** So với lượt trước (`max_length = 2304`, không cắt `1024` ký tự), việc ép `passage_char_limit = 1024` làm giảm `Hit@5 / Hit@10` của các model hỗ trợ ngữ cảnh dài, và Stage 1 `Hybrid RRF 50-50` hiện vẫn có `Hit@10` thấp hơn `semantic` (`81.90%` vs `83.62%` trên QA).

## Bước tiếp theo

1. Tách tập **validation / test** để tối ưu Stage 1 (so sánh `semantic` pool vs `hybrid` / weighted fusion trên Qdrant) mà không tune trên test.
2. Chạy thí nghiệm A/B giữ nguyên `pool_hash` để đo riêng tác động của `max_length = 2304` (không cắt `1024` ký tự) cho các model hỗ trợ ngữ cảnh dài.
