# FLOW_V1 — Luồng hiện tại

> Trạng thái: snapshot luồng backend hiện tại.
> Phạm vi: `POST /api/v1/qa/ask`, `POST /api/v1/qa/test`, `GET /api/v1/retrieval/hybrid-graph`.
> Đây là bản lưu tạm trong Plan mode; khi chuyển mode sẽ copy sang `docs/contracts/FLOW_V1.md`.

## 1. Entry point

```text
src/api/server.py → create_app()
```

Chạy:

```bash
uvicorn src.api.server:app
```

`src/main.py` hiện rỗng.

## 2. Luồng tổng quát

```text
Client
  │ POST /api/v1/qa/ask
  │ body: { input, mode }
  ▼
QuestionAnsweringRequest
  │
  ▼
LegalRAGService.run_pipeline()
  │
  ├─ 1. Normalize input
  ├─ 2. Retrieval Hybrid + Graph
  ├─ 3. Format legal context + citation_id
  │
  ├─ mode = content
  │     └─ QA thường
  │
  └─ mode = scenario
        ├─ 4. Rule retrieval
        ├─ 5. Fact extraction
        ├─ 6. Rule verification
        └─ 7. Chọn QA thường hoặc QA có verification
  │
  ▼
LLM sinh câu trả lời
  │
  ├─ stream token qua SSE event: delta
  ├─ lưu run JSON
  └─ event: done
```

## 3. Endpoint hiện tại

| Endpoint | Mục đích | Gọi LLM? |
|---|---|---|
| `POST /api/v1/qa/ask` | Full RAG pipeline, trả SSE | Có |
| `POST /api/v1/qa/test` | Cùng pipeline, ghi chú là test | Có |
| `GET /api/v1/retrieval/hybrid-graph` | Chỉ retrieval Hybrid + Graph | Không |
| `POST /api/v1/retrieval` | Đang comment, không hoạt động | Không |

Lưu ý: `/qa/test` vẫn lưu run JSON vì dùng chung `run_pipeline()`.

## 4. Chi tiết từng bước

### Bước 0 — Khởi động server

**Input:** `backend/config/config.json`, `.env`

**Xử lý:**

`server.py` lifespan gọi:

```python
build_services(settings, config_data)
```

Khởi tạo:

- `Neo4jClient`
- `LegalGraphRepository`
- `LegalGraphService`
- `NodeEmbedder` (`darklethelong/vnlegal-lal`)
- Vector store Qdrant
- `SemanticSearcher`
- `BM25Searcher`
- `CrossEncoderReranker` (`BAAI/bge-reranker-v2-m3`)
- `HybridSearcher`
- `LegalQueryExtractor`
- `GraphTraverse`
- `RetrievalService`
- `RuleService`
- `LegalRAGService`

**Output:**

```text
app.state.services = AppServices(...)
```

`RuleService` nạp:

```text
data/rules/catalogs/predicates.json
data/rules/catalogs/effects.json
data/rules/blds_2015.json
data/rules/hngd_2014.json
```

Rule hiện chỉ có cho **BLDS 2015** và **Luật Hôn nhân & Gia đình 2014**.

### Bước 1 — Nhận request

```http
POST /api/v1/qa/ask
```

```json
{
  "input": "Câu hỏi pháp luật...",
  "mode": "content"
}
```

`mode` nhận `content | scenario`.

Route gọi:

```python
service.run_pipeline(
    input=body.input,
    mode=body.mode,
    config_data=config_data,
)
```

Response là `StreamingResponse`, media type `text/event-stream`.

### Bước 2 — Normalize input + event meta

```python
input = normalize_text(input)
```

Yield:

```json
event: meta
data: {"mode": "content"}
```

### Bước 3 — Retrieval Hybrid + Graph

```python
retrieval = self._retrieval_service.retrieve_hybrid_and_graph(
    query_text=input,
    top_k=config_data.retrieval_top_k,
)
```

Config hiện tại: `retrieval_top_k = 2`. QA không dùng `qa_retrieval_top_k`.

#### 3.1. Hybrid Search

Input: query, top_k.

Nhánh semantic:

```text
query → encode → vector store → top-k Article → hydrate Document
```

Nhánh BM25:

```text
query → tokenize → Qdrant Sparse BM25 / BM25Okapi → top-k Article
```

RRF:

```text
RRF_score(d) =
    weight_semantic / (k + rank_semantic(d))
  + weight_bm25 / (k + rank_bm25(d))
```

Config hiện tại:

```text
weight_semantic = 0.7
weight_bm25 = 0.3
rrf_k = 60
```

Rerank:

```text
stage1_k = max(top_k * 3, 30) = 30
fetch_k  = max(30 * 3, 20)   = 90
```

Reranker giữ lại `top_k = 2`.

Output hybrid:

```json
{
  "query": "...",
  "total_found": 2,
  "search_time_ms": 120.5,
  "semantic_time_ms": 20.1,
  "bm25_time_ms": 15.2,
  "rerank_time_ms": 80.3,
  "fusion_method": "WeightedRRF[0.70,0.30]+Rerank",
  "results": [],
  "related_nodes": [],
  "related_documents": []
}
```

