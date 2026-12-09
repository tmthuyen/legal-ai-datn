# Tổng Hợp Kết Quả Thực Nghiệm Retrieval & Reranker (`EXPERIMENT_TRACKING`)

Tài liệu này tổng hợp toàn bộ các mốc thực nghiệm đánh giá tầng truy xuất thông tin (Embedding, Sparse BM25, Hybrid RRF và Cross-Encoder Reranker) trong thư mục `backend/experiments/`.

---

## 1. Thực Nghiệm 1 — Embedding Ablation Study (2026-10-14)
- **Ngữ liệu:** `912` điều luật (Hiến pháp 2013, BLDS 2015, NĐ 21/2021, NĐ 19/2019, NQ 02/2022)
- **Tập kiểm thử:** `data/eval/benchmark_queries.json` (`25` câu hỏi thực tế)

| Cấu hình Thực nghiệm | Model Embedding | Dạng Văn bản | Hit@1 (%) | Hit@3 (%) | Hit@5 (%) | MRR | NDCG@5 | Latency TB (ms) |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| BGE-M3 (Plain Text) | `BAAI/bge-m3` | `plain` | 84.0% | 100.0% | 100.0% | 0.9133 | 0.8962 | 514.6 ms |
| BGE-M3 (Context-Enriched) | `BAAI/bge-m3` | `enriched` | 92.0% | 100.0% | 100.0% | 0.9600 | 0.9196 | 514.1 ms |
| **VNLegal-LAL (Context-Enriched)** | `darklethelong/vnlegal-lal` | `enriched` | **96.0%** | **100.0%** | **100.0%** | **0.9800** | **0.9509** | 870.0 ms |

- **Kết luận:** Bổ sung ngữ cảnh phân cấp (`Document > Chapter > Section > Article`) tăng `+8.0%` Hit@1 trên `BGE-M3`; mô hình chuyên miền pháp luật `VNLegal-LAL` đạt `96.0%` Hit@1 và được chọn làm bộ nhúng chính.

---

## 2. Thực Nghiệm 2 — Baseline Retrieval trên Tập Zalo (2026-10-30, ChromaDB)
- **Tập kiểm thử:** `data/eval/zalo_blds_scope.json` (`65` câu: `58` SINGLE_HOP, `2` MULTI_HOP_INTRA_BLDS, `5` MULTI_HOP_CROSS_DOC)
- **Top-K:** `10`

