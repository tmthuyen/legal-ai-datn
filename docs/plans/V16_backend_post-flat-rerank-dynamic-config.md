# V16 — Post-Flat Rerank (`BAAI/bge-reranker-v2-m3`) & Dynamic `ConfigData`

> **Trạng thái**: Hoàn thành cài đặt tầng Retrieval + test đối chứng A/B. Chờ nối `reranked_laws` vào `RAGUtil.format_relevant_laws`.
>
> **Ngày cập nhật**: 2026-12-11.
>
> **Module liên quan**: `backend/src/retrieval/retrieval_util.py`, `backend/src/retrieval/retrieval_service.py`, `backend/src/retrieval/reranker.py`, `backend/src/retrieval/hybrid.py`, `backend/src/common/container.py`, `backend/src/api/server.py`, `backend/src/api/api_schemas.py`, `backend/src/api/routes/retrieval.py`, `backend/scripts/test_post_flat_rerank.py`.

---

## 1. Bối cảnh & vấn đề cần giải quyết

Sau khi bổ sung bước quét Graph mở rộng (`relationships`) và trải phẳng các node con cháu (`descendants`, `flattened_with_descendants`), luồng RAG gặp 3 vấn đề thực tế:

1. **Lặp nội dung & phình context:** `RAGUtil.format_relevant_laws` đưa đồng thời cả `full_text` của Điều cha lẫn toàn bộ các `Clause` / `Point` con (vốn đã nằm trong Điều cha) vào `LEGAL_CONTEXT`. Với `top_k=5`, danh sách có thể phình lên `51` mục (~`16.425` ký tự / ~`6.800` tokens), làm `llama-server` trên CPU mất ~2–2,5 phút chỉ để đọc prompt.
2. **Mất ngữ cảnh điều kiện nếu flat rời:** Một số Điều luật có câu dẫn dạng *"tuân theo tất cả các điều kiện sau"* hoặc *"một trong các trường hợp"*. Nếu tách rời từng `Point` đứng riêng và cắt theo điểm rerank, các điều kiện đi kèm dễ bị rớt.
3. **Cấu hình động chưa đi vào Hybrid/Reranker:** `config/config.json` và API `/api/v1/ai/config` (`ConfigData`) đã có các tham số Hybrid/Reranker, nhưng `HybridSearcher` và `CrossEncoderReranker` vẫn đang đọc giá trị tĩnh từ `.env` lúc khởi động.

---

## 2. Kiến trúc luồng xử lý mới

```text
Query
  → Stage 1: Hybrid Search Weighted RRF (70/30, cấp Article, dùng config_data)
  → Graph Traverse: mở rộng CONTAINS (Khoản/Điểm) + REFERENCES/IMPLEMENTS...
  → Chuẩn hóa ứng viên sau flat từ `descendants` (strategy="smart")
      ├─ Điều ngắn (<= 1.800 ký tự): giữ nguyên 1 khối cả Điều (không tách nhỏ)
      ├─ Điều dài (> 1.800 ký tự): bỏ Điều cha, gom từng Khoản + toàn bộ Điểm con + tiêu đề Điều cha
      └─ Quan hệ ngoài CONTAINS có nội dung: đưa vào tập ứng viên
  → Post-Flat Rerank: BAAI/bge-reranker-v2-m3 (fusion từ ConfigData: minmax, alpha=0.4)
  → Cắt theo `post_flat_top_k` và ngân sách `max_total_chars`
  → Trả về `reranked_laws`
```

Khi bật `post_flat_rerank=True`, Stage 1 tắt rerank cấp Điều (`use_reranker=False`) để tránh chạy Cross-Encoder 2 lần trên cùng một truy vấn.

---

## 3. Chi tiết thay đổi trong codebase

