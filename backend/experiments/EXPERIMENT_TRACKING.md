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

## 9. Thực Nghiệm 9 — Benchmark Chính Thức Luồng Mới (`post_flat`, 2026-12-20)
- **Mục tiêu:** Đo kiểm toàn diện luồng retrieval mặc định mới (`Hybrid Weighted RRF 70/30` $\rightarrow$ `GraphTraverse` mở rộng phân cấp & quan hệ pháp lý $\rightarrow$ `post_flat` gom thông minh Khoản/Điểm $\rightarrow$ `Cross-Encoder Rerank`) đối chiếu trực tiếp với baseline Stage 1 cũ (`stage1_hybrid_pool`, `stage1_hybrid_rerank`) ở các mức `seed_top_k ∈ {2, 5, 8}`.
- **Script & artifact kết quả:** `backend/scripts/benchmark_post_flat_survey.py` $\rightarrow$ [postflatrealdataset.json](file:///d:/%C4%90%E1%BB%93%20%C3%A1n%20tn/legal-ai-datn/backend/experiments/eval/postflatrealdataset.json) (`2026-12-20T15:01:28`), [postflatllmscenario.json](file:///d:/%C4%90%E1%BB%93%20%C3%A1n%20tn/legal-ai-datn/backend/experiments/eval/postflatllmscenario.json) (`2026-12-20T15:11:45`).
- **Môi trường & cấu hình đo:** GPU `Tesla T4` (`14.56 GB VRAM`, `float16`, `batch_size = 16`, `--offline-kg` nạp `1,045` Article nodes từ `nodes.json` + `relations.json`, Qdrant local Dense Cosine + Sparse BM25, `--no-cache`, `--warm-up = 3`). Stage 1 dùng `Weighted RRF (0.70 / 0.30, k = 60)`; Reranker `BAAI/bge-reranker-v2-m3` (`max_length = 2304`, `minmax alpha = 0.4`); `post_flat` chiến lược `smart` (`short_article_char_limit = 1800`) với budget `post_flat_top_k = 6`, `post_flat_max_total_chars = 4500`.

### 9.1 Bộ câu hỏi thật (`zalo_blds_scope` & `qa_civil_family_test`)

| Tập dữ liệu (Số câu) | Phương pháp / Cấu hình | Seed Hit (%) | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | Recall@5 (%) | MRR@10 | NDCG@10 | Total Med / P95 (ms) | Breakdown Med `S1 / GF / RR` (ms) | Out Arts / Chars | Peak VRAM (MB) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`zalo_blds_scope`** (`65` câu) | `stage1_hybrid_pool` | — | 70.77% | 86.15% | **92.31%** | 82.82% | 0.7868 | 0.7969 | 231.09 / 246.71 | `231.09 / 0.00 / 0.00` | `10.00` / `8,347` | — |
| | `stage1_hybrid_rerank` | — | 69.23% | **89.23%** | 90.77% | **85.13%** | 0.7784 | 0.7915 | 603.46 / 1098.84 | `231.09 / 0.00 / 363.92` | `10.00` / `8,867` | 2687.81 |
| | `pf_k2_t6_c4500_a0.4` | 83.08% | 70.77% | 81.54% | 81.54% | 77.18% | 0.7615 | 0.7436 | 273.95 / 412.96 | `231.09 / 0.58 / 43.14` | `1.88` / `2,447` | 2569.29 |
| | `pf_k5_t6_c4500_a0.4` | 86.15% | 72.31% | 86.15% | 86.15% | 82.05% | 0.7923 | 0.7814 | 350.67 / 608.57 | `231.09 / 1.00 / 118.36` | `4.37` / `3,753` | 2655.31 |
| | **`pf_k8_t6_c4500_a0.4`** | **89.23%** | **73.85%** | **89.23%** | 89.23% | **85.13%** | **0.8090** | **0.8014** | 397.99 / 606.22 | `231.09 / 1.53 / 166.34` | `5.06` / `3,915` | 2444.40 |
| **`qa_civil_family_test`** (`244` câu) | `stage1_hybrid_pool` | — | 45.90% | 78.69% | 87.70% | 77.87% | 0.6033 | 0.6652 | 242.68 / 299.45 | `242.68 / 0.00 / 0.00` | `10.00` / `9,801` | — |
| | `stage1_hybrid_rerank` | — | 54.51% | **82.79%** | **88.11%** | **81.97%** | **0.6581** | **0.7073** | 1344.15 / 1641.92 | `242.68 / 0.00 / 1107.10` | `10.00` / `10,032` | 2736.61 |
| | `pf_k2_t6_c4500_a0.4` | 63.52% | 52.46% | 62.70% | 62.70% | 61.48% | 0.5758 | 0.5797 | 335.62 / 633.73 | `242.68 / 0.68 / 85.50` | `1.88` / `2,923` | 2427.43 |
| | `pf_k5_t6_c4500_a0.4` | 78.69% | **55.33%** | 74.18% | 74.18% | 73.36% | 0.6373 | 0.6570 | 465.30 / 741.66 | `242.68 / 1.37 / 223.89` | `3.82` / `3,839` | 2448.28 |
| | `pf_k8_t6_c4500_a0.4` | **86.89%** | 54.92% | 75.41% | 75.82% | 74.39% | 0.6417 | 0.6643 | 561.94 / 850.29 | `242.68 / 2.05 / 318.88` | `4.32` / `3,892` | 2485.83 |

- **Phân tách nhóm câu hỏi Multi-Hop:**
  - `zalo_blds_scope` — `MULTI_HOP_CROSS_DOC` (`5` câu): `stage1_hybrid_rerank` đạt `Hit@1 = 80.00%, Hit@5 = 100.00%, Recall@5 = 63.33%, MRR@10 = 0.9000`; cả `pf_k2`, `pf_k5`, `pf_k8` giữ nguyên `Hit@1 = 80.00%, Hit@5 = 100.00%, MRR@10 = 0.9000` (`pf_k2` đạt `Recall@5 = 56.67%`, còn `pf_k5` và `pf_k8` đạt `63.33%`).
  - `zalo_blds_scope` — `MULTI_HOP_INTRA_BLDS` (`2` câu): `pf_k2` chỉ đạt `Hit@5 = 50.00%, Recall@5 = 16.66%, MRR@10 = 0.5000`; khi tăng lên `pf_k5` và `pf_k8` đạt `Hit@5 = 100.00%, Recall@5 = 58.34%, MRR@10 = 0.7500` (cao hơn `stage1_hybrid_rerank` ở `MRR@10 = 0.6666`).
  - `qa_civil_family_test` — `MULTI_HOP_INTRA_DOC` (`9` câu): `stage1_hybrid_rerank` đạt `Hit@1 = 77.78%, Hit@5 = 88.89%, Recall@5 = 66.67%, MRR@10 = 0.8111`; `pf_k5` đạt `Hit@1 = 77.78%, Hit@5 = 88.89%, Recall@5 = 66.67%, MRR@10 = 0.8333` (`pf_k2` tụt `Hit@5` còn `77.78%` và `Recall@5` còn `44.44%`).

### 9.2 Kiểm tra trên 3 bộ câu hỏi tình huống LLM (`postflatllmscenario.json`)
*(Giữ báo cáo tách riêng do là dữ liệu sinh tự động `auto_validated_needs_human_review`, không gộp vào tập Test thật.)*

| Nguồn dữ liệu (Số câu) | Phương pháp / Cấu hình | Seed Hit (%) | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | MRR@10 | NDCG@10 | Total Med / P95 (ms) | Out Arts / Chars | Peak VRAM (MB) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`gptluna_v2`** (`248` câu) | `stage1_hybrid_pool` | — | 83.06% | 97.58% | 98.79% | 0.8993 | 0.9218 | 255.15 / 279.23 | `10.00` / `9,927` | — |
| | `stage1_hybrid_rerank` | — | 87.90% | **97.98%** | **99.60%** | 0.9276 | 0.9447 | 706.14 / 1393.90 | `10.00` / `9,999` | 2705.49 |
| | `pf_k2_t6_c4500_a0.4` | 95.56% | 88.31% | 95.16% | 95.16% | 0.9173 | 0.9263 | 379.35 / 540.18 | `1.90` / `3,054` | 2603.94 |
| | `pf_k5_t6_c4500_a0.4` | 97.98% | 89.11% | 97.18% | 97.18% | 0.9301 | 0.9410 | 487.68 / 678.64 | `3.70` / `3,853` | 2635.20 |
| | **`pf_k8_t6_c4500_a0.4`** | **98.79%** | **89.52%** | **97.98%** | 97.98% | **0.9362** | **0.9475** | 526.46 / 759.07 | `4.22` / `3,906` | 2689.53 |
| **`gptluna_v3`** (`196` câu) | `stage1_hybrid_pool` | — | 56.12% | 84.69% | 90.31% | 0.6808 | 0.7352 | 267.23 / 290.74 | `10.00` / `10,803` | — |
| | `stage1_hybrid_rerank` | — | 61.73% | **87.76%** | **92.86%** | **0.7270** | **0.7762** | 839.13 / 1534.97 | `10.00` / `10,640` | 2709.58 |
| | `pf_k2_t6_c4500_a0.4` | 70.41% | 61.22% | 67.35% | 67.35% | 0.6429 | 0.6509 | 459.67 / 714.51 | `1.91` / `3,179` | 2482.90 |
| | `pf_k5_t6_c4500_a0.4` | 84.69% | **62.76%** | 79.08% | 79.08% | 0.7007 | 0.7238 | 563.86 / 782.97 | `3.64` / `3,984` | 2707.17 |
| | `pf_k8_t6_c4500_a0.4` | **88.27%** | **62.76%** | 82.65% | 82.65% | 0.7132 | 0.7421 | 637.31 / 911.70 | `3.99` / `4,034` | 2630.20 |
| **`geminiflashlite_v3`** (`139` câu) | `stage1_hybrid_pool` | — | 54.68% | **76.98%** | 82.01% | 0.6340 | 0.6790 | 267.35 / 293.81 | `10.00` / `11,028` | — |
| | `stage1_hybrid_rerank` | — | 61.15% | **76.98%** | **84.89%** | **0.6833** | **0.7227** | 1241.47 / 1497.64 | `10.00` / `10,835` | 2717.78 |
| | `pf_k2_t6_c4500_a0.4` | 63.31% | 60.43% | 63.31% | 63.31% | 0.6187 | 0.6225 | 468.28 / 712.88 | `1.83` / `3,197` | 2480.71 |
| | `pf_k5_t6_c4500_a0.4` | 76.98% | **63.31%** | 71.94% | 71.94% | 0.6703 | 0.6828 | 535.85 / 755.71 | `3.80` / `3,875` | 2459.55 |
| | `pf_k8_t6_c4500_a0.4` | **81.29%** | **63.31%** | 73.38% | 74.10% | 0.6799 | 0.6954 | 613.33 / 926.42 | `4.32` / `3,885` | 2593.45 |

### 9.3 Phân tích & điểm nghẽn phát hiện từ Thực nghiệm 9
1. **`k = 2` gây thắt cổ chai ở tầng Seed:** Dù giữ `Hit@1` khá tốt, trần `Seed Hit` thấp khiến `Hit@5` tụt mạnh trên mọi tập câu hỏi đời thường/tình huống (`qa_civil_family_test` chỉ đạt `62.70%`, `gptluna_v3` `67.35%`, `geminiflashlite_v3` `63.31%`), trung bình chỉ trả về `1.83–1.91` Điều luật duy nhất.
2. **Nâng lên `k = 5` (hoặc `k = 8`) cải thiện rõ rệt cả chất lượng lẫn độ gọn ngữ cảnh:**
   - So với `k = 2`, `pf_k5` nâng `Hit@5` trên `qa_civil_family_test` thêm `+11.48%` (`74.18%`), nâng `Hit@1` lên đỉnh `55.33%` (và `63.31%` trên `geminiflashlite_v3`), đồng thời trên `zalo_blds_scope` đạt `MRR@10 = 0.7923` (cao hơn cả `stage1_hybrid_rerank` `0.7784`), trong khi độ trễ trung vị chỉ `350.67–563.86 ms` (nhanh hơn `stage1_hybrid_rerank` khoảng `1.5x–2.9x`).
   - Quan trọng hơn: `post_flat` nén ngữ cảnh đầu ra từ `~8,867–10,835` ký tự (`10.00` Điều ở Stage 1) xuống còn `~3,753–4,034` ký tự (`3.64–5.06` Điều), giảm ~`60%` dung lượng prompt trước khi đẩy vào LLM `4B`.
3. **Nút thắt còn lại ở budget `(top_k = 6, max_total_chars = 4500)`:** Trên `qa_civil_family_test`, `pf_k8` có trần `Seed Hit = 86.89%`, nhưng sau bước cắt budget `(6, 4500)` chỉ còn giữ được trung bình `4.32` Điều duy nhất nên `Hit@5 / Hit@10` dừng ở `75.41% / 75.82%` (rơi ~`11%` so với trần seed). Đây là hướng tối ưu tiếp theo (giới hạn số Khoản/Điều hoặc khảo sát budget `(8, 6000)` trên tập Test).

---

## 10. Thực Nghiệm 10 — Tối Ưu Thứ Tự Budget `4,500` Ký Tự, `per_article_cap = 2`, Bootstrap CI, Tỷ Lệ Sống Sót Node Quan Hệ & Neo4j Thật (`2026-12-22`)
- **Động lực tối ưu (từ Thực nghiệm 9):** Khi đọc luồng `rerank_post_flat_candidates` trong `backend/src/retrieval/retrieval_util.py`, phát hiện hai nguyên nhân khiến `Hit@5` bị tụt ~`11%` trên `qa_civil_family_test`:
  1. Hàm cũ gọi `group_and_sort_reranked_laws` trước khi cắt `max_total_chars = 4500`, khiến các node quan hệ đính kèm của Điều #1 chen lên trước Điều #2/#3 và chiếm hết `4,500` ký tự.
  2. Chưa có giới hạn đa dạng số mảnh/Điều (`max_items_per_article`), khiến một Điều dài nhiều Khoản dễ chiếm trọn `post_flat_top_k = 6`.
- **Thay đổi áp dụng & kiểm chứng:**
  - Chia cắt `4,500` ký tự thành 2 tầng trong `rerank_post_flat_candidates`: giữ các mảnh **trúng trực tiếp ở Top-K trước**, sau đó mới đính kèm node quan hệ (`hop 1 -> hop 2`) bằng phần ký tự còn dư rồi mới gom nhóm `group_and_sort_reranked_laws`.
  - Thử A/B thêm `per_article_cap = 2` (`max_items_per_article = 2` ở lượt ưu tiên 1, tự backfill nếu thiếu `top_k`) so với `cap = 0` (không giới hạn).
  - Nâng mặc định `retrieval_top_k` và `qa_retrieval_top_k` từ `1`/`2` lên `5` trong `api_schemas.py` và `config/config.json`.
- **Artifact kết quả:**
  - Colab GPU `Tesla T4` (`--offline-kg --local-qdrant --no-cache --warm-up 3`, `batch_size = 16`): [post_flat_v2_real.json](file:///d:/%C4%90%E1%BB%93%20%C3%A1n%20tn/legal-ai-datn/backend/experiments/eval/post_flat_v2_real.json) (`2026-12-22T05:07:00`) & [post_flat_v2_llm.json](file:///d:/%C4%90%E1%BB%93%20%C3%A1n%20tn/legal-ai-datn/backend/experiments/eval/post_flat_v2_llm.json) (`2026-12-22T05:23:58`).
  - Máy thật kết nối **Neo4j thật + Qdrant thật** trên CPU (`12` cores, `reranker_dtype = float32`, `batch_size = 8`): [post_flat_neo4j_local_zalo.json](file:///d:/%C4%90%E1%BB%93%20%C3%A1n%20tn/legal-ai-datn/backend/experiments/eval/post_flat_neo4j_local_zalo.json) (`2026-12-22T12:24:47`).

### 10.1 Kết quả A/B trên 2 bộ câu hỏi thật (`post_flat_v2_real.json`, Colab T4)

| Tập dữ liệu (Số câu) | Cấu hình | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | Recall@5 (%) | MRR@10 | NDCG@10 | Total Med / P95 (ms) | Out Arts / Chars | Rel Presence $\rightarrow$ Survival (`Avg Out Rel`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`zalo_blds_scope`** (`65` câu) | `stage1_hybrid_pool` | 70.77% | 86.15% | **92.31%** | 82.82% | 0.7868 | 0.7969 | 74.66 / 85.78 | `10.00` / `8,347` | — |
| | `stage1_hybrid_rerank` | 69.23% | **89.23%** | 90.77% | **85.13%** | 0.7784 | 0.7915 | 483.31 / 1113.23 | `10.00` / `8,867` | — |
| | `pf_k2_t6_c4500_a0.4` (`cap=0`) | 70.77% | 83.08% | 83.08% | 77.95% | 0.7692 | 0.7496 | 121.83 / 290.27 | `1.98` / `2,467` | `70.77%` $\rightarrow$ `97.83%` (`2.05`) |
| | `pf_k2_t6_c4500_a0.4_cap2` | 70.77% | 83.08% | 83.08% | 77.95% | 0.7692 | 0.7496 | 120.37 / 290.38 | `2.00` / `2,463` | `70.77%` $\rightarrow$ `97.83%` (`2.06`) |
| | `pf_k5_t6_c4500_a0.4` (`cap=0`) | 72.31% | 86.15% | 86.15% | 82.05% | 0.7897 | 0.7802 | 210.14 / 479.46 | `4.66` / `3,743` | `81.54%` $\rightarrow$ `84.91%` (`1.09`) |
| | `pf_k5_t6_c4500_a0.4_cap2` | 72.31% | 86.15% | 86.15% | 82.05% | 0.7897 | 0.7802 | 213.27 / 475.58 | `4.69` / `3,735` | `81.54%` $\rightarrow$ `84.91%` (`1.08`) |
| | **`pf_k8_t6_c4500_a0.4`** (`cap=0/2`) | **73.85%** | 87.69% | 87.69% | 83.59% | **0.8013** | **0.7925** | 279.52 / 488.17 | `5.25` / `3,887` | `89.23%` $\rightarrow$ `46.55%` (`0.63`) |
| **`qa_civil_family_test`** (`244` câu) | `stage1_hybrid_pool` | 45.90% | 78.69% | 87.70% | 77.87% | 0.6033 | 0.6652 | 86.20 / 130.46 | `10.00` / `9,801` | — |
| | `stage1_hybrid_rerank` | 54.51% | **82.79%** | **88.11%** | **81.97%** | 0.6581 | **0.7073** | 1337.23 / 1615.39 | `10.00` / `10,032` | — |
| | `pf_k2_t6_c4500_a0.4` (`cap=0`) | 52.46% | 62.70% | 62.70% | 61.48% | 0.5758 | 0.5797 | 199.56 / 518.22 | `1.97` / `2,902` | `80.33%` $\rightarrow$ `98.98%` (`3.15`) |
| | `pf_k2_t6_c4500_a0.4_cap2` | 52.46% | 63.52% | 63.52% | 62.30% | 0.5799 | 0.5849 | 203.69 / 522.06 | `2.00` / `2,904` | `80.33%` $\rightarrow$ `98.98%` (`3.25`) |
| | `pf_k5_t6_c4500_a0.4` (`cap=0`) | **55.33%** | 75.82% | 75.82% | 74.80% | 0.6424 | 0.6639 | 340.00 / 650.46 | `4.21` / `3,880` | `92.21%` $\rightarrow$ `83.56%` (`2.31`) |
| | **`pf_k5_t6_c4500_a0.4_cap2`** | **55.33%** | **78.28%** | **78.28%** | **77.46%** | **0.6494** | **0.6762** | 342.56 / 655.32 | `4.63` / `4,011` | `92.21%` $\rightarrow$ `84.44%` (`2.26`) |
| | `pf_k8_t6_c4500_a0.4` (`cap=0`) | 54.92% | 77.05% | 77.87% | 75.82% | 0.6477 | 0.6726 | 449.57 / 815.36 | `4.77` / `3,928` | `97.13%` $\rightarrow$ `64.98%` (`1.59`) |
| | **`pf_k8_t6_c4500_a0.4_cap2`** | 54.92% | **81.15%** | **81.97%** | **80.12%** | **0.6587** | **0.6919** | 451.18 / 809.96 | `5.13` / `4,049` | `97.13%` $\rightarrow$ `65.40%` (`1.60`) |

- **Paired Bootstrap 95% CI (`10,000` lần lấy mẫu lại) trên `qa_civil_family_test` (`244` câu):**
  - `pf_k5_cap2` vs `pf_k5` (`cap=0`): `Hit@5` hơn **`+2.46%`** (`[+0.82, +4.51]`, có ý nghĩa thống kê), `MRR@10` hơn **`+0.0070`** (`[+0.0020, +0.0133]`, có ý nghĩa thống kê).
  - `pf_k8_cap2` vs `pf_k8` (`cap=0`): `Hit@5` hơn **`+4.10%`** (`[+1.64, +6.56]`, có ý nghĩa thống kê), `MRR@10` hơn **`+0.0110`** (`[+0.0047, +0.0185]`, có ý nghĩa thống kê).
  - `pf_k5_cap2` vs `pf_k2_cap2` (lợi ích nâng `k = 2 -> 5`): `Hit@1` hơn **`+2.87%`** (`[+0.41, +5.74]`), `Hit@5` hơn **`+14.75%`** (`[+10.25, +19.26]`), `Recall@5` hơn **`+15.16%`** (`[+10.86, +19.67]`), `MRR@10` hơn **`+0.0695`** (`[+0.0441, +0.0967]`) — vượt trội rõ ở mọi chỉ số.
  - `pf_k8_cap2` vs `stage1_hybrid_rerank` (Stage 1 cũ `10,032` chars): `Hit@5` chênh `-1.64%` (`[-4.51, +1.23]`, **không còn khác biệt có ý nghĩa thống kê**) và `MRR@10` vượt `+0.0006` (`0.6587` vs `0.6581`), trong khi nén ngữ cảnh còn `4,049` ký tự (giảm `~60%`) và nhanh hơn gần `3x` (`451.18 ms` vs `1337.23 ms`).

### 10.2 Kết quả A/B trên 3 bộ câu hỏi tình huống LLM (`post_flat_v2_llm.json`, Colab T4)

| Nguồn dữ liệu (Số câu) | Cấu hình | Seed Hit (%) | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | MRR@10 | NDCG@10 | Total Med / P95 (ms) | Out Arts / Chars | Rel Survival (`Avg Out Rel`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`gptluna_v2`** (`248` câu) | `stage1_hybrid_pool` | — | 83.06% | 97.58% | **98.79%** | 0.8993 | 0.9218 | 98.00 / 127.33 | `10.00` / `9,927` | — |
| | `pf_k5_t6_c4500_a0.4` (`cap=0`) | 97.98% | 89.11% | **97.98%** | 97.98% | 0.9341 | 0.9460 | 354.86 / 585.22 | `3.99` / `3,875` | `78.54%` (`1.95`) |
| | `pf_k5_t6_c4500_a0.4_cap2` | 97.98% | 89.11% | **97.98%** | 97.98% | 0.9341 | 0.9460 | 356.45 / 591.76 | `4.47` / `3,933` | `79.83%` (`1.53`) |
| | **`pf_k8_t6_c4500_a0.4_cap2`** | **98.79%** | **89.52%** | **97.98%** | 97.98% | **0.9362** | **0.9475** | 413.06 / 692.22 | `4.88` / `4,034` | `65.38%` (`1.16`) |
| **`gptluna_v3`** (`196` câu) | `stage1_hybrid_pool` | — | 56.12% | 84.69% | **90.31%** | 0.6808 | 0.7352 | 109.86 / 124.46 | `10.00` / `10,803` | — |
| | `pf_k5_t6_c4500_a0.4` (`cap=0`) | 84.69% | **62.76%** | 83.16% | 83.16% | 0.7194 | 0.7483 | 438.09 / 675.88 | `3.99` / `4,000` | `86.24%` (`1.85`) |
| | `pf_k5_t6_c4500_a0.4_cap2` | 84.69% | **62.76%** | 83.67% | 83.67% | 0.7204 | 0.7502 | 441.84 / 676.67 | `4.34` / `4,072` | `89.42%` (`1.76`) |
| | **`pf_k8_t6_c4500_a0.4_cap2`** | **88.27%** | **62.76%** | **85.20%** | 85.20% | **0.7251** | **0.7576** | 525.27 / 798.70 | `4.67` / `4,114` | `72.49%` (`1.35`) |
| **`geminiflashlite_v3`** (`139` câu) | `stage1_hybrid_pool` | — | 54.68% | **76.98%** | **82.01%** | 0.6340 | 0.6790 | 108.53 / 131.78 | `10.00` / `11,028` | — |
| | `pf_k5_t6_c4500_a0.4` (`cap=0`) | 76.98% | **63.31%** | 74.82% | 74.82% | 0.6823 | 0.6991 | 421.23 / 669.87 | `4.14` / `3,857` | `78.57%` (`1.65`) |
| | `pf_k5_t6_c4500_a0.4_cap2` | 76.98% | **63.31%** | 74.82% | 74.82% | 0.6823 | 0.6991 | 427.17 / 670.89 | `4.35` / `3,938` | `81.75%` (`1.74`) |
| | **`pf_k8_t6_c4500_a0.4_cap2`** | **81.29%** | **63.31%** | **76.98%** | 77.70% | **0.6936** | **0.7148** | 505.80 / 829.89 | `4.72` / `3,949` | `64.12%` (`1.12`) |

### 10.3 Đối chiếu triển khai thật với Neo4j + Qdrant trên CPU (`post_flat_neo4j_local_zalo.json`)
- **Mục đích:** Xác minh tính tương đồng chất lượng giữa `--offline-kg` (Colab) với **Neo4j thật** và đo thời gian truy vấn đồ thị thực tế (`zalo_blds_scope`, `65` câu, `seed_top_k = 5`, `cap = 0`, máy local CPU `12` cores, `reranker_backend = local`, `float32`, `batch_size = 8`).
- **Kết quả:**
  - **Chất lượng khớp hoàn toàn 100%** với bản `--offline-kg` trên Colab: `Hit@1 = 72.31%`, `Hit@5 = 86.15%`, `MRR@10 = 0.7897`, `Out Arts = 4.66`, `Out Chars = 3,730`, `Rel Survival = 84.91%` (`Avg Out Rel = 1.09`).
  - **Phân rã độ trễ thực tế (Med / P95):**
    - `stage1_hybrid_pool` (Qdrant local CPU): `832.25 ms` / `1050.21 ms` (`wall = 55.99 s`).
    - `pf_k5_t6_c4500_a0.4` (Neo4j + Rerank local CPU): **Tổng `6,194.76 ms` / `15,207.39 ms`** (`wall = 458.99 s`), gồm `S1 = 832.25 ms`, **`Graph+Flat (Neo4j thật) = 140.79 ms`**, `Rerank CPU (float32) = 5,244.32 ms`.
  - **Nhận xét:** Chi phí duyệt **Neo4j thật** (cây phân cấp + hop-1 + hop-2) chỉ tốn trung vị **`140.79 ms`**, không phải điểm nghẽn; điểm nghẽn tốc độ trên máy không GPU nằm ở bước chạy Cross-Encoder trên CPU (`~5.24 s`), do đó khi chạy local không GPU cần đẩy Reranker sang `gradio_api` (GPU Space) hoặc tắt Reranker.

---

## 11. Thực Nghiệm 11 — Đánh Giá End-to-End từ Retrieval sang LLM Trả Lời Cuối (`2026-12-22`)
- **Mục tiêu:** Đo tác động thực tế của việc nén ngữ cảnh từ luồng `stage1_old` (bung full Điều cha + hậu duệ + quan hệ) sang luồng `post_flat_v2` (`retrieval_top_k = 5`, `post_flat_top_k = 6`, `max_total_chars = 4500`, `max_items_per_article = 2`) lên chất lượng câu trả lời và tốc độ của `Qwen3-4B-Instruct-2507-Legal-Multitask-V3-gguf`.
- **Môi trường & Script:** `backend/scripts/benchmark_rag_e2e_ab.py` + `llama-server` CUDA trên GPU `Tesla T4` (`ctx_size = 12288`, `mode = content`, `--offline-kg`, `--local-qdrant`).
- **Artifact kết quả:** [rag_e2e_ab_testcases_100.json](file:///d:/%C4%90%E1%BB%93%20%C3%A1n%20tn/legal-ai-datn/backend/experiments/eval/rag_e2e_ab_testcases_100.json) (`100` câu tình huống `meta + claude`) và [rag_e2e_ab_real_278.json](file:///d:/%C4%90%E1%BB%93%20%C3%A1n%20tn/legal-ai-datn/backend/experiments/eval/rag_e2e_ab_real_278.json) (`278` câu hỏi thật người dân từ `final_legal_qa_civil_family.jsonl`: `140` VnExpress, `130` LuatVietnam, `8` VKSNDTC).

### 11.1 Kết quả tổng hợp (Tách riêng toàn bộ mẫu vs tập giao không lỗi tràn context)

| Tập dữ liệu (Số câu) | Góc nhìn | Cấu hình | Thành công | Ret Hit (%) | Cite Gold (%) | Mention Gold (%) | Token-F1 / ROUGE-L | Context Chars (Arts) | Prompt Tokens TB | Med `Ret / LLM / E2E` (ms) | Speed (`tok/s`) |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`testcases_100`** (`100` câu) | **Toàn bộ (`100` câu)** *(crash = 0)* | `stage1_old` | `82/100` (`18` crash) | — | — | 63.00% | 0.1781 / 0.1430 | 15,361 (`5.0`) | 6,755 | `1101 / 10887 / 11877` | 29.55 |
| | | **`post_flat_v2`** | **`100/100` (`0` lỗi)** | — | — | **77.00%** | **0.1924 / 0.1552** | **4,005** (`4.67`) | **2,401** (`-64.45%`) | **`299 / 7783 / 8140`** (`1.46x`) | **45.81** |
| | Tập giao (`82` câu) | `stage1_old` | `82/82` | — | — | 76.83% | **0.2171 / 0.1744** | — | 6,755 | `10.91s` LLM | — |
| | | `post_flat_v2` | `82/82` | — | — | **78.05%** | 0.1921 / 0.1580 | — | **2,389** | **`7.89s` LLM** | — |
| **`real_qa`** (`278` câu) | **Toàn bộ (`278` câu)** *(crash = 0)* | `stage1_old` | `221/278` (`57` crash) | 57.91% | 50.36% | 52.16% | 0.3775 / 0.2466 | 12,846 (`5.0`) | 6,043 | `1252 / 12201 / 13653` | 35.02 |
| | | **`post_flat_v2`** | **`278/278` (`0` lỗi)** | **66.55%** | **59.71%** | **63.31%** | **0.4826 / 0.3126** | **4,082** (`4.3`) | **2,609** (`-56.83%`) | **`468 / 8854 / 9493`** (`1.44x`) | **46.45** |
| | Tập giao (`221` câu) | `stage1_old` | `221/221` | **72.85%** | **63.35%** | **65.61%** | 0.4748 / 0.3102 | — | 6,043 | `12.20s` LLM | — |
| | | `post_flat_v2` | `221/221` | 66.97% | 61.09% | 62.90% | **0.4864 / 0.3181** | — | **2,581** | **`9.01s` LLM** | — |

### 11.2 Nhận xét từ Thực nghiệm 11
1. **`post_flat_v2` loại bỏ hoàn toàn lỗi tràn ngữ cảnh trên Qwen3-4B:** Ngay cả khi tăng cửa sổ `llama-server` lên `12,288` tokens, `stage1_old` vẫn bị HTTP 400 tràn context trên **`18/100` (`18%`)** câu tình huống và **`57/278` (`20.5%`)** câu hỏi thật (vì một số Điều + hậu duệ + quan hệ lên tới `30,926` ký tự / `14,000–15,500+` tokens). Trong khi đó `post_flat_v2` đạt **`100%` thành công** trên cả `378` câu (`max <= 2,731` prompt tokens).
2. **Giảm `56.8% – 64.5%` Prompt Tokens và tăng tốc `1.44x – 1.46x` toàn tuyến:** Retrieval nhanh hơn `2.68x – 3.67x`, tốc độ sinh token của Qwen3-4B tăng từ `29.5–35.0 tok/s` lên `45.8–46.5 tok/s`.
3. **Chất lượng trả lời cuối vượt trội khi tính đủ toàn bộ tập:** Tính trên đủ mẫu, `post_flat_v2` tăng tỷ lệ nêu đúng Điều luật chuẩn thêm **`+14.00%`** trên `testcases_100` (`77.00%` vs `63.00%`) và **`+11.15%`** trên `real_qa` (`63.31%` vs `52.16%`), trích `[citation_id]` đúng Điều chuẩn **`+9.35%`** (`59.71%` vs `50.36%`), đồng thời `Token-F1` và `ROUGE-L` đều cao hơn `stage1_old` (ngay cả trên `221` câu giao không lỗi của `real_qa`).
4. **Lý do `ret_hit` trên `real_qa` (`66.55%`) thấp hơn `qa_civil_family_test` (`78.28%`):** Tập `278` câu thô trong `final_legal_qa_civil_family.jsonl` có độ dài câu hỏi trung bình tới **`771.5` ký tự** (`112/278` câu chứa `"Xin hỏi LuatVietnam..."` kèm nhiều tình tiết phụ gây nhiễu) và **`191/278` câu (`68.7%`)** gắn `2–7` Điều luật phức tạp. Trên `221` câu không crash, `stage1_old` giữ nguyên đủ `5.0` Điều (`12,846` chars) nên `ret_hit` đạt `72.85%`, còn `post_flat_v2` giữ `4.3` Điều (`4,082` chars) nên đạt `66.97%` — đây là phần đánh đổi nhỏ để bảo đảm `0%` crash và gọn nhẹ cho LLM `4B`.

### 11.3 Đối chiếu 3 tầng trên `testcases_100` (`100` câu): Không Retrieval vs `stage1_old` vs `post_flat_v2`
- **Artifact đối chứng:** [rag_no_retrieval_testcases_100.json](file:///d:/%C4%90%E1%BB%93%20%C3%A1n%20tn/legal-ai-datn/backend/experiments/eval/rag_no_retrieval_testcases_100.json) (gọi thẳng `Qwen3-4B` cùng tham số `temperature = 0.2`, `top_p = 0.9`, `max_tokens = 1024`, không kèm ngữ cảnh luật).

| Phương án | Thành công | Nêu đúng Điều luật (`Mention Gold`) | Bịa sai số Điều luật | Có trích dẫn `[id]` hợp lệ | Prompt Tokens TB | LLM Med (ms) | Ghi chú |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`no_retrieval` (LLM thuần)** | `100/100` | **`8.00%`** | **`92 / 100` (`92%`)** | `0.00%` | `83.7` | `2,361.62` | `100%` câu tự nêu `"Theo Điều X..."` nhưng **92% bịa sai Điều & nội dung luật** (vd: hỏi kết hôn lại bịa *"Điều 1: đủ 18 tuổi"*). |
| **`stage1_old` (Retrieval cũ)** | `82/100` (`18` crash) | `63.00%` *(76.83% trên 82 câu sống)* | — | `82.00%` | `6,755` | `10,887.44` | Có luật nhưng quá dài (`15,361` chars), **18% câu bị crash** tràn `12,288` tokens. |
| **`post_flat_v2` (Retrieval mới)** | **`100/100`** | **`77.00%`** *(+69.00% vs `no_retrieval`)* | — | **`100.00%`** | **`2,401`** | **`7,783.40`** | **Không lỗi tràn context**, nêu đúng Điều luật tăng **~9.6x** so với không Retrieval và vượt hẳn Retrieval cũ. |

### 11.4 Đối chiếu 3 tầng trên `real_qa` (`278` câu hỏi thật người dân): Không Retrieval vs `stage1_old` vs `post_flat_v2`
- **Artifact đối chứng:** [rag_no_retrieval_real_278.json](file:///d:/%C4%90%E1%BB%93%20%C3%A1n%20tn/legal-ai-datn/backend/experiments/eval/rag_no_retrieval_real_278.json) đối chiếu cùng tập `278` câu hỏi thật (`final_legal_qa_civil_family.jsonl`: `140` VnExpress, `130` LuatVietnam, `8` VKSNDTC) với [rag_e2e_ab_real_278.json](file:///d:/%C4%90%E1%BB%93%20%C3%A1n%20tn/legal-ai-datn/backend/experiments/eval/rag_e2e_ab_real_278.json).

| Phương án | Thành công | Nêu đúng Điều luật (`Mention Gold`) | Bịa sai số Điều luật | `Token-F1` / `ROUGE-L` | Có trích dẫn `[id]` hợp lệ | Prompt Tokens TB | LLM Med (ms) | Ghi chú |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`no_retrieval` (LLM thuần)** | `278/278` | **`16.19%`** (`45/278`) | **`233 / 278` (`83.81%`)** | `0.3389 / 0.1958` | `0.00%` (`0/278`) | `272.3` | `3,504.92` | `278/278` câu tự viện dẫn `"Điều ..."` nhưng **`83.81%` bịa sai Điều** (vd: hỏi vay vàng lại bịa *"Điều 448 BLDS 2015"*). |
| **`stage1_old` (Retrieval cũ)** | `221/278` (`57` crash) | `52.16%` *(65.61% trên 221 câu sống)* | — | `0.3775 / 0.2466` *(0.4748 / 0.3102 trên 221 câu)* | `99.10%` *(trên 221 câu sống)* | `6,043.5` | `12,200.92` | Đọc ngữ cảnh dài (`12,846` chars), **`20.5%` câu bị crash** tràn `12,288` tokens. |
| **`post_flat_v2` (Retrieval mới)** | **`278/278`** | **`63.31%`** *(+47.12% vs `no_retrieval`)* | — | **`0.4826 / 0.3126`** | **`100.00%`** | **`2,609.1`** | **`8,853.60`** | **`0%` lỗi tràn context**, nêu đúng Điều luật gấp **~3.9x** so với không Retrieval, tăng mạnh cả `Token-F1` (`+0.1437`) và `ROUGE-L` (`+0.1168`). |

---

## 12. Thực Nghiệm 12 — Bổ Sung Ablation Embedding trên Toàn Bộ `1,045` Điều Luật (`2026-12-22`)
- **Mục tiêu:** Thay thế giới hạn cỡ mẫu nhỏ của Thực nghiệm 1 (`25` câu, `912` điều) bằng phép đo trực tiếp trên đủ **`1,045` Article nodes** (`nodes.json`, đã có Luật HNGĐ 2014) với cả 2 tập chuẩn (`zalo_blds_scope` `65` câu + `qa_civil_family_test` `244` câu) và 3 tập tình huống LLM (`gptluna_v2` `248`, `gptluna_v3` `196`, `geminiflashlite_v3` `139`).
- **Artifact & Cấu hình đo:** [embedding_ablation_1045_v2.json](file:///d:/%C4%90%E1%BB%93%20%C3%A1n%20tn/legal-ai-datn/backend/experiments/embedding/embedding_ablation_1045_v2.json) — GPU `Tesla T4`, đo cosine trực tiếp trên vector `1024-d` chuẩn hóa L2 từ `NodeEmbedder` (`max_seq_length = 2048`) cho 3 mô hình hỗ trợ ngữ cảnh dài: `darklethelong/vnlegal-lal`, `BAAI/bge-m3`, và `AITeamVN/Vietnamese_Embedding` (cả `plain` và `enriched`).

| Tập dữ liệu (Số câu) | Model Embedding | Dạng Văn bản | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | Hit@30 (%) | MRR@10 | NDCG@10 | Med Latency (ms) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`zalo_blds_scope`** (`65`) | `darklethelong/vnlegal-lal` | `plain` | 66.15% | **90.77%** | **93.85%** | **95.38%** | 0.7721 | 0.7887 | 56.9 ms |
| | **`darklethelong/vnlegal-lal`** | **`enriched`** | **67.69%** | **90.77%** | **93.85%** | **95.38%** | **0.7797** | **0.7950** | 56.8 ms |
| | `BAAI/bge-m3` | `plain` | 50.77% | 78.46% | 86.15% | 93.85% | 0.6399 | 0.6740 | 29.5 ms |
| | `BAAI/bge-m3` | `enriched` | 52.31% | 78.46% | 86.15% | 92.31% | 0.6244 | 0.6578 | 29.6 ms |
| | `AITeamVN/Vietnamese_Embedding` | `plain` | 58.46% | 87.69% | 87.69% | 93.85% | 0.7010 | 0.7170 | 32.2 ms |
| | `AITeamVN/Vietnamese_Embedding` | `enriched` | 55.38% | 87.69% | 92.31% | **95.38%** | 0.7026 | 0.7304 | 30.2 ms |
| **`qa_civil_family_test`** (`244`) | `darklethelong/vnlegal-lal` | `plain` | 49.18% | **78.69%** | 85.25% | 92.62% | 0.6137 | 0.6657 | 57.2 ms |
| | **`darklethelong/vnlegal-lal`** | **`enriched`** | **51.23%** | 77.46% | **87.30%** | **93.44%** | **0.6313** | **0.6826** | 57.8 ms |
| | `BAAI/bge-m3` | `plain` | 40.98% | 72.13% | 78.28% | 91.39% | 0.5407 | 0.5944 | 30.5 ms |
| | `BAAI/bge-m3` | `enriched` | 43.85% | 70.49% | 80.74% | 91.80% | 0.5568 | 0.6109 | 30.9 ms |
| | `AITeamVN/Vietnamese_Embedding` | `plain` | 46.31% | 72.95% | 81.97% | 90.16% | 0.5882 | 0.6365 | 32.2 ms |
| | `AITeamVN/Vietnamese_Embedding` | `enriched` | 47.54% | 75.82% | 81.97% | 92.21% | 0.5974 | 0.6464 | 30.3 ms |
| **`gptluna_v2`** (`248`) | `darklethelong/vnlegal-lal` | `plain` | 78.23% | 97.18% | 97.98% | 99.60% | 0.8602 | 0.8902 | 57.7 ms |
| | `darklethelong/vnlegal-lal` | `enriched` | 78.63% | 97.58% | 97.98% | **100.00%** | 0.8700 | 0.8979 | 57.1 ms |
| | `BAAI/bge-m3` | `plain` | 77.82% | 96.37% | 97.58% | 99.60% | 0.8543 | 0.8846 | 30.4 ms |
| | `BAAI/bge-m3` | `enriched` | 76.61% | 97.18% | 98.79% | 99.60% | 0.8549 | 0.8882 | 31.0 ms |
| | `AITeamVN/Vietnamese_Embedding` | `plain` | 79.44% | 96.77% | 98.79% | **100.00%** | 0.8716 | 0.9006 | 31.5 ms |
| | `AITeamVN/Vietnamese_Embedding` | `enriched` | **80.65%** | **97.98%** | **99.19%** | **100.00%** | **0.8798** | **0.9079** | 32.0 ms |
| **`gptluna_v3`** (`196`) | `darklethelong/vnlegal-lal` | `plain` | 51.02% | 76.02% | 84.18% | 93.88% | 0.6166 | 0.6707 | 58.9 ms |
| | `darklethelong/vnlegal-lal` | `enriched` | 44.90% | **78.06%** | **84.69%** | **94.90%** | 0.5804 | 0.6452 | 58.9 ms |
| | `BAAI/bge-m3` | `plain` | 42.35% | 65.31% | 76.53% | 84.18% | 0.5283 | 0.5847 | 32.9 ms |
| | `BAAI/bge-m3` | `enriched` | 41.84% | 64.80% | 77.04% | 84.69% | 0.5253 | 0.5835 | 32.9 ms |
| | `AITeamVN/Vietnamese_Embedding` | `plain` | **54.08%** | 75.00% | 83.16% | 89.80% | **0.6307** | **0.6788** | 32.9 ms |
| | `AITeamVN/Vietnamese_Embedding` | `enriched` | 43.88% | 72.45% | 81.63% | 89.29% | 0.5681 | 0.6283 | 32.3 ms |
| **`geminiflashlite_v3`** (`139`) | `darklethelong/vnlegal-lal` | `plain` | 49.64% | **79.14%** | **84.17%** | **89.93%** | 0.6134 | **0.6692** | 58.5 ms |
| | `darklethelong/vnlegal-lal` | `enriched` | 49.64% | 74.82% | 80.58% | 88.49% | 0.6006 | 0.6505 | 57.3 ms |
| | `BAAI/bge-m3` | `plain` | 49.64% | 70.50% | 80.58% | 87.05% | 0.5818 | 0.6349 | 32.9 ms |
| | `BAAI/bge-m3` | `enriched` | **54.68%** | 71.94% | 78.42% | 87.77% | **0.6188** | 0.6581 | 31.9 ms |
| | `AITeamVN/Vietnamese_Embedding` | `plain` | 48.20% | 74.82% | 81.29% | 88.49% | 0.6013 | 0.6530 | 31.6 ms |
| | `AITeamVN/Vietnamese_Embedding` | `enriched` | 48.20% | 72.66% | 81.29% | 89.21% | 0.5931 | 0.6460 | 34.4 ms |

- **Kết luận bổ sung:**
  1. **`darklethelong/vnlegal-lal (enriched)` là cấu hình tối ưu nhất cho hệ thống:** Thắng áp đảo trên cả 2 tập chuẩn người thật (`zalo_blds_scope`: `MRR = 0.7797`, `Hit@1 = 67.69%`; `qa_civil_family_test`: `MRR = 0.6313`, `Hit@1 = 51.23%`) và giữ **trần `Hit@30` cao nhất (`93.44% – 100.00%`)** để nuôi hạt giống cho bước `Hybrid + Graph + post_flat` phía sau.
  2. **So sánh `enriched` vs `plain`:** Trên 2 tập chuẩn người thật và `gptluna_v2`, `enriched` giúp `vnlegal-lal` tăng `Hit@1`, `Hit@10` và `Hit@30`; trên 2 tập tình huống sinh mới (`gptluna_v3`, `geminiflashlite_v3`), `plain` giữ `Hit@1` nhỉnh hơn nhưng `enriched` vẫn giữ trần `Hit@30 = 94.90%` trên `gptluna_v3` (cao hơn các model đối chứng `+5.1%` đến `+10.2%`). Độ trễ encode query trên T4 (`~57 ms`) hoàn toàn phù hợp để giữ nguyên làm mặc định.

---

## 13. Kết Luận Chung & Hướng Áp Dụng
1. **Không gộp các bộ dữ liệu khác nhau:** `zalo_blds_scope.json` (`65` câu, câu hỏi thiên về văn phong luật), `qa_civil_family_scope.json` (`348` câu, câu hỏi đời thường của người dùng) và `3` bộ tình huống sinh thêm (`gptluna_v2`, `gptluna_v3`, `geminiflashlite_v3`) được báo cáo tách riêng để đánh giá đúng bản chất từng nguồn.
2. **Stage 1 dùng `Weighted RRF (70/30)`:** Trên `Val`, tỷ lệ `70/30` nâng trần `Hit@30` từ `85.58%` lên `88.46%`; trên `Test`, `hybrid_pool` giữ trần `Hit@30 = 94.67%` và `Hit@10 = 87.70%` (tốt hơn bản `50/50` là `84.84%`). Trọng số `0.70 / 0.30` được chọn làm mặc định cho `HybridSearcher`.
3. **Stage 2 / `post_flat` dùng `BAAI/bge-reranker-v2-m3` (`max_length = 2304`) + trộn điểm `minmax (alpha = 0.4)` + cắt budget 2 tầng + `per_article_cap = 2`:**
   - Sau khi sửa thứ tự giữ Điều trúng trực tiếp trước node quan hệ và bật `max_items_per_article = 2` trong đúng budget `4,500` ký tự:
     - Trên `qa_civil_family_test`, `pf_k5_cap2` tăng `Hit@5` lên **`78.28%`** (`+4.10%` so với bản v1 cũ `74.18%`, `+14.75%` Bootstrap CI so với `k=2`) mà đầu ra vẫn gọn **`4,011` ký tự**; còn `pf_k8_cap2` đạt **`Hit@5 = 81.15%`, `MRR@10 = 0.6587`** (ngang `stage1_hybrid_rerank` nhưng nhẹ hơn `60%` và nhanh hơn gần `3x`).
     - Tỷ lệ giữ được node quan hệ Graph (`rel_surv`) đạt mức cao ở `k=5` (**`84.91%`** trên `zalo`, **`84.44%`** trên `qa_test`, **`79.83%–89.42%`** trên 3 bộ LLM) trước khi giảm về `46.55%–72.49%` ở `k=8` do nhường chỗ cho 5 Điều chính.
   - **Khuyến nghị triển khai chính thức:**
     - Giữ `retrieval_top_k = 5` (điểm cân bằng tối ưu giữa `Hit@1`, giữ `~80–89%` node quan hệ Graph và tốc độ) hoặc tăng `8` nếu ưu tiên `Hit@5/MRR` tối đa trên câu hỏi dài/khó; nên bật `post_flat_max_items_per_article = 2` vì thắng có ý nghĩa thống kê mà không làm tăng gánh nặng prompt cho LLM `4B`.
     - Khi chạy server có GPU dùng `reranker_backend = "local"`; khi chạy máy local chỉ có CPU dùng `gradio_api` (tránh rerank CPU mất `~5.24 s`), hoặc dùng thẳng `Weighted RRF 70/30` (`~0.83 s` trên CPU).
4. **Embedding & Tác động End-to-End lên LLM `Qwen3-4B`:**
   - Giữ **`darklethelong/vnlegal-lal` (`enriched`)** làm embedding mặc định (dẫn đầu cả 2 bộ câu hỏi thật và trần `Hit@30` trên `1,045` điều luật).
   - Ở đầu ra cuối trên `Qwen3-4B`, luồng `post_flat_v2` nâng tỷ lệ nêu đúng Điều chuẩn từ **`8.00%` $\rightarrow$ `77.00%`** trên `testcases_100` (gấp **~9.6x**, triệt tiêu `92%` bịa sai Điều của `no_retrieval`) và từ **`16.19%` $\rightarrow$ `63.31%`** trên `real_qa` `278` câu (gấp **~3.9x**, giảm bịa sai Điều từ `83.81%`), đồng thời loại bỏ hoàn toàn `18%–20.5%` lỗi tràn context của `stage1_old` và tăng tốc toàn tuyến **`1.44x–1.46x`**.
