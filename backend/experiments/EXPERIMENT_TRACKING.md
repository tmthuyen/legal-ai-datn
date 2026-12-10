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
- **Hệ thống:** Qdrant Local (Dense Cosine + Sparse BM25 `k1=1.5, b=0.75` + RRF), GPU Tesla T4, `Top-K = 10` (`stage1_k ~ 30` khi bật reranker)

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

- **So sánh Paired Bootstrap 95% CI (10.000 lần lấy mẫu lại, lấy `BAAI/bge-reranker-v2-m3` làm mốc):**
  - So với `hybrid_pool` (`depth = 30`): `Hit@1` nhỉnh hơn `+5.46%` (CI `[+0.57, +10.34]`, chắc chắn hơn); `MRR@10` hơn `+0.0206` (`[-0.0142, +0.0561]`).
  - So với `Vietnamese_Reranker`: `Hit@1` hơn `+1.72%` (`[-2.87, +6.32]`), `MRR@10` hơn `+0.0082` (`[-0.0251, +0.0410]`) -> gần như tương đương khi cùng bị giới hạn 512 token.
  - So với `ViRanker`: `Hit@1` hơn `+3.74%` (`[+0.29, +7.18]`), `MRR@10` hơn `+0.0363` (`[+0.0130, +0.0603]`).
  - So với `vietnamese-legal-reranker-bge-base`: `Hit@1` hơn `+8.62%` (`[+4.02, +12.93]`), `MRR@10` hơn `+0.0664` (`[+0.0340, +0.0991]`).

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

## 7. Thực Nghiệm 7 — Tối Ưu Stage 1 (`Val/Test Split`) & Kiểm Chứng A/B Ngữ Cảnh Dài (`V12`, 2026-12-09)
- **Tập dữ liệu:** `data/eval/qa_civil_family_scope.json` (`348` câu) chia phân tầng cố định (`seed = 42`) thành **`val` (`104` câu: `100` SINGLE_HOP, `4` MULTI_HOP_INTRA_DOC)** và **`test` (`244` câu: `235` SINGLE_HOP, `9` MULTI_HOP_INTRA_DOC, `dataset_hash = b7fd29f5bdc8edc9`)**.
- **Môi trường cố định:** `Tesla T4`, `float16`, `batch_size = 16`, `warm-up = 3`, `depth = 30`.

### 7.1 Pha A — Chọn cấu hình Stage 1 trên Validation (`104` câu)
| Cấu hình Stage 1 | Pool Ceiling `Hit@30` (%) | Hit@10 (%) | Hit@5 (%) | Hit@1 (%) | MRR@10 | PoolHash (Val) |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `hybrid_50_50` | 85.58% | 75.00% | 69.23% | 41.35% | 0.5358 | `6e0db40cdf6044bf` |
| **`weighted_rrf_70_30` (được chọn)** | **88.46%** | **75.00%** | 68.27% | **45.19%** | **0.5557** | `74e4b2d7a6f29fa2` |
| `weighted_rrf_80_20` | **88.46%** | 74.04% | **70.19%** | **45.19%** | **0.5558** | `da257760c1a599d3` |
| `weighted_rrf_90_10` | 87.50% | 72.12% | 68.27% | **45.19%** | 0.5536 | `8bbe1bc9a691f58c` |
| `semantic_only` | 87.50% | 74.04% | 68.27% | 44.23% | 0.5449 | `0fef86e065dc0b13` |