#### 3.2. Graph Traverse

Với mỗi seed:

1. `get_breadcrumbs(node_id)`
2. `get_descendants(node_id, max_depth=5, limit=100)`
3. `get_related_laws(node_id, limit=50)`
4. Gắn citation tuyệt đối.
5. Gom `document_id`, lấy Document node.

Output cuối:

```json
{
  "input": "...",
  "relevant_laws": [],
  "relevant_documents": [],
  "flattened_with_descendants": [],
  "reranked_laws": []
}
```

`reranked_laws` rỗng vì QA không bật `post_flat_rerank`.

### Bước 4 — Format retrieval

```python
RAGUtil.format_relevant_laws(relevant_laws)
RAGUtil.format_relevant_documents(relevant_documents)
```

`format_relevant_laws`:

1. Kiểm tra key bắt buộc.
2. Đổi `full_text` → `content`.
3. Gán `citation_id` tuần tự 1, 2, 3...
4. Thêm seed, node con `CONTAINS`, quan hệ pháp lý outgoing.
5. Bỏ qua quan hệ `INCOMING`.

Output law block:

```json
{
  "citation_id": 1,
  "node_id": "BLDS_2015_D117",
  "title": "...",
  "citation": "Điều 117 Bộ luật Dân sự 2015",
  "content": "...",
  "document_id": "BLDS_2015",
  "document_name": "Bộ luật Dân sự 2015",
  "parent_id": "...",
  "rank": 1,
  "labels": ["LegalNode", "Article"]
}
```

SSE event:

```json
event: step
data: {
  "step": "retrieval",
  "status": "completed",
  "data": {
    "relevant_laws": [],
    "relevant_documents": []
  }
}
```

### Bước 5 — Rule retrieval (chỉ scenario)

```python
rule_service.retrieve_rules_with_stats(
    relevant_laws=relevant_laws
)
```

Các bước:

1. Trích `article_id` từ `node_id`.
2. Gom law theo Article.
3. Tính score/rank cao nhất.
4. Chọn tối đa `max_articles=5`, `max_rules=12`.
5. Lấy rule theo node hoặc Article.
6. Mở rộng `REQUIRES_STATUTORY_GROUND`, `EXCEPTION_REFERENCE`.

Output:

```json
{
  "relevant_law_count": 33,
  "article_count": 8,
  "selected_article_count": 5,
  "rule_count": 2,
  "rule_ids": [],
  "truncated": false
}
```

### Bước 6 — Fact extraction (chỉ scenario và có rule)

#### 6.1. Gom predicate

```python
predicates = rule_service.collect_predicates(legal_rules)
```

Lấy union predicate từ `when`, `unless`, `then` với effect `REQUIRE`/`PROHIBIT`.

#### 6.2. Sinh prompt

```python
extraction_input = rule_service.build_extraction_input(
    input=input,
    rules=legal_rules,
)
```

#### 6.3. Sinh Pydantic model động

```python
response_model = rule_service.build_extraction_model(legal_rules)
```

#### 6.4. Gọi LLM

```python
self.client.chat.completions.parse(
    model=self.model_name,
    messages=messages,
    response_format=response_model,
    temperature=0.0,
    max_tokens=512,
)
```

Endpoint OpenAI-compatible:

```text
legal_base_url   # mặc định http://localhost:8085/v1
legal_model_name # qwen3-4b-Instruct-2507-Legal-V1
```

#### 6.5. Validate

- Đúng 3 key `facts`, `missing_facts`, `evidence`.
- Predicate thuộc rule.
- Đúng type/enum.
- Evidence là substring của input.
- Evidence không phải câu hỏi.
- Fact không có evidence hợp lệ bị drop.
- `missing_facts` tính lại.

Output:

```json
{
  "facts": {
    "transaction.is_civil_transaction": true
  },
  "missing_facts": [
    "transaction.participants_have_appropriate_capacity"
  ],
  "evidence": {
    "transaction.is_civil_transaction": "các bên giao kết hợp đồng..."
  },
  "grounding_dropped": []
}
```

Retry tối đa 3 lần.

### Bước 7 — Rule verification (chỉ scenario)

```python
verification_results = rule_service.verify_rules(
    rules=legal_rules,
    facts=facts,
)
```

Multi-pass:

1. Đánh giá tất cả rule với `working_facts`.
2. Rule `APPLICABLE` sinh `derived_facts`.
3. Nạp `derived_facts` vào `working_facts`.
4. Lặp đến khi hội tụ hoặc hết `len(rules) + 1`.

Logic K3:

```text
when:
  TRUE / FALSE / UNKNOWN

unless:
  TRUE → EXCEPTED
  UNKNOWN → EXCEPTION_INDETERMINATE

then:
  REQUIRE / PROHIBIT / DERIVE / DENY_RECOGNITION / PERMIT
```

