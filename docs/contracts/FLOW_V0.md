# Luồng xử lý hiện tại

> Phạm vi: pipeline xử lý của mô hình ngôn ngữ luật.
> Không mô tả kiến trúc ứng dụng demo, frontend/backend API, crawl hay import dữ liệu.
> Tài liệu phân biệt rõ **luồng mục tiêu** và **phần đã có trong code**.

---

## 0. Input

**Input**

- `query_text`: câu hỏi hoặc tình huống pháp lý của người dùng.
- `top_k`: số lượng seed node cần lấy.
- `document_scope`: phạm vi văn bản, nếu có.

**Output**

- Query đã chuẩn hóa.
- Thông tin phiên/ngữ cảnh đi kèm, nếu có.

**Hiện trạng**

- Chưa có bước chuẩn hóa query dùng chung.
- Query được đưa trực tiếp vào `HybridSearcher.search`.

---

## 1. Truy xuất thông tin liên quan

**Input**

- `query_text`.
- `top_k`.

**Xử lý**

1. BM25 trên corpus Article.
2. Semantic search trên embedding Article.
3. Hybrid fusion bằng Reciprocal Rank Fusion (RRF).
4. Reranker trên top candidate.
5. Chọn top-k Article.

**Output**

- `retrieval_candidates`: Article kèm score/rank.
- `relevant_laws`: các Article được chọn.

**Hiện trạng**

- BM25: có trong `backend/src/retrieval/hybrid.py`.
- Semantic search: có trong `backend/src/retrieval/semantic.py`.
- RRF: có trong `backend/src/retrieval/hybrid.py`.
- Reranker: **chưa có**.
- `RetrievalService.retrieve_hybrid_and_graph` trả seed Article, chưa có bước rerank riêng.
- Chưa có bước chuẩn hóa query dùng chung.

---

## 2. Truy đồ thị và quan hệ

**Input**

- `relevant_laws` seed từ bước 1.

**Xử lý**

1. Lấy tổ tiên theo `CONTAINS`:
   - Part
   - Chapter
   - Section
   - SubSection
   - Article
2. Lấy hậu duệ theo `CONTAINS`:
   - Article
   - Clause
   - Point
3. Lấy quan hệ pháp lý ngoài `CONTAINS`:
   - `REFERENCES`: dẫn chiếu
   - `IMPLEMENTS`: thi hành/hướng dẫn
   - `INTERPRETED_BY`: giải thích
   - `AMENDS`: sửa đổi
   - `REPEALS`: bãi bỏ
   - `REPLACED_BY`: thay thế
   - `RELATED_TO`: liên quan
4. Gom `document_id` duy nhất.
5. Kiểm tra hiệu lực cấp văn bản:
   - còn hiệu lực
   - đã sửa đổi
   - đã bãi bỏ
   - đã thay thế
6. Phân loại quan hệ:
   - phân cấp
   - dẫn chiếu
   - ngoại lệ
   - bổ sung
   - thi hành

**Output**

- `relevant_laws`: Article/Clause/Point kèm `citation` và `relationships`.
- `relevant_documents`: văn bản gốc, metadata hiệu lực.
- `relation_groups`: hierarchy / reference / exception / supplement / enforcement.

**Hiện trạng**

- `GraphTraverse.build_relevant_laws` đã trả `relevant_laws` và `relevant_documents`.
- Đã có `CONTAINS` cha/con.
- Đã có quan hệ ngoài `CONTAINS` qua `GraphTraverse.traverse_legal_relations`.
- Chưa phân loại ngoại lệ/bổ sung/thi hành; hiện chỉ trả `relation_type`.
- Chưa check hiệu lực văn bản; mới trả Document, chưa có status/effective date.
- `relevant_laws` hiện là seed Article kèm quan hệ, chưa phải tập Article/Clause/Point đã được lọc theo hiệu lực.

---

## 3. Truy xuất rule liên quan

**Input**

- `relevant_laws`.
- `relevant_documents`.

**Xử lý**

1. Map `node_id` của `relevant_laws` tới rule có `source.node_ids` tương ứng.
2. Mở rộng theo `links` của rule:
   - `EXCEPTION_REFERENCE`
   - `PREREQUISITE_CONDITION`
   - `CONSEQUENCE_OF_VIOLATION`
   - `REQUIRES_STATUTORY_GROUND`
   - `RELATED_PROVISION`
3. Xếp hạng rule theo độ liên quan.
4. Dedup rule.

**Output**

- `relevant_rules`: danh sách rule gồm `id`, `when`, `then`, `unless`, `links`, `source`.