| Phương pháp | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | Recall@1 (%) | Recall@5 (%) | Recall@10 (%) | MRR@10 | NDCG@10 | Latency TB (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| BM25 (Lexical) | 60.00% | 80.00% | 81.54% | 54.87% | 76.92% | 77.69% | 0.6827 | 0.6875 | 12.05 ms |
| Dense Semantic (`vnlegal-lal`) | 69.23% | **90.77%** | **93.85%** | 64.10% | **86.15%** | **91.54%** | **0.7900** | **0.8028** | 1203.82 ms |
| Hybrid (BM25 + Semantic RRF) | **70.77%** | 84.62% | **93.85%** | **65.64%** | 80.77% | 91.28% | 0.7715 | 0.7876 | 1195.02 ms |

---

## 3. Thực Nghiệm 3 — Qdrant Hybrid & Cross-Encoder Reranker trên Tập QA Dân sự + HNGĐ (2026-12-08)
- **Tập kiểm thử:** `data/eval/qa_civil_family_scope.json` (`348` câu: `335` SINGLE_HOP, `13` MULTI_HOP_INTRA_DOC)
- **Hệ thống:** Qdrant Local (Dense Cosine + Sparse BM25 `k1=1.5, b=0.75` + RRF), GPU Google Colab T4, `Top-K = 10` (`stage1_k ~ 30` khi bật reranker)

| Phương pháp / Model | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | Recall@5 (%) | Recall@10 (%) | MRR@10 | NDCG@10 | Latency TB (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `bm25` | 34.77% | 59.77% | 69.83% | 59.05% | 69.11% | 0.4539 | 0.5092 | 127.84 ms |
| `semantic` (`vnlegal-lal`) | **49.14%** | 75.00% | **83.62%** | 73.85% | **82.90%** | **0.6059** | **0.6551** | 60.24 ms |
| `hybrid` (BM25 + Semantic RRF) | 42.82% | 72.41% | 81.90% | 71.41% | 81.18% | 0.5616 | 0.6186 | 247.50 ms |
| **`hybrid_rerank` (`BAAI/bge-reranker-v2-m3`)** | **49.14%** | **77.01%** | 81.32% | **76.29%** | 80.60% | 0.6031 | 0.6491 | 1187.20 ms *(lần nhanh nhất trong 3 run giống nhau)* |
| `hybrid_rerank` (`namdp-ptit/ViRanker`) | 46.84% | 71.26% | 79.60% | 70.40% | 79.17% | 0.5713 | 0.6202 | 1200.90 ms |
| `hybrid_rerank` (`AITeamVN/Vietnamese_Reranker`) | 46.26% | 72.41% | 79.31% | 71.26% | 78.88% | 0.5771 | 0.6251 | 1199.52 ms |
| `hybrid_rerank` (`kiencnt2205/vietnamese-legal-reranker-bge-base`) | 42.82% | 70.40% | 80.17% | 69.68% | 79.31% | 0.5427 | 0.5989 | 375.70 ms |

---

## 4. Thực Nghiệm 4 — Qdrant Hybrid & Cross-Encoder Reranker trên Tập Zalo (2026-12-08)
- **Tập kiểm thử:** `data/eval/zalo_blds_scope.json` (`65` câu)
- **Top-K:** `10`

| Phương pháp / Model | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | Recall@5 (%) | Recall@10 (%) | MRR@10 | NDCG@10 | Latency TB (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `bm25` | 63.08% | 81.54% | 84.62% | 78.46% | 80.77% | 0.7073 | 0.7131 | 139.60 ms |
| `semantic` (`vnlegal-lal`) | 67.69% | **90.77%** | **93.85%** | **86.15%** | **91.54%** | 0.7797 | 0.7950 | 1379.70 ms |
| **`hybrid` (BM25 + Semantic RRF)** | **70.77%** | 89.23% | 92.31% | 85.38% | 90.26% | **0.7860** | **0.7989** | 1498.00 ms |
| `hybrid_rerank` (`BAAI/bge-reranker-v2-m3`, run GPU `133412`) | 66.15% | 87.69% | 92.31% | 83.59% | 88.72% | 0.7551 | 0.7741 | 692.00 ms |
| `hybrid_rerank` (`BAAI/bge-reranker-v2-m3`, run `135612`) | 67.69% | 89.23% | 92.31% | 84.62% | 89.49% | 0.7710 | 0.7860 | 25206.80 ms |
| `hybrid_rerank` (`AITeamVN/Vietnamese_Reranker`) | 66.15% | 89.23% | 92.31% | 85.90% | 88.97% | 0.7610 | 0.7761 | 26105.70 ms |
| `hybrid_rerank` (`kiencnt2205/vietnamese-legal-reranker-bge-base`) | 61.54% | 83.08% | 87.69% | 80.26% | 85.38% | 0.7031 | 0.7246 | 339.90 ms |
| `hybrid_rerank` (`namdp-ptit/ViRanker`) | 61.54% | 81.54% | 87.69% | 77.69% | 84.36% | 0.7014 | 0.7190 | 748.60 ms |

---

## 5. Thực Nghiệm 5 — Benchmark Có Kiểm Soát (`v3`) trên Tập QA Dân sự + HNGĐ (2026-12-09)
- **Tập kiểm thử:** `data/eval/qa_civil_family_scope.json` (`348` câu: `335` SINGLE_HOP, `13` MULTI_HOP_INTRA_DOC, `dataset_hash = e5de1d84ff9856c1`)
- **Môi trường & kiểm soát (`run_id = 20261209_034251`):** `Tesla T4`, `float16`, `batch_size = 16`, `warm-up = 3`, khóa chung `locked_candidate_pool_d30.json` (`depth = 30`, `pool_hash = 83015543d39fa7bf`, trần `Hit@30 = 91.09%`), giới hạn đầu vào chung `max_length = 512`, `query_char_limit = 384`, `passage_char_limit = 1024` (`truncated_pairs = 0 / 10.440`).

| Phương pháp / Model | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | Recall@5 (%) | Recall@10 (%) | MRR@10 | NDCG@10 | Total Med / P95 (ms) | Rerank Med / P95 (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `bm25` | 34.77% | 59.77% | 69.83% | 59.05% | 69.11% | 0.4539 | 0.5092 | 137.3 / 295.1 | — |
| **`semantic` (`vnlegal-lal`)** | **49.14%** | **75.00%** | **83.62%** | **73.85%** | **82.90%** | **0.6059** | **0.6551** | **58.7 / 133.6** | — |
| `hybrid` (`top_k = 10`) | 42.82% | 72.41% | 81.90% | 71.41% | 81.18% | 0.5616 | 0.6186 | 262.9 / 438.1 | — |
| `hybrid_pool` (`depth = 30 -> Top-10`) | 42.82% | 72.41% | 82.47% | 71.41% | 81.75% | 0.5616 | 0.6213 | 258.9 / 428.7 | — |
| **`hybrid_rerank` (`BAAI/bge-reranker-v2-m3`)** | **48.28%** | **72.13%** | 78.16% | **71.26%** | 77.59% | **0.5822** | **0.6275** | 608.1 / 849.5 | 333.81 / 463.48 |
| `hybrid_rerank` (`AITeamVN/Vietnamese_Reranker`) | 46.55% | 70.98% | 78.45% | 70.11% | 77.73% | 0.5740 | 0.6203 | 605.9 / 848.0 | 323.74 / 451.72 |
| `hybrid_rerank` (`namdp-ptit/ViRanker`) | 44.54% | 67.82% | 77.59% | 67.10% | 76.87% | 0.5459 | 0.5979 | 609.0 / 846.0 | 334.37 / 471.45 |
| `hybrid_rerank` (`kiencnt2205/vietnamese-legal-reranker-bge-base`) | 39.66% | 66.38% | **80.46%** | 65.52% | **79.74%** | 0.5158 | 0.5835 | 377.4 / 558.5 | 112.45 / 159.35 |

- **Paired Bootstrap 95% CI (10.000 mẫu, so `BAAI/bge-reranker-v2-m3` với các phương pháp khác):**
  - vs `hybrid_pool` (`depth = 30`): $\Delta\text{Hit@1} = +5.46$ điểm % (`[+0.57, +10.34]`, có ý nghĩa thống kê); $\Delta\text{MRR@10} = +0.0206$ (`[-0.0142, +0.0561]`).
  - vs `Vietnamese_Reranker`: $\Delta\text{Hit@1} = +1.72$ điểm % (`[-2.87, +6.32]`); $\Delta\text{MRR@10} = +0.0082$ (`[-0.0251, +0.0410]`) $\rightarrow$ tương đương về mặt thống kê ở ngưỡng 512 token.
  - vs `ViRanker`: $\Delta\text{Hit@1} = +3.74$ (`[+0.29, +7.18]`); $\Delta\text{MRR@10} = +0.0363$ (`[+0.0130, +0.0603]`, có ý nghĩa thống kê).
  - vs `vietnamese-legal-reranker-bge-base`: $\Delta\text{Hit@1} = +8.62$ (`[+4.02, +12.93]`); $\Delta\text{MRR@10} = +0.0664$ (`[+0.0340, +0.0991]`, có ý nghĩa thống kê).

---

## 6. Thực Nghiệm 6 — Benchmark Có Kiểm Soát (`v3`) trên Tập Zalo (2026-12-09)
- **Tập kiểm thử:** `data/eval/zalo_blds_scope.json` (`65` câu)
- **Kiểm soát (`run_id = 20261209_034251`):** `Tesla T4`, `float16`, `batch_size = 16`, `pool_hash = 69b91837bf34a063` (`depth = 30`, trần `Hit@30 = 95.38%`), `max_length = 512`, `passage_char_limit = 1024` (`truncated_pairs = 0 / 1.950`).

| Phương pháp / Model | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | Recall@5 (%) | Recall@10 (%) | MRR@10 | NDCG@10 | Total Med / P95 (ms) | Rerank Med / P95 (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `bm25` | 63.08% | 81.54% | 84.62% | 78.46% | 80.77% | 0.7073 | 0.7131 | 128.0 / 248.3 | — |
| `semantic` (`vnlegal-lal`) | 67.69% | **90.77%** | **93.85%** | **86.15%** | **91.54%** | 0.7797 | 0.7950 | 60.5 / 137.9 | — |
| **`hybrid` / `hybrid_pool`** | **70.77%** | 89.23% | 92.31% | 85.38% | 90.26% | **0.7860** | **0.7989** | 244.9 / 390.9 | — |
| `hybrid_rerank` (`BAAI/bge-reranker-v2-m3`) | 69.23% | 84.62% | 92.31% | 80.00% | 89.49% | 0.7707 | 0.7825 | 554.2 / 708.3 | 295.66 / 379.29 |
| `hybrid_rerank` (`AITeamVN/Vietnamese_Reranker`) | 60.00% | 87.69% | 90.77% | 84.36% | 87.95% | 0.7186 | 0.7429 | 605.9 / 760.1 | 341.09 / 412.16 |
| `hybrid_rerank` (`namdp-ptit/ViRanker`) | 58.46% | 81.54% | 90.77% | 77.95% | 86.41% | 0.6768 | 0.7082 | 596.5 / 861.6 | 338.07 / 409.40 |
| `hybrid_rerank` (`kiencnt2205/vietnamese-legal-reranker-bge-base`) | 60.00% | 81.54% | 87.69% | 78.72% | 85.38% | 0.6919 | 0.7159 | 348.5 / 487.5 | 97.76 / 121.79 |

---

## 7. Ghi Chú Phương Pháp Luận & Kết Luận Chung
1. **Không gộp hai bộ dữ liệu:** `zalo_blds_scope.json` (`65` câu, văn phong pháp lý) và `qa_civil_family_scope.json` (`348` câu, văn phong đời thường) có phân bố khác nhau nên được báo cáo tách biệt.
2. **Hiệu quả Reranker khi khóa công bằng (`v3`):** Trên cùng `candidate_pool` (`depth = 30`), cùng T4 `float16` và độ dài chung `512` token / `1024` ký tự, `BAAI/bge-reranker-v2-m3` dẫn đầu nhóm Reranker, cải thiện có ý nghĩa thống kê `Hit@1` so với `hybrid_pool` trên QA (`42.82%` $\to$ `48.28%`), và vượt có ý nghĩa thống kê `ViRanker` lẫn `vietnamese-legal-reranker-bge-base`.
3. **Tác động của giới hạn độ dài văn bản (`1024` ký tự vs `2304` token ở Thực nghiệm 3):** Khi cắt ngắn passage xuống `1024` ký tự ở `v3`, tốc độ rerank giảm xuống ~`334 ms` nhưng `Hit@5` và `Hit@10` trên QA giảm so với Thực nghiệm 3 (`Hit@5`: `77.01%` $\to$ `72.13%`), đồng thời chưa vượt được `semantic` (`vnlegal-lal`: `Hit@10 = 83.62%`). Bước tiếp theo (Hướng 2) cần tối ưu Stage 1 (`Semantic` pool / Weighted fusion) trên validation tách biệt và kiểm chứng A/B giữ nguyên `pool_hash` ở ngưỡng ngữ cảnh dài.