Output mỗi result:

```json
{
  "rule_id": "BLDS_D117_K1_01",
  "applicability_status": "APPLICABLE",
  "compliance_status": "VIOLATED",
  "missing_facts": [],
  "derived_facts": {},
  "explanation": "...",
  "rule_status": "VERIFIED"
}
```

### Bước 8 — Chọn nhánh trả lời

```python
verified_results = rule_service.select_answerable_results(
    results=verification_results
)
```

Giữ:

```text
APPLICABLE + COMPLIANT
APPLICABLE + VIOLATED
APPLICABLE + DERIVED
EXCEPTED
EXCEPTION_INDETERMINATE
```

Loại:

```text
NOT_APPLICABLE
INDETERMINATE
```

#### Nhánh A — Có `verified_results`

Gọi QA có verification. Prompt gồm:

```text
QUESTION
LEGAL_CONTEXT
VERIFIED_FACTS
RULE_VERIFICATION
```

Task config:

```text
temperature = 0.2
max_tokens = 4096
top_k = 20
min_p = 0.05
repeat_penalty = 1.1
stream = true
```

#### Nhánh B — Không có `verified_results`

Gọi QA thường. `answer_note` chỉ thêm nếu fact extraction thất bại:

```text
Chưa kiểm chứng được các rule liên quan do thiếu dữ kiện trích xuất.
Câu trả lời chỉ dựa trên ngữ cảnh pháp luật.
```

### Bước 9 — LLM sinh câu trả lời

```python
response = self._create_chat_completion(
    messages=messages,
    stream=task_cfg.stream,
    params=task_cfg.params,
)
```

Với `stream=True`, mỗi chunk:

```python
yield {"event": "delta", "data": {"text": delta.content}}
```

### Bước 10 — Citation + lưu run

```python
answer = "".join(parts)
citation_ids = set(extract_citation_ids(answer))
citations = [
    law for law in formatted_relevant_laws
    if law["citation_id"] in citation_ids
]
```

Regex lấy `[1]`, `[2]`, `[3]`...

Lưu:

```text
backend/src/rag/rag_runs/{run_id}.json
```

Record gồm:

```json
{
  "input": "...",
  "mode": "scenario",
  "status": "success",
  "extraction_status": "completed",
  "retrieval": {
    "relevant_laws": [],
    "relevant_documents": []
  },
  "rule_retrieval": {},
  "rules": [],
  "fact_extraction": {
    "rule_ids": [],
    "predicate_names": [],
    "facts": {},
    "missing_facts": [],
    "evidence": {},
    "prompt": "...",
    "raw_response": "...",
    "response_format": "json_schema",
    "response_model": "FactExtractionResult",
    "response_schema": {},
    "attempts": 1
  },
  "verification": {
    "results": [],
    "verified_results": []
  },
  "answer": "...",
  "citations": [],
  "latency_ms": 1234.5,
  "extraction_error": null,
  "run_id": "...",
  "created_at": "..."
}
```

## 5. SSE event cuối

```json
event: done
data: {
  "answer": "... [1][2] ...",
  "citations": [],
  "relevant_laws": [],
  "relevant_documents": [],
  "usage": {}
}
```

Lỗi:

```json
event: error
data: {
  "message": "Không thể xử lý yêu cầu lúc này."
}
```

## 6. Bảng dữ liệu từng bước

| Bước | Input | Output chính |
|---|---|---|
| 1. Request | `{input, mode}` | `QuestionAnsweringRequest` |
| 2. Normalize | input thô | input đã strip |
| 3. Hybrid | query, top_k=2 | 2 seed node + metadata score/rank |
| 4. Graph | 2 seed node | `relevant_laws` + `relevant_documents` + relationships |
| 5. Format | relevant_laws thô | law blocks có `citation_id` |
| 6. Rule retrieval | law blocks | rules + stats |
| 7. Fact extraction | input + rules | `facts`, `missing_facts`, `evidence` |
| 8. Verification | facts + rules | `results`, `verified_results` |
| 9. Answer | question + legal context + facts/verification | answer stream |
| 10. Citation/save | answer + laws | `citations`, run JSON, `done` event |

## 7. Điểm cần lưu ý

1. QA dùng `retrieve_hybrid_and_graph()`, không dùng `retrieve()` 6-key cũ.
2. QA dùng `retrieval_top_k`, không dùng `qa_retrieval_top_k`.
3. QA không truyền `config_data` vào retrieval, nên thay đổi reranker/weights động không ảnh hưởng QA.
4. `RAGUtil.format_relevant_laws` chỉ flatten quan hệ OUTGOING.
5. Rule hiện chỉ có BLDS 2015 và Luật HNGĐ 2014.
6. Fact extraction dùng endpoint OpenAI-compatible local, không dùng `src/models`.
7. `/qa/test` vẫn lưu run JSON.
8. `validate_generated_answer()` là stub luôn `return True`.
9. `src/generation/*` và `src/eval/*` không nằm trong request path.