1. **`backend/src/retrieval/retrieval_util.py`**
   - Thêm `build_smart_rerank_candidates(...)`: gom ứng viên sạch từ `descendants` (giữ nguyên Điều ngắn `<= 1800` ký tự, tách Khoản kèm Điểm con cho Điều dài, bổ sung cạnh pháp lý ngoài `CONTAINS`).
   - Thêm `prepare_raw_flattened_candidates(...)`: chuẩn hóa từ `flattened_with_descendants` kèm thừa kế `score`/`rank` Stage 1 để đối chứng.
   - Thêm `prepare_post_flat_candidates(..., mode="smart" | "raw")` và `rerank_post_flat_candidates(...)`: chấm điểm qua `CrossEncoderReranker` và áp giới hạn `max_total_chars` (luôn giữ ít nhất phần tử Top-1).
   - Sửa lỗi gán `parent_id` từ `related_node.get("node_id")` sang `related_node.get("parent_id")` trong `format_relevant_laws`.

2. **`backend/src/retrieval/reranker.py`**
   - Cập nhật `_format_candidate_passage` hỗ trợ fallback sang trường `content` (bên cạnh `full_text`, `text`).
   - Cho phép truyền `batch_size`, `max_length`, `fusion_mode`, `fusion_alpha` trực tiếp vào `score_pairs` / `rerank` theo từng request.

3. **`backend/src/retrieval/retrieval_service.py`**
   - Thêm `_resolve_reranker(config_data)` hỗ trợ nạp động `CrossEncoderReranker` theo `ConfigData` (không phụ thuộc cờ tĩnh trong `.env`).
   - Thêm `rerank_post_flat(...)` và mở rộng `retrieve_hybrid_and_graph(...)` với các tham số:
     - `config_data: Optional[Any] = None`
     - `post_flat_rerank: bool = False` (mặc định `False` để giữ tương thích ngược với caller cũ)
     - `post_flat_strategy: str = "smart"`
     - `post_flat_top_k: Optional[int] = None`
     - `max_total_chars: Optional[int] = None`

4. **Đồng bộ `ConfigData` & API schema**
   - `backend/src/api/server.py`: nạp `config/config.json` thành `ConfigData` trước khi gọi `build_services(settings, config_data=...)`.
   - `backend/src/common/container.py`: ưu tiên tham số Hybrid/Reranker từ `config_data` nếu có.
   - `backend/src/retrieval/hybrid.py`: bổ sung tham số override (`rrf_k`, `weight_semantic`, `weight_bm25`, `reranker_*`, `fusion_*`) cho `HybridSearcher.search(...)`.
   - `backend/src/api/routes/retrieval.py`: truyền `config_data` vào `retrieve_hybrid_and_graph`.
   - `backend/src/api/api_schemas.py`: bổ sung `flattened_with_descendants` và `reranked_laws` vào `HybridGraphResult`.

---

## 4. Kết quả đối chứng A/B (`BAAI/bge-reranker-v2-m3`, CPU)

Chạy bằng `backend/scripts/test_post_flat_rerank.py` (log chi tiết tại `backend/logs/post_flat_rerank_ab_test.json`) với `seed_top_k=5`, `post_top_k=6`, `minmax alpha=0.4`, `max_total_chars=4500` cho nhánh `smart`:

| Câu hỏi | Baseline (`format_relevant_laws`) | Raw (`flattened_with_descendants` + BGE) | Smart (`descendants` gom sạch + BGE) |
| :--- | :--- | :--- | :--- |
| **Q1** (Điều kiện kết hôn — Điều 8) | `51` mục / `16.425` chars (`3/3` ý) | `51 → 6` mục / `795` chars (`23.3s`, `3/3` ý) — cả 6 slot trùng lặp từ `D8` | `31 → 6` mục / `1.879` chars (`14.4s`, `3/3` ý) |
| **Q2** (14 tuổi gây thiệt hại — Điều 586) | `31` mục / `18.446` chars (`2/2` ý) | `29 → 6` mục / `3.286` chars (`20.1s`, `2/2` ý) — lặp `D586` 4 slot | `8 → 4` mục / `4.229` chars (`8.6s`, `2/2` ý) — đủ `D586, D599, D584, NQ_02_2022_D2_K3` |
| **Q3** (Giao dịch dân sự có hiệu lực — Điều 117) | `25` mục / `6.706` chars (`3/3` ý) | `25 → 6` mục / `2.053` chars (`7.4s`, `3/3` ý) — lặp `D117` 4 slot | `8 → 6` mục / `3.854` chars (`5.1s`, `3/3` ý) — 6 Điều khác nhau |
| **Q4** (Kết hôn cận huyết — Điều 5) | `40` mục / `13.802` chars (`1/1` ý) | `38 → 6` mục / `6.863` chars (`26.3s`, `1/1` ý) — 6/6 slot bị `D3` chiếm, thiếu `D5` | `32 → 6` mục / `2.033` chars (`7.6s`, `0/1` ý — thiếu `D5` và `D3_K16`) |
| **Q5** (Giải thích kết hôn giả tạo, tảo hôn — Điều 3) | `53` mục / `16.705` chars (`2/2` ý) | `53 → 6` mục / `7.875` chars (`23.6s`, `2/2` ý) — lặp cả `D3` và `D3_K*` | `30 → 6` mục / `2.931` chars (`9.4s`, `2/2` ý) — lấy đúng `D3_K11`, `D3_K8` |
| **Q6** (Chấm dứt nghĩa vụ — Điều 372) | `21` mục / `3.779` chars (`2/2` ý) | `21 → 6` mục / `1.210` chars (`4.0s`, `2/2` ý) — lặp 5 Khoản của `D372` | `12 → 6` mục / `2.508` chars (`3.2s`, `2/2` ý) — giữ `D372` + các Điều liên quan |

**Nhận xét chính:**
- Nhánh `raw` (`flattened_with_descendants`) khiến Top-6 bị lặp chính một Điều cha và các Khoản/Điểm con của nó, đồng thời thời gian BGE trên CPU chậm hơn hơn gấp đôi (~`17.5s`/câu so với ~`8.0s`/câu ở `smart`).
- Nhánh `smart` loại bỏ trùng lặp, giữ nguyên điều kiện của các Điều ngắn và rút gọn được ~77–89% dung lượng context ở các câu dài.
- Lưu ý từ **Q4**: khi Stage 1 tắt rerank với `seed_top_k=5`, `LUAT_HNGD_2014_D5` nằm ngoài Top-5 nên không vào được bước sau; đồng thời một Điều 25 khoản (`D3`) có thể chiếm nhiều slot trong Top-6 nếu chưa giới hạn số Khoản tối đa theo từng Điều.

---

## 5. Contract đầu ra & hướng tích hợp vào `RAGUtil.format_relevant_laws`

### Cách gọi
```python
retrieval = self._retrieval_service.retrieve_hybrid_and_graph(
    query_text=input,
    top_k=config_data.retrieval_top_k,
    config_data=config_data,
    post_flat_rerank=True,
    post_flat_strategy="smart",
    post_flat_top_k=6,
    max_total_chars=4500,
)
```

### Cấu trúc `retrieval["reranked_laws"]`
Trả về `list[dict]` đã sắp xếp theo `rank` (`1..K`). Mỗi phần tử chứa đầy đủ các trường `RAGUtil` đang kiểm tra:
- `node_id`, `title`, `citation`, `content`, `full_text`, `document_id`, `document_name`, `parent_id`, `rank`, `labels`
- Metadata bổ sung: `score`, `rerank_logit`, `rerank_score`, `pre_rerank_rank`, `pre_rerank_score`, `source_article_id`, `granularity` (`"article"` | `"clause_with_points"` | `"relation"`).

### Bước tích hợp tiếp theo (trong `rag_service.py`)
1. Khi `retrieval.get("reranked_laws")` có dữ liệu, `RAGUtil.format_relevant_laws` chỉ cần đọc thẳng danh sách này để gán `citation_id` (`1..K`), **không chạy lại vòng lặp `extend(descendants)` từ `relationships`**.
2. Kiểm tra lại 2 lỗi nhỏ đang tồn tại trong `rag_service.py` / `task_registry.py`:
   - `rag_service.py` lọc `citations` trên `formatted_relevant_laws` thay vì `relevant_laws` (để `citations` trả về ở event `done` không bị rỗng).
   - `task_registry.py` (`LEGAL_FACT_EXTRACTION`): tăng `max_new_tokens` từ `512` lên `1536`–`2048` để tránh lỗi `LengthFinishReasonError` khi rule có nhiều predicate.