### 7.2 Pha B1 (`512` tok, cap `1024` char) & B2 (`2304` tok, full) trên Test (`244` câu, cùng `pool_hash = d4d200e82e9605c6`, trần `Hit@30 = 94.67%`)
| Phương pháp / Model | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | Recall@5 (%) | Recall@10 (%) | MRR@10 | NDCG@10 | Rerank Med / P95 (ms) | CharTrunc / TokTrunc |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `bm25` | 34.84% | 59.43% | 70.08% | 59.02% | 69.47% | 0.4509 | 0.5081 | — | — |
| **`semantic` (`vnlegal-lal`)** | **51.23%** | 77.87% | **87.70%** | 76.43% | 86.89% | **0.6319** | **0.6840** | — | — |
| `hybrid` (`50/50` cũ) | 43.44% | 73.77% | 84.84% | 72.95% | 84.02% | 0.5719 | 0.6335 | — | — |
| `weighted_rrf` (`70/30`) | 45.90% | 77.87% | 85.25% | 77.05% | 84.63% | 0.5978 | 0.6554 | — | — |
| `hybrid_pool` (`70/30`, `depth=30 -> 10`) | 45.90% | 78.69% | **87.70%** | 77.87% | **87.09%** | 0.6033 | 0.6652 | — | — |
| `rerank512[BAAI/bge-reranker-v2-m3]` | 49.59% | 73.77% | 81.15% | 73.36% | 80.53% | 0.6002 | 0.6458 | 335.21 / 448.09 | 1836 / 0 |
| `rerank512[AITeamVN/Vietnamese_Reranker]` | 44.67% | 71.31% | 80.33% | 70.29% | 79.92% | 0.5699 | 0.6212 | 280.37 / 387.00 | 1836 / 0 |
| `rerank512[namdp-ptit/ViRanker]` | 44.26% | 70.49% | 81.15% | 69.67% | 80.74% | 0.5516 | 0.6085 | 341.64 / 456.30 | 1836 / 0 |
| `rerank512[vietnamese-legal-reranker-bge-base]` | 38.93% | 67.62% | 82.38% | 67.01% | 81.76% | 0.5173 | 0.5853 | 104.99 / 145.95 | 1836 / 0 |
| **`rerank2304[BAAI/bge-reranker-v2-m3]`** | **50.00%** | **79.51%** | 84.02% | **79.10%** | 83.40% | 0.6177 | 0.6664 | 1247.22 / 1550.51 | 0 / 0 |
| `rerank2304[AITeamVN/Vietnamese_Reranker]` | 44.67% | 72.95% | 80.74% | 71.93% | 80.33% | 0.5759 | 0.6270 | 1247.89 / 1488.05 | 0 / 0 |
| `rerank2304[namdp-ptit/ViRanker]` | 46.31% | 73.36% | 81.56% | 72.34% | 81.15% | 0.5768 | 0.6290 | 1255.28 / 1542.40 | 0 / 0 |

### 7.3 So sánh Paired Bootstrap 95% CI (10.000 lần lấy mẫu lại trên tập Test `244` câu, dùng chung `pool_hash`)
- **Ảnh hưởng khi mở rộng độ dài từ `512` lên `2304` token (đọc hết cả Điều luật):**
  - `bge-reranker-v2-m3`: `Hit@5` tăng `+5.74%` (`[+2.87, +9.02]`, cải thiện rõ rệt); `MRR@10` tăng `+0.0175` (`[-0.0049, +0.0401]`).
  - `ViRanker`: `MRR@10` tăng `+0.0251` (`[+0.0033, +0.0490]`).
  - `Vietnamese_Reranker`: `MRR@10` chỉ nhích nhẹ `+0.0060` (`[-0.0170, +0.0301]`).
- **So `rerank2304[bge-reranker-v2-m3]` với các hướng còn lại:**
  - vs `hybrid` (`50/50` cũ): `Hit@1` hơn `+6.56%` (`[+0.41, +12.70]`), `Hit@5` hơn `+5.74%` (`[+0.82, +10.66]`), `MRR@10` hơn `+0.0459` (`[+0.0059, +0.0871]`).
  - vs `rerank2304[Vietnamese_Reranker]`: `Hit@5` hơn `+6.56%` (`[+2.05, +11.07]`), `MRR@10` hơn `+0.0418` (`[+0.0040, +0.0779]`).
  - vs `rerank2304[ViRanker]`: `Hit@5` hơn `+6.15%` (`[+2.05, +10.25]`), `MRR@10` hơn `+0.0409` (`[+0.0136, +0.0691]`).
  - vs `hybrid_pool` (`70/30`): `Hit@1` hơn `+4.10%` (`[-2.05, +10.25]`), `MRR@10` hơn `+0.0144` (`[-0.0268, +0.0545]`, chênh lệch chưa rõ hẳn).
  - vs `semantic` (`vnlegal-lal`): `Hit@1` kém `-1.23%` (`[-7.38, +4.92]`), `MRR@10` kém `-0.0142` (`[-0.0582, +0.0301]`).