**Hiện trạng**

- Có 45 rule trong:
  - `backend/data/rules/blds_2015.json`
  - `backend/data/rules/hngd_2014.json`
- Có catalog:
  - `backend/data/rules/catalogs/predicates.json`
  - `backend/data/rules/catalogs/effects.json`
  - `backend/data/rules/catalogs/explanations.json`
- Có `backend/scripts/inspect_legal_rules.py` để đọc rule và graph context.
- Chưa có `RuleRetriever` runtime.
- Chưa nối bước lấy rule vào pipeline.

---

## 4. Trích xuất facts từ câu hỏi

**Input**

- `query_text`.
- `relevant_rules` để tham chiếu predicate, không ép fact theo một rule duy nhất.

**Xử lý**

1. Trích facts tổng quát từ câu hỏi theo schema cố định:
   - chủ thể
   - hành vi
   - đối tượng
   - điều kiện
   - thời gian
   - số lượng
   - quan hệ
2. Map facts tổng quát sang predicate của từng rule.
3. Phân loại:
   - `facts`: fact khớp predicate.
   - `missing_facts`: rule cần nhưng câu hỏi không có.
   - `extra_facts`: câu hỏi có nhưng rule không dùng.
   - `evidence`: đoạn text làm căn cứ.
4. Không bịa fact khi thiếu.
5. Không fail nếu câu hỏi có fact dư so với rule.

**Output**

```json
{
  "facts": {},
  "missing_facts": [],
  "extra_facts": {},
  "evidence": {}
}
```

**Hiện trạng**

- `backend/src/reasoning/fact_extractor.py` đã có prompt và validate predicate/type/enum.
- Hiện `FactExtractor` gắn chặt một rule: predicate ngoài rule bị reject.
- Chưa có bước trích facts tổng quát trước khi map rule.
- `model=None` nên chưa chạy thực tế.

---

## 5. Kiểm chứng rule, predicate và điều kiện

**Input**

- `relevant_rules`.
- `facts`.
- `missing_facts`.

**Xử lý**

1. Đánh giá `when` theo logic 3 giá trị:
   - `TRUE`
   - `FALSE`
   - `UNKNOWN`
2. Nếu `FALSE`:
   - `applicability_status = NOT_APPLICABLE`
3. Nếu `UNKNOWN`:
   - `applicability_status = INDETERMINATE`
   - trả `missing_facts`
4. Nếu `TRUE`, đánh giá `unless`:
   - `EXCEPTED`
   - `EXCEPTION_INDETERMINATE`
5. Nếu applicable, đánh giá `then`:
   - `REQUIRE`
   - `PROHIBIT`
   - `DERIVE`
   - `PERMIT`
   - `DENY_RECOGNITION`
6. Trả kết quả kiểm chứng.

**Output**

```json
{
  "rule_id": "BLDS_D117_K1_01",
  "applicability_status": "APPLICABLE",
  "compliance_status": "VIOLATED",
  "missing_facts": [],
  "derived_facts": {},
  "explanation": "..."
}
```

**Hiện trạng**

- `backend/src/reasoning/evaluator.py` đã implement K3:
  - `eval_atomic`
  - `eval_condition_k3`
  - `evaluate_rule`
- Đã xử lý `when`, `unless`, `then`.
- `backend/src/reasoning/validator.py` validate rule spec, không phải runtime verification.
- Chưa nối `evaluate_rule` vào pipeline/API.
- Chưa có module `condition_checker` riêng.

---

## 6. Mô hình lập luận

**Input**

- `query_text`.
- `facts` từ câu hỏi.
- `verification_results`.
- `relevant_laws`.
- `relevant_documents`.
- `relevant_rules`.

**Xử lý**

1. Kiểm tra rule nào applicable.
2. Nếu `UNKNOWN`/`INDETERMINATE`:
   - nêu fact còn thiếu
   - trả lời có điều kiện
   - không kết luận
3. Nếu `NOT_APPLICABLE`:
   - không dùng rule đó để kết luận.
4. Nếu applicable:
   - tổng hợp kết quả kiểm chứng
   - tổng hợp ngữ cảnh luật.
5. Sinh câu trả lời:
   - kết luận
   - giải thích
   - căn cứ pháp lý
   - trích dẫn đúng format.

**Output**

- Draft answer kèm citation markers.

**Hiện trạng**

- Chưa có generator/reasoning model cho bước này.
- `backend/src/models/legal_model.py` hiện chỉ đăng ký:
  - `LEGAL_QUERY_REFERENCE_HIERARCHY_EXTRACTION` (không dùng)
  - `LEGAL_FACT_EXTRACTION`