---

## 8. Thực Nghiệm 8 — Kết hợp điểm Stage 1 + Reranker, chọn độ sâu ứng viên & test thêm 3 bộ tình huống (`V13`, 2026-12-10)
- **Tập dữ liệu chính:** `data/eval/qa_civil_family_scope.json` (`348` câu, chia cố định theo `seed = 42` thành `val = 104` câu với `pool_hash = 74e4b2d7a6f29fa2` và `test = 244` câu với `dataset_hash = b7fd29f5bdc8edc9`, `pool_hash = d4d200e82e9605c6`).
- **Cấu hình chạy:** `Tesla T4`, `float16`, `batch_size = 16`, `warm-up = 3`, Stage 1 `Weighted RRF (0.70 Semantic / 0.30 BM25)`, Reranker `BAAI/bge-reranker-v2-m3`, `max_length = 2304`, không cắt ký tự (`truncated_pairs = 0` trên mọi lượt chạy).
- **Cách trộn điểm:** Chuẩn hóa điểm Stage 1 và logit Reranker về cùng khoảng `[0, 1]` theo từng câu hỏi (`minmax`: `alpha * norm_stage1 + (1 - alpha) * norm_rerank`) và chạy đối chứng theo thứ hạng (`rank_fusion`). Trước khi chạy, đặt sẵn quy tắc chọn cấu hình trên tập `Val` theo `MRR@10` cao nhất (nếu hòa thì xét tiếp `Hit@5`, `Hit@1`, ưu tiên `depth` và `alpha` nhỏ hơn).

### 8.1 Pha 1 — Thử lưới độ sâu và hệ số `alpha` trên tập Validation (`104` câu)
*(Mốc chạy thuần `bge-reranker-v2-m3` 1 lượt ở `depth = 30` để lấy điểm gốc: `Hit@1 = 47.12%`, `Hit@5 = 72.12%`, `Hit@10 = 76.92%`, `MRR@10 = 0.5754`, `NDCG@10 = 0.6178`, thời gian rerank trung vị `927.66 ms`)*

| Depth | Chế độ Fusion | Alpha | Pool Ceiling (%) | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | MRR@10 | NDCG@10 | Est. Rerank Med (ms) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`30`** | **`minmax` (chốt)** | **`0.4`** | **88.46%** | **50.96%** | **73.08%** | **77.88%** | **0.6102** | **0.6475** | 927.66 ms |
| `20` | `minmax` | `0.4` | 84.62% | 50.00% | **73.08%** | **77.88%** | 0.6054 | 0.6440 | 618.44 ms |
| `20` | `minmax` | `0.3` | 84.62% | 50.00% | 72.12% | 77.88% | 0.6037 | 0.6429 | 618.44 ms |
| `30` | `minmax` | `0.5` | 88.46% | 50.00% | **73.08%** | 77.88% | 0.6013 | 0.6408 | 927.66 ms |
| `15` | `minmax` | `0.3` | 79.81% | 49.04% | 71.15% | 76.92% | 0.5953 | 0.6340 | 463.83 ms |
| `20` | `minmax` | `0.5` | 84.62% | 49.04% | **73.08%** | 77.88% | 0.5952 | 0.6364 | 618.44 ms |
| `15` | `minmax` | `0.4` | 79.81% | 49.04% | 72.12% | 76.92% | 0.5942 | 0.6332 | 463.83 ms |
| `30` | `minmax` | `0.2` | 88.46% | 50.00% | 72.12% | 75.96% | 0.5937 | 0.6298 | 927.66 ms |
| `15` | `minmax` | `0.5` | 79.81% | 49.04% | 71.15% | 77.88% | 0.5933 | 0.6339 | 463.83 ms |
| `30` | `minmax` | `0.3` | 88.46% | 49.04% | 72.12% | 75.96% | 0.5926 | 0.6288 | 927.66 ms |
| `20` | `minmax` | `0.2` | 84.62% | 49.04% | 72.12% | 75.96% | 0.5912 | 0.6276 | 618.44 ms |
| `20` | `rank_fusion` | `0.2` | 84.62% | 49.04% | 72.12% | 75.96% | 0.5910 | 0.6273 | 618.44 ms |
| `30` | `rank_fusion` | `0.2` | 88.46% | 49.04% | 72.12% | 75.96% | 0.5902 | 0.6267 | 927.66 ms |
| `30` | `rank_fusion` | `0.4` | 88.46% | 48.08% | 72.12% | 77.88% | 0.5893 | 0.6303 | 927.66 ms |
| `20` | `rank_fusion` | `0.3` | 84.62% | 48.08% | 72.12% | 77.88% | 0.5886 | 0.6300 | 618.44 ms |
| `30` | `rank_fusion` | `0.3` | 88.46% | 48.08% | 72.12% | 77.88% | 0.5886 | 0.6300 | 927.66 ms |
| `15` | `rank_fusion` | `0.2` | 79.81% | 49.04% | 71.15% | 75.96% | 0.5881 | 0.6248 | 463.83 ms |
| `20` | `rank_fusion` | `0.4` | 84.62% | 48.08% | 72.12% | 77.88% | 0.5873 | 0.6303 | 618.44 ms |
| `20` | `rank_fusion` | `0.5` | 84.62% | 48.08% | 72.12% | **78.85%** | 0.5855 | 0.6309 | 618.44 ms |
| `30` | `rank_fusion` | `0.5` | 88.46% | 48.08% | **73.08%** | 77.88% | 0.5849 | 0.6282 | 927.66 ms |
| `15` | `rank_fusion` | `0.3` | 79.81% | 48.08% | 71.15% | 76.92% | 0.5840 | 0.6242 | 463.83 ms |
| `15` | `rank_fusion` | `0.4` | 79.81% | 48.08% | 70.19% | 76.92% | 0.5837 | 0.6252 | 463.83 ms |
| `15` | `minmax` | `0.2` | 79.81% | 48.08% | 71.15% | 75.96% | 0.5831 | 0.6216 | 463.83 ms |
| `15` | `rank_fusion` | `0.5` | 79.81% | 48.08% | 71.15% | 77.88% | 0.5823 | 0.6260 | 463.83 ms |
| `20` | `none / baseline` | `0.0` | 84.62% | 48.08% | 72.12% | 75.96% | 0.5805 | 0.6197 | 618.44 ms |
| `30` | `none / baseline` | `0.0` | 88.46% | 47.12% | 72.12% | 76.92% | 0.5754 | 0.6178 | 927.66 ms |
| `15` | `none / baseline` | `0.0` | 79.81% | 47.12% | 71.15% | 75.96% | 0.5738 | 0.6144 | 463.83 ms |

*(Chốt trên tập Val: `depth = 30`, `fusion_mode = minmax`, `alpha = 0.4`. Ghi chú thêm: `depth = 20, minmax, alpha = 0.4` giữ nguyên được `Hit@5` và `Hit@10` mà giảm khoảng 1/3 thời gian rerank, phù hợp nếu sau này cần tối ưu tốc độ API.)*

### 8.2 Pha 2 — Chạy xác nhận 1 lần trên tập Test (`244` câu QA thật, `pool_hash = d4d200e82e9605c6`, trần `Hit@30 = 94.67%`)