- Chưa có task `LEGAL_QUESTION_ANSWERING`.
- Chưa có prompt nhận `facts + verification + context`.
- `legal_model = None` trong composition root, nên LLM chưa được nạp.

---

## 7. Kết luận cuối cùng và trích dẫn

**Input**

- Draft answer.
- `relevant_laws`.
- `citation_id`.

**Xử lý**

1. Validate mọi marker `[1]`, `[2]` khớp `citation_id`.
2. Kiểm tra mỗi citation có trong `relevant_laws`.
3. Chuẩn hóa format:
   - `Theo khoản 1 Điều 428 Bộ luật Dân sự 2015...`
   - `Theo Điều 117 Bộ luật Dân sự 2015...`
4. Loại hoặc repair citation không có căn cứ.
5. Trả kết quả cuối.

**Output**

```json
{
  "answer": "...",
  "citations": [],
  "verification": [],
  "missing_facts": [],
  "relevant_documents": []
}
```

**Hiện trạng**

- Chưa có citation validator/formatter runtime.
- Dataset QA đã có marker `[1]`, `[2]`; có thể dùng để train/eval.
- Chưa có bước kiểm tra citation nào được gọi trong pipeline.

---

## Trạng thái tổng hợp

| Bước | Trạng thái |
|---|---|
| BM25 + semantic + RRF | Có |
| Reranker | Chưa có |
| Graph traversal | Có |
| Phân loại ngoại lệ/bổ sung/thi hành | Chưa có |
| Check hiệu lực văn bản | Chưa có |
| Rule retrieval | Chưa có runtime |
| Fact extraction | Có nhưng đang gắn chặt rule |
| Rule verification K3 | Có `evaluator.py`, chưa nối pipeline |
| Reasoning/generator | Chưa có |
| Citation validation/format | Chưa có |

---

## Không dùng: task trích xuất phân cấp cũ

Task **LegalQRHE** (`LEGAL_QUERY_REFERENCE_HIERARCHY_EXTRACTION`) không còn dùng.

Không đưa vào flow hiện hành:

- `extracted_hierarchy`
- `backend/data/retrieval/LegalQRHE_*`
- notebook `05_ViLegal_QRHE_*`
- model `tmtdev/ViLegalQwen2.5-CitationInference-V1`
- report `backend/experiments/legal_QRHE/report.md`

Lý do:

- Pipeline hiện dùng retrieval + grounded QA.
- `legal_model = None`; task cũ không còn được nạp.
- Code vẫn còn đăng ký task QRHE trong `LegalReasoningModel` và default log; cần xóa khi triển khai.

---

## Dataset (chưa chốt trong tài liệu này)

Dataset hiện có cho LegalQA:

- `backend/data/processed_legal_qa/final_filtered_legal_qa_V2.jsonl`
- 953 mẫu.
- Trường chính:
  - `id`
  - `question`
  - `processed_answer`
  - `relevant_laws`
- Mỗi `relevant_laws[i]` có:
  - `document_name`
  - `citation`
  - `hierarchy`
  - `content`
  - `evidence_in_raw_answer`
  - `citation_id`

Notebook huấn luyện hiện hành:

- `backend/notebooks/08_legal_QA_Finetuning_Unsloth.ipynb`
- Task: `LEGAL_QUESTION_ANSWERING`
- Base model: `ntphuc149/ViLegalQwen2.5-1.5B-Base`
- Adapter đích: `tmtdev/ViLegalQwen2.5-LegalQA-V2`
- Split: 684 train / 86 validation / 86 test.

Chưa có trong dataset:

- nhãn `facts`
- nhãn `verification`
- case `UNKNOWN`
- case `NOT_APPLICABLE`
- case counterfactual
- nhãn citation P/R/F1

Phần dataset cần được đặc tả riêng trước khi huấn luyện multi-task.

---

## So sánh phương pháp (chưa chốt trong tài liệu này)

Các baseline cần so sánh:

1. Direct LLM không retrieval.
2. RAG-only: retrieval + LLM.
3. CoT / self-ask.
4. Rule-based thuần logic.
5. Hybrid: retrieval + graph + rule + verification + LLM.

Metric đề xuất:

- answer accuracy
- citation precision / recall / F1
- groundedness
- hallucination rate
- tỷ lệ xử lý đúng `UNKNOWN`
- latency

Phần này cần bộ test cố định và version dataset trước khi chạy.