| Phương pháp / Cấu hình | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | Recall@5 (%) | Recall@10 (%) | MRR@10 | NDCG@10 | Rerank Med / P95 (ms) | Total Med / P95 (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `hybrid` (`50/50` cũ) | 43.44% | 73.77% | 84.84% | 72.95% | 84.02% | 0.5719 | 0.6335 | — | 250.60 / 370.01 |
| `hybrid_pool` (`Weighted RRF 70/30, d=30`) | 45.90% | 78.69% | 87.70% | 77.87% | 87.09% | 0.6033 | 0.6652 | — | 253.88 / 398.88 |
| `semantic` (`vnlegal-lal`) | 51.23% | 77.87% | 87.70% | 76.43% | 86.89% | 0.6319 | 0.6840 | — | 53.80 / 125.81 |
| `v12_ref_d30_a0` (`bge-2304`, `none`, `alpha=0.0`) | 50.00% | 79.51% | 84.02% | 79.10% | 83.40% | 0.6177 | 0.6664 | 1078.94 / 1298.95 | 1320.28 / 1611.63 |
| **`v13_frozen` (`bge-2304`, `minmax`, `alpha=0.4`)** | **54.51%** | **82.79%** | **88.11%** | **81.97%** | **87.70%** | **0.6581** | **0.7073** | **1074.70 / 1301.60** | **1321.50 / 1617.97** |

- **Phân tách theo loại câu hỏi của `v13_frozen` trên Test:** `SINGLE_HOP` (`235` câu): `Hit@1 = 53.62%`, `Hit@5 = 82.55%`, `Hit@10 = 87.66%`, `MRR@10 = 0.6522`; `MULTI_HOP_INTRA_DOC` (`9` câu): `Hit@1 = 77.78%`, `Hit@5 = 88.89%`, `Hit@10 = 100.00%`, `Recall@10 = 88.89%`, `MRR@10 = 0.8111`.
- **So sánh Paired Bootstrap 95% CI (10.000 lần lấy mẫu lại trên Test `244` câu, lấy `v13_frozen` làm mốc):**
  - vs `v12_ref_d30_a0` (rerank thuần): `Hit@1` hơn `+4.51%` (`[+1.23, +7.79]`), `Hit@5` hơn `+3.28%` (`[+0.00, +6.56]`), `MRR@10` hơn `+0.0403` (`[+0.0181, +0.0629]`, cải thiện rõ).
  - vs `hybrid_pool` (`Weighted RRF 70/30`): `Hit@1` hơn `+8.61%` (`[+3.28, +13.93]`), `Hit@5` hơn `+4.10%` (`[+0.41, +7.79]`), `MRR@10` hơn `+0.0548` (`[+0.0226, +0.0869]`, cải thiện rõ).
  - vs `hybrid` (`50/50` cũ): `Hit@1` hơn `+11.07%` (`[+5.74, +16.39]`), `Hit@5` hơn `+9.02%` (`[+4.92, +13.11]`), `MRR@10` hơn `+0.0862` (`[+0.0525, +0.1210]`, cải thiện rõ).
  - vs `semantic` (`vnlegal-lal`): `Hit@1` hơn `+3.28%` (`[-2.46, +9.02]`), `Hit@5` hơn `+4.92%` (`[+0.41, +9.43]`, vượt rõ ở Top-5), `MRR@10` hơn `+0.0261` (`[-0.0120, +0.0644]`, khoảng tin cậy vẫn chạm `0` ở cỡ mẫu `244`).

### 8.3 Pha 3 — Kiểm tra bổ sung trên 3 bộ câu hỏi tình huống (chạy riêng từng bộ, giữ nguyên cấu hình đã chốt)
*(Cả 3 bộ đều được đưa nhãn về cấp Điều (`Article`). Do đây là câu hỏi sinh tự động quanh `29` Điều luật và chưa kiểm duyệt tay toàn bộ (`auto_validated_needs_human_review`), kết quả chỉ dùng để theo dõi riêng, không trộn vào tập Test thật và không dùng để chỉnh lại `alpha`.)*

| Nguồn dữ liệu (Số câu) | Phương pháp | Pool Ceiling@30 (%) | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | MRR@10 | NDCG@10 | Rerank Med / P95 (ms) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`gptluna_v2`** (`248` câu, `pool_hash = 84eac93d18b69e10`) | `hybrid_pool` (`70/30`) | 100.00% | 83.06% | 97.58% | 98.79% | 0.8993 | 0.9218 | — |
| | `semantic` | — | 78.23% | 97.58% | 97.98% | 0.8679 | 0.8965 | — |
| | `hybrid` (`50/50`) | — | 83.87% | **98.79%** | **100.00%** | 0.9033 | 0.9275 | — |
| | `v12_ref_d30_a0` (`none, a=0.0`) | — | 86.29% | 98.39% | 98.79% | 0.9118 | 0.9309 | 456.81 / 1105.18 |
| | **`v13_frozen` (`minmax, a=0.4`)** | — | **87.90%** | 97.98% | 99.60% | **0.9276** | **0.9447** | 453.91 / 1092.82 |
| **`gptluna_v3`** (`196` câu, `pool_hash = 3240ce587620b639`) | `hybrid_pool` (`70/30`) | 96.94% | 56.12% | 84.69% | 90.31% | 0.6808 | 0.7352 | — |
| | `semantic` | — | 44.90% | 78.06% | 84.69% | 0.5795 | 0.6445 | — |
| | `hybrid` (`50/50`) | — | **62.24%** | 86.22% | 90.82% | 0.7191 | 0.7651 | — |
| | `v12_ref_d30_a0` (`none, a=0.0`) | — | 57.14% | 83.16% | 91.84% | 0.6816 | 0.7384 | 545.17 / 1194.68 |
| | **`v13_frozen` (`minmax, a=0.4`)** | — | **62.24%** | **87.76%** | **92.35%** | **0.7296** | **0.7771** | 549.44 / 1196.97 |
| **`geminiflashlite_v3`** (`139` câu, `pool_hash = f914f06e87d4726c`) | `hybrid_pool` (`70/30`) | 92.81% | 54.68% | **76.98%** | 82.01% | 0.6340 | 0.6790 | — |
| | `semantic` | — | 49.64% | 74.82% | 80.58% | 0.6006 | 0.6504 | — |
| | `hybrid` (`50/50`) | — | 52.52% | 74.10% | 83.45% | 0.6188 | 0.6701 | — |
| | `v12_ref_d30_a0` (`none, a=0.0`) | — | 56.12% | **76.98%** | 84.17% | 0.6528 | 0.6982 | 933.90 / 1155.45 |
| | **`v13_frozen` (`minmax, a=0.4`)** | — | **61.15%** | **76.98%** | **84.89%** | **0.6833** | **0.7227** | 932.03 / 1156.49 |

---

## 9. Kết Luận Chung & Hướng Áp Dụng
1. **Không gộp các bộ dữ liệu khác nhau:** `zalo_blds_scope.json` (`65` câu, câu hỏi thiên về văn phong luật), `qa_civil_family_scope.json` (`348` câu, câu hỏi đời thường của người dùng) và `3` bộ tình huống sinh thêm (`gptluna_v2`, `gptluna_v3`, `geminiflashlite_v3`) được báo cáo tách riêng để đánh giá đúng bản chất từng nguồn.
2. **Stage 1 dùng `Weighted RRF (70/30)`:** Trên `Val`, tỷ lệ `70/30` nâng trần `Hit@30` từ `85.58%` lên `88.46%`; trên `Test`, `hybrid_pool` giữ trần `Hit@30 = 94.67%` và `Hit@10 = 87.70%` (tốt hơn bản `50/50` là `84.84%`). Trọng số `0.70 / 0.30` được chọn làm mặc định cho `HybridSearcher`.
3. **Stage 2 kết hợp `BAAI/bge-reranker-v2-m3` (`max_length = 2304`) và trộn điểm `minmax (alpha = 0.4)`:**
   - Khi đọc hết Điều luật (`2304` token), `bge-reranker-v2-m3` vượt rõ rệt các model tiếng Việt cùng kích thước ở Top-5 và MRR. Tuy nhiên nếu chỉ lấy nguyên điểm Reranker (`alpha = 0.0`), `Hit@10` bị tụt xuống `84.02%` so với Stage 1 (`87.70%`).
   - Khi trộn thêm `40%` điểm Stage 1 đã chuẩn hóa theo từng câu (`minmax, alpha = 0.4`), mô hình không bị tăng thêm thời gian xử lý mà đạt **`Hit@1 = 54.51%`, `Hit@5 = 82.79%`, `Hit@10 = 88.11%`, `MRR@10 = 0.6581`** trên tập Test `244` câu (vượt cả rerank thuần lẫn `hybrid_pool` và vượt `semantic` ở `Hit@5`), đồng thời giữ được kết quả tốt trên cả 3 bộ câu hỏi tình huống.
   - **Khuyến nghị triển khai:** Nếu máy chủ có GPU thì bật `BAAI/bge-reranker-v2-m3` + `minmax (alpha = 0.4)` (có thể chọn `depth = 20` để chạy nhanh hơn khoảng 1/3); nếu chạy trên máy chỉ có CPU thì tắt Reranker và dùng thẳng `Weighted RRF 70/30`.
