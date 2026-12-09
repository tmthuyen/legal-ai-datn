# V10 ? Synthetic data generation (Legal QA)

## 0. Metadata

| Trường | Giá trị |
| --- | --- |
| Trạng thái | `IN_PROGRESS` |
| Project | `legalai` |
| Scope | `backend` |
| Task | `synthetic_data_generation` |
| Version | `01` |
| Người thực hiện | AI coding agent |
| Thời gian lập plan | 2026-12-06 |
| Cập nhật gần nhất | 2026-12-07 (OpenAI provider, checkpoint/resume, log tiến độ, chống retry khi hết quota ngày) |
| Nơi lưu plan | `docs/plans/V10_backend_synthetic-data-generation.md` |
| Tài liệu contract | `docs/contracts/FORMAT_GENARATED_QA.md` (bản cập nhật 2026-12-06, schema `1.0`) |
| Dữ liệu nền | `backend/data/processed/rule_graph_context_all.json` (chỉ xác định phạm vi Article) + `backend/data/processed/nodes.json` (legal context/citation) |
| Output | `backend/data/datasets/qa/generated/` (gồm `prompts/`) |

Quy ước đặt tên plan: `<project_name>-<task/plan/...>-<version-if-required-by-user>.md`, project hiện tại là `legalai`.

---

## 1. Mục tiêu

Xây bộ **synthetic Legal QA dataset** tiếng Việt, chuẩn mực, phục vụ fine-tune và đánh giá các phương pháp suy luận pháp lý ở giai đoạn sau (direct answer, CoT, syllogism, verification).

Phạm vi giai đoạn 1:

- Phạm vi Article lấy từ **tập rules đã trích xuất**; legal context lấy từ **corpus/graph đã duyệt** (đủ Điều + Khoản/Điểm liên quan), không suy luận từ formalized rules (contract §2).
- Sinh **2 loại QA**: `content` và `scenario`; phân loại theo **mục đích hỏi**, không có nhãn `mixed` (contract §3).
- Answer tự nhiên theo phong cách chuyên gia pháp lý, có **inline citation `[1]...[n]`**.
- Answer **bắt buộc nhắc lại nội dung quy định**, không chỉ nêu “Theo Điều X [1]...” rồi kết luận.
- Scenario dùng tình huống giả định tự nhiên; cho phép “tôi”, “anh A”, “người bán” khi chủ thể rõ ràng (contract §5.3/§15); không gán vụ việc giả cho chủ thể thật; không ép mọi câu phải có họ tên/địa chỉ/thời điểm.
- V10 chỉ sinh **single-article**; `single-hop` = giới hạn single-article, không phải nhãn độ sâu; multi-hop ngoài phạm vi (contract §15).
- **Không** sinh structured `facts`, `rules`, `verification` trong giai đoạn này.

---

## 2. Dữ liệu nền & ràng buộc

### 2.1. Rules set

Nguồn: `backend/data/processed/rule_graph_context_all.json`.

| Chỉ số | Giá trị |
| --- | --- |
| Số rules | `45` |
| Trạng thái rules | `44 VERIFIED`, `1 PENDING_REVIEW` (`HNGD_D74_01`) |
| Số Article được phủ | `29` (24 BLDS 2015 + 5 HNGĐ 2014) |
| Số source node | `58` |
| Số related node | `58` |
| Quan hệ nguồn | `source.node_ids`, `related_nodes` |

Danh sách 29 Article:

- **BLDS 2015 (24)**: D117, D122, D123, D124, D126, D127, D131, D133, D236, D254, D328, D418, D584, D585, D586, D600, D601, D603, D611, D620, D621, D644, D651, D652.
- **HNGĐ 2014 (5)**: D5, D8, D24, D35, D74.

Quy tắc:

- Rules set chỉ xác định **phạm vi Article** được phép sinh QA.
- `relevant_laws` chỉ dùng **Article node + các Clause/Point được rule tham chiếu** (`source.node_ids` + `related_nodes`) trong phạm vi 29 Article, lấy từ `nodes.json`.
- Nếu rule chỉ tham chiếu một Điểm, đưa thêm text Khoản cha làm ngữ cảnh (không bắt buộc cite Khoản cha nếu không dùng để kết luận).
- Không dùng node ngoài phạm vi Article.
- Rule `HNGD_D74_01` đang `PENDING_REVIEW`: mặc định vẫn dùng nhưng **đánh dấu metadata** và **human review 100%** các QA sinh từ rule này. Có config `include_pending_review` để loại nếu cần.

### 2.2. Contract schema

Schema QA tuân thủ `docs/contracts/FORMAT_GENARATED_QA.md`.

Không thêm field ngoài contract:

- Không `facts`.
- Không `rules`.
- Không `predicate_verification`, `condition_verification`, `rule_verification`.
- Không `conclusion` riêng; kết luận nằm trong `answer`.

### 2.3. Few-shot style reference

Few-shot **không** lấy từ dữ liệu QA đã thu thập. Nguồn chuẩn: các mẫu curated `EX01–EX06` trong `docs/contracts/FORMAT_GENARATED_QA.md` §8, kèm bộ `few_shot_examples.json` do team curate và kiểm chứng.

`backend/data/processed_legal_qa/mapped/final_legal_qa_civil_family.jsonl` chỉ được đọc để tham khảo văn phong sau khi làm sạch; **không** dùng làm gold answer, không copy vào prompt, không dùng để định nghĩa format/citation.

### 2.4. Model

- Provider cấu hình qua `LLM_PROVIDER`: `openai` hoặc `gemini`.
- Khuyến nghị hiện tại: **OpenAI** (`LLM_MODEL=gpt-4o-mini`) hoặc endpoint OpenAI-compatible qua `OPENAI_BASE_URL`.
- Fallback: **Gemini** (`LLM_MODEL=gemini-2.5-flash`).
- Client được chọn tập trung qua `create_llm_client()`; service/judge không hard-code provider.
- Hỗ trợ API tương thích OpenAI: OpenRouter, DeepSeek, Groq, Ollama, vLLM... bằng `OPENAI_BASE_URL`.
- Model reasoning (`gpt-5*`, `gpt-6*`, `o1/o3/o4/o5*`) dùng `max_completion_tokens` và không gửi `temperature`; model cũ dùng `max_tokens` + `temperature`.
- Lỗi 400/401/403/404 và hết credit dừng ngay, không retry.

### 2.5. Output

```
backend/data/datasets/qa/generated/
├── content_qa.jsonl
├── scenario_qa.jsonl
├── manifest.json
├── generation_report.json
├── generation_checkpoint.json      # tạm, tự xóa khi xong
├── content_qa.partial.jsonl        # tạm, tự xóa khi xong
├── scenario_qa.partial.jsonl       # tạm, tự xóa khi xong
└── prompts/
    ├── system_prompt.txt
    └── user_prompt_template.txt
```

---

## 3. Quyết định đã chốt

| ID | Quyết định |
| --- | --- |
| D01 | Rules set xác định **phạm vi Article + category/document**; candidate provision = Article node + các Clause/Point được rule tham chiếu (`source.node_ids` + `related_nodes`). |
| D02 | Sinh 2 loại QA: `content`, `scenario`; 2 file riêng, mỗi row có `qa_type`. |
| D03 | V10 single-article: mỗi QA gắn với **1 Article**; được cite nhiều Khoản/Điểm trong cùng Article. Không dùng nhãn `single_hop`/`multi_hop` trong dataset. |
| D04 | Mỗi Article sinh **5–10 QA mỗi loại** → 10–20 QA/Article tổng. |
| D05 | Chỉ sinh câu hỏi cho Article node và các Clause/Point được rule tham chiếu; chỉ cite cấp provision đủ ngữ cảnh. |
| D06 | Schema theo `FORMAT_GENARATED_QA.md`; không thêm field. |
| D07 | Answer phải nhắc lại nội dung quy định, có inline citation, văn phong thực tế. |
| D08 | Scenario dùng tình huống giả định tự nhiên; cho phép “tôi”, “anh A”, “người bán” khi chủ thể rõ; không ép họ tên/địa chỉ; không gán vụ việc giả cho chủ thể thật. |
| D09 | `relevant_laws` chỉ chứa provision được cite, thứ tự cố định, `citation_id` 1..n. |
| D10 | Split theo Article 80/10/10, không leakage. |
| D11 | Few-shot curated từ `EX01–EX06` (contract §8) và `few_shot_examples.json`; không dùng `final_legal_qa_civil_family.jsonl` làm mẫu format. |
| D12 | Pilot 5 Article trước, review rồi scale 29 Article. |
| D13 | QC automated + human review 10% (pilot). |
| D14 | Hard negative mining, facts/rules, multi-hop: **defer**. |

---

## 4. Kiến trúc pipeline

### 4.1. Sơ đồ

```
rule_graph_context_all.json
        │
        ▼
[1] Seed catalog builder
    - group rules by Article
    - collect Article + Clause + Point nodes
    - build candidate provisions
        │
        ▼
[2] Prompt builder
    - system prompt
    - user prompt + few-shot examples
        │
        ▼
[3] LLM generator (Gemini 2.5 Flash)
    - sinh 5–10 content QA
    - sinh 5–10 scenario QA
    - output: question, answer, used_candidate_ids
        │
        ▼
[4] Post-processor
    - map candidate_id → citation_id
    - rewrite answer citations
    - build relevant_documents + relevant_laws
    - build full QA row theo schema
        │
        ▼
[5] Validator
    - schema, citation, hierarchy, content grounding
    - classification/context sufficiency, dedupe
    - LLM judge (contract §11)
        │
        ▼
[6] Split + manifest + report
    - split by Article
    - content_qa.jsonl
    - scenario_qa.jsonl
    - manifest.json
```

### 4.2. Seed catalog

Với mỗi Article trong rules set:

1. Lấy Article node (`full_text`).
2. Lấy Article node + các Clause/Point node **được rule tham chiếu** trong `source.node_ids` và `related_nodes`.
3. Dedupe theo `node_id`.
4. Gán `candidate_id` tạm 1..m.
5. Lấy `hierarchy` bằng cách đi ngược `parent_id` và đọc `number` thật của Article/Clause/Point/Section/SubSection/Chapter/Part.
6. Nếu candidate là Point mà thiếu text Khoản cha, đính kèm text Khoản cha làm ngữ cảnh.
7. Lưu metadata:
   - `article_id`
   - `document_id`
   - `document_name`
   - `category`
   - `rule_ids`
   - `rule_statuses`
   - `candidate_provisions`

Cấu trúc candidate provision:

```json
{
  "candidate_id": 1,
  "document_id": "BLDS_2015",
  "document_name": "Bộ luật Dân sự 2015",
  "node_id": "BLDS_2015_D117_K1",
  "citation": "khoản 1 Điều 117 Bộ luật Dân sự 2015",
  "level": "clause",
  "hierarchy": {
    "article": "117",
    "clause": "1",
    "point": null,
    "section": "1",
    "subsection": null,
    "part": "thứ nhất",
    "chapter": "VIII"
  },
  "content": "..."
}
```

Quy tắc lấy `content`:

- Article node: dùng `full_text`.
- Clause/Point node: dùng `text`.
- Nếu `full_text`/`text` rỗng: bỏ candidate, ghi warning.

### 4.3. Legal context cho LLM

Mỗi lần gọi LLM cho 1 Article + 1 `qa_type`, truyền:

- `article_context`: Article node + các Clause/Point được rule tham chiếu, kèm hierarchy và text Khoản cha (nếu là Point).
- `few_shot_examples`: 2–3 mẫu curated (`EX01–EX06` / `few_shot_examples.json`).
- `qa_type`.
- `per_article_min = 5`, `per_article_max = 10`.
- Ràng buộc single-article (V10).
- Ràng buộc citation `[n]`.
- Ràng buộc scenario theo contract §5.3.

LLM **không tự tạo citation_id cuối**. LLM dùng `[candidate_id]`, script map sang `citation_id` cuối.

### 4.4. Sinh câu hỏi

#### Content QA

Mỗi Article sinh 5–10 câu, bao phủ:

- Nội dung chính của Article.
- Từng Clause/Point được rule tham chiếu.
- Các intent đa dạng:
  - định nghĩa / giải thích;
  - điều kiện áp dụng;
  - quyền;
  - nghĩa vụ;
  - ngoại lệ;
  - hậu quả pháp lý;
  - thủ tục / trình tự (nếu có).

Không dùng duy nhất template “Pháp luật quy định gì về...”.

#### Scenario QA

Mỗi Article sinh 5–10 câu, mỗi câu có:

- Chủ thể và tình tiết đủ rõ để áp dụng luật; có thể là tình huống giả định, không cần họ tên/địa chỉ đầy đủ.
- Tình tiết cụ thể khi cần (tuổi, nghề nghiệp, thời điểm, số tiền, tài sản...).
- Vấn đề pháp lý rõ ràng.
- Có thể thiếu thông tin → answer kết luận có điều kiện.

Entity rules (contract §5.3/§15):

- Cho phép “tôi”, “anh A”, “chị B”, “người bán”, “công ty X” khi chủ thể đủ rõ trong ngữ cảnh.
- Có thể dùng tên/địa chỉ/tổ chức cụ thể nếu không gán vụ việc giả cho chủ thể có thật.
- Không ép mọi câu phải có họ tên, địa chỉ, ngày tháng; không bịa chi tiết không cần cho kết luận.
- Không dùng ký hiệu vô nghĩa/không nhất quán kiểu `sự kiện T`, `người Y` khiến câu không hiểu được.

### 4.5. Sinh answer

#### Content QA

Cấu trúc linh hoạt:

1. **Căn cứ pháp luật**: nêu rõ Điều/Khoản/Điểm + tên văn bản + `[n]`.
2. **Nội dung quy định**: nhắc lại/paraphrase nội dung luật.
3. **Giải thích**: điều kiện, quyền, nghĩa vụ, ngoại lệ.
4. **Tổng kết** (nếu cần).

Ví dụ đúng:

> Theo khoản 1 Điều 117 Bộ luật Dân sự 2015 [1], giao dịch dân sự có hiệu lực khi có đủ các điều kiện: chủ thể có năng lực pháp luật dân sự, năng lực hành vi dân sự phù hợp; chủ thể tham gia giao dịch hoàn toàn tự nguyện; mục đích và nội dung của giao dịch không vi phạm điều cấm của luật, không trái đạo đức xã hội. ...

Ví dụ sai:

> Theo Điều 117 Bộ luật Dân sự 2015 [1], giao dịch dân sự có hiệu lực khi có đủ các điều kiện. [1]

(Lý do sai: không nhắc lại nội dung quy định, không minh bạch.)

#### Scenario QA

Cấu trúc:

1. **Căn cứ pháp luật** + nội dung quy định + `[n]`.
2. **Áp dụng tình tiết**: đối chiếu từng tình tiết với quy định.
3. **Kết luận**: trả lời trực tiếp, có thể kèm điều kiện nếu thiếu thông tin.

Không tự bổ sung tình tiết không có trong câu hỏi.

### 4.6. Citation & post-processing

LLM output:

```json
{
  "items": [
    {
      "question": "...",
      "answer": "... [1] ... [2]",
      "used_candidate_ids": [1, 2]
    }
  ]
}
```

Post-processor:

1. Parse tất cả `[n]` trong `answer`.
2. Kiểm tra `used_candidate_ids` **bằng đúng tập** ID xuất hiện trong answer; mọi ID thuộc candidate list.
3. Sắp xếp candidate theo **thứ tự xuất hiện lần đầu** trong answer.
4. Gán `citation_id` cuối 1..n.
5. Rewrite answer bằng **một lượt** token replacement có callback (tránh collision `2→1`, `1→2`).
6. Build `relevant_laws` chỉ từ các candidate được dùng, dedupe theo `node_id`, copy `content` nguyên văn.
7. Build `relevant_documents` dedupe theo `document_id`.
8. Build full QA row.

Quy tắc:

- `used_candidate_ids` MUST bằng đúng tập citation trong answer (không thiếu, không thừa).
- Mỗi `relevant_laws` entry phải được cite ít nhất 1 lần.
- Không có `[n]` không tồn tại.
- Không cite ngoài context.
- Thứ tự `relevant_laws` = thứ tự citation trong answer.
- Không sửa nội dung pháp lý để hợp thức hóa answer sai.

---

## 5. Schema chi tiết

### 5.1. QA row

```json
{
  "id": "QA_CONTENT_000001",
  "qa_type": "content",
  "category": "Dân sự",
  "source": "synthetic",
  "question": "...",
  "answer": "... [1] ... [2]",
  "relevant_documents": [
    {
      "document_id": "BLDS_2015",
      "document_name": "Bộ luật Dân sự 2015"
    }
  ],
  "relevant_laws": [
    {
      "citation_id": 1,
      "document_id": "BLDS_2015",
      "document_name": "Bộ luật Dân sự 2015",
      "node_id": "BLDS_2015_D117_K1",
      "citation": "khoản 1 Điều 117 Bộ luật Dân sự 2015",
      "hierarchy": {
        "article": "117",
        "clause": "1",
        "point": null,
        "section": null,
        "subsection": null,
        "part": "thứ nhất",
        "chapter": "VIII"
      },
      "content": "..."
    }
  ],
  "url": null,
  "title": null,
  "collected_at_utc": null,
  "raw_answer": null
}
```

Quy ước:

- `id`: `QA_CONTENT_000001`, `QA_SCENARIO_000001`.
- `source`: `"synthetic"`.
- `category`: `"Dân sự"` cho BLDS, `"Hôn nhân - Gia đình"` cho HNGĐ.
- `url`, `title`, `collected_at_utc`, `raw_answer`: `null` (optional fields).
- `relevant_documents`: dedupe theo `document_id`.
- `relevant_laws`: chỉ provision được cite.

### 5.2. Manifest

```json
{
  "dataset_name": "Vietnamese Legal QA",
  "version": "1.0",
  "language": "vi",
  "schema_version": "1.0",
  "qa_types": ["content", "scenario"],
  "files": {
    "content_qa": "content_qa.jsonl",
    "scenario_qa": "scenario_qa.jsonl"
  },
  "citation_format": "[n]",
  "reasoning_mode": "natural_language",
  "source_rules": "backend/data/processed/rule_graph_context_all.json",
  "generator": {
    "provider": "gemini",
    "model": "gemini-2.5-flash"
  },
  "counts": {
    "content": 0,
    "scenario": 0,
    "total": 0
  },
  "split": {
    "train_articles": [],
    "val_articles": [],
    "test_articles": []
  }
}
```

---

## 6. Prompt design

### 6.1. System prompt

Dùng **nguyên văn** contract §12.1. Snapshot bắt buộc ghi ra `prompts/system_prompt.txt` khi chạy:

```text
Nhiệm vụ: sinh dữ liệu Legal QA tiếng Việt phục vụ suy luận ngôn ngữ tự nhiên.
Tuân thủ FORMAT_GENARATED_QA.md. Chỉ sử dụng legal_context được cấp làm căn cứ pháp luật. Các ví dụ chỉ dùng để tham khảo văn phong; không dùng nội dung pháp luật trong ví dụ thay cho context.
Sinh câu hỏi tự nhiên, có mục đích pháp lý rõ ràng và có thể trả lời trong phạm vi context. Câu trả lời phải nêu căn cứ và nội dung quy định, giải thích hoặc đối chiếu tình tiết với quy định, xử lý điều kiện và ngoại lệ liên quan, trả lời đầy đủ vấn đề được hỏi. Không tự bổ sung tình tiết hoặc kiến thức pháp luật ngoài context.
Mọi nhận định pháp lý phải có inline citation [candidate_id] đúng căn cứ hỗ trợ. Không tự tạo ID hoặc metadata. Không áp đặt bố cục cứng, không sinh dữ liệu suy luận trung gian. Chỉ trả JSON đúng schema output. Loại mẫu không đủ căn cứ hoặc trùng nội dung, kể cả khi không đạt số lượng mục tiêu.
```

### 6.2. User prompt template

Dùng **nguyên văn** template contract §12.2. Placeholder: `{qa_type}`, `{candidate_provisions}`, `{few_shot_examples}`, `{per_article_min}`, `{per_article_max}`.

```text
qa_type: {qa_type}
article_context: {candidate_provisions}
few_shot_examples: {few_shot_examples}
per_article_min: {per_article_min}
per_article_max: {per_article_max}

Sinh QA theo qa_type và giới hạn provision thuộc Article được cấp.
- content: giải thích quy định, điều kiện, quyền, nghĩa vụ, ngoại lệ và hậu quả liên quan; không ép tạo tình huống.
- scenario: tạo tình huống giả định tự nhiên; đối chiếu tình tiết với quy định, giải thích hệ quả và kết luận. Nếu thiếu dữ kiện, trả lời có điều kiện hoặc xác định chưa đủ căn cứ.
- Đa dạng hóa vấn đề pháp lý; không chỉ thay tên, số tiền hoặc cách diễn đạt.
- Nêu đầy đủ căn cứ và nội dung quy định liên quan; không sử dụng căn cứ ngoài context.
- Inline citation phải dùng [candidate_id]. used_candidate_ids phải đúng tập ID xuất hiện trong answer.
- Kiểm tra lại tính đúng, đủ, grounding, điều kiện, ngoại lệ, consistency và citation trước khi trả kết quả.
- Không cố đạt số lượng bằng mẫu sai hoặc trùng lặp.

Output JSON:
{"items":[{"question":"...","answer":"... [1]","used_candidate_ids":[1]}]}
```

### 6.3. Few-shot examples

Dùng 2–3 mẫu curated từ contract §8 (`EX01–EX06`) và `few_shot_examples.json`:

- 1 content QA.
- 1 scenario QA.
- 1 scenario thiếu thông tin / kết luận có điều kiện.

Không lấy mẫu từ `final_legal_qa_civil_family.jsonl`; không copy nguyên văn vào dataset.

### 6.4. Retry / repair

- Nếu JSON invalid: retry 2 lần với prompt repair.
- Nếu thiếu trường: retry.
- Nếu citation invalid: retry với danh sách candidate hợp lệ.
- Nếu số QA < 5: retry bổ sung.
- Nếu số QA > 10: cắt hoặc yêu cầu chọn lọc.

---

## 7. Triển khai theo phase

### Phase 0 — Config & dependencies

- [x] Thêm config LLM vào `backend/src/common/setting_config.py`:
  - `llm_provider: Literal["gemini", "openai"]`
  - `llm_model`
  - `gemini_api_key`, `openai_api_key`, `openai_base_url`
  - `llm_temperature`, `llm_max_output_tokens`, `llm_timeout_seconds`
  - `llm_max_retries=5`, `llm_min_request_interval_seconds`, `llm_retry_max_wait_seconds`
- [x] Thêm dependency `google-genai` và `openai` vào `backend/pyproject.toml`.
- [x] Không đọc/ghi `.env` trực tiếp; dùng `get_settings()`.

### Phase 1 — Package generation: models, LLM client, seed catalog

- [ ] Tạo `backend/src/generation/models.py`:
  - `CandidateProvision`, `GeneratedQAItem`, `RelevantDocument`, `RelevantLaw`, `QAItem`, `Manifest`
- [x] Tạo `backend/src/generation/llm_client.py`:
  - `BaseLLMClient.generate_json()` interface chung
  - `GeminiClient`, `OpenAIClient`
  - `create_llm_client()` chọn provider theo `LLM_PROVIDER`
  - retry/backoff, throttle, timeout, log, fail-fast khi hết quota ngày.
- [ ] Tạo `backend/src/generation/seed_catalog.py`:
  - `load_rules_set()`
  - `build_article_catalog()`
  - `build_candidate_provisions()`
  - `validate_candidate_content()`

### Phase 2 — Prompt, generator & post-processor

- [ ] Tạo `backend/src/generation/prompt_builder.py`:
  - `build_system_prompt()`
  - `build_user_prompt(qa_type, candidates, examples)`
  - `load_few_shot_examples()`
- [ ] Tạo `backend/src/generation/post_processor.py`:
  - `map_citations()`: map candidate_id → citation_id
  - `build_qa_row()`: rewrite answer, build `relevant_documents`, `relevant_laws`, full row
- [ ] Tạo `backend/src/generation/service.py`:
  - `generate_article_qa(article, qa_type, min_per_article, max_per_article)`
  - `parse_llm_items()`
  - `run_pilot()`, `run_all()`

### Phase 3 — Validator, service & scripts

- [ ] Tạo `backend/src/generation/validator.py`:
  - schema validation
  - citation validation (grouped/phantom/equality)
  - node_id thuộc phạm vi Article/corpus
  - hierarchy/article non-null + content grounding
  - classification theo mục đích
  - context sufficiency
  - duplicate detection
  - summary report
- [ ] Tạo `backend/src/generation/judge.py`:
  - LLM judge theo schema contract §11
  - verdict PASS/FAIL, ghi report
- [ ] Tạo `backend/src/generation/citation_utils.py`:
  - parse/normalize `[n]`, reject `[1,2]`/`[1-3]`
  - map 1..n một lượt
- [ ] Hoàn thiện `backend/src/generation/service.py`:
  - `validate_dataset()`
  - `assign_split()`
  - `save_dataset()`
  - `write_manifest()`
- [ ] Tạo `backend/src/generation/synthetic_data_generation.py` (facade mỏng export entrypoint).
- [ ] Tạo scripts thin:
  - `backend/scripts/generate_synthetic_legal_qa.py`
  - `backend/scripts/validate_synthetic_legal_qa.py`

### Phase 4 — Pilot 5 Article

Chọn 5 Article đại diện (3 BLDS + 2 HNGĐ), ưu tiên Article có nhiều rule/Clause/Point:

- `BLDS_2015_D117` (2 rules, giao dịch dân sự)
- `BLDS_2015_D586` (4 rules, bồi thường thiệt hại)
- `BLDS_2015_D621` (3 rules, thừa kế)
- `LUAT_HNGD_2014_D8` (2 rules, điều kiện kết hôn)
- `LUAT_HNGD_2014_D35` (1 rule, ly hôn)

Pilot:

- 5 Article × 5–10 QA/type = 25–50 QA/type.
- Tổng 50–100 QA.
- Human review 10% (5–10 QA).
- Nếu có QA từ `HNGD_D74_01`: review 100%.

### Phase 5 — Review & refine

- [ ] Đọc 10% pilot, đối chiếu:
  - answer có nhắc lại nội dung luật không?
  - citation có đúng provision không?
  - scenario có entity thực tế không?
  - có bias theo template không?
- [ ] Chỉnh prompt, few-shot, validator.
- [ ] Chạy lại pilot đến khi đạt acceptance criteria.

### Phase 6 — Scale 29 Article

- [ ] Chạy toàn bộ 29 Article.
- [ ] 290–580 QA (tùy 5–10 QA/type/Article).
- [ ] Đảm bảo coverage 58 source node.
- [ ] Human review 10% toàn bộ hoặc ít nhất 10% mỗi document.

### Phase 7 — Split, manifest, report

- [ ] Split theo Article 80/10/10.
- [ ] Không Article nào nằm ở 2 split.
- [ ] Ghi `content_qa.jsonl`, `scenario_qa.jsonl`, `manifest.json`.
- [ ] Ghi `generation_report.json`:
  - số QA theo type;
  - số QA theo Article;
  - coverage source node;
  - lỗi validation;
  - số retry;
  - model/prompt version.

---

## 8. Kiến trúc code & function dự kiến

### 8.1. Nguyên tắc tổ chức

- Toàn bộ logic sinh dữ liệu nằm trong `backend/src/generation/`.
- `backend/scripts/` chỉ là client: parse CLI args, gọi service, in kết quả; không chứa logic nghiệp vụ.
- Dùng `get_settings()` cho cấu hình; `FileUtil` cho đọc/ghi file; `setup_logger` cho log; `CustomException` cho lỗi nghiệp vụ.
- Không `os.getenv`, không `import logging` trong module mới.

### 8.2. Cây thư mục

```text
backend/src/generation/
├── __init__.py
├── synthetic_data_generation.py   # Facade export entrypoint cho scripts
├── models.py                      # Pydantic models cho QA schema
├── llm_client.py                  # Gemini client, retry, JSON parse
├── seed_catalog.py                # Rules -> Article scope; candidates từ rule-ref nodes
├── prompt_builder.py              # System/user prompt theo contract §12 + few-shot curated
├── citation_utils.py              # Parse/normalize citation [n] (mới)
├── post_processor.py              # candidate_id -> citation_id, build row
├── validator.py                   # Validate schema/citation/hierarchy/content/dedupe
├── judge.py                       # LLM judge theo contract §11 (mới)
└── service.py                     # Orchestrator: pilot/full/validate
```

```text
backend/scripts/
├── generate_synthetic_legal_qa.py # CLI gọi service
└── validate_synthetic_legal_qa.py # CLI gọi validator
```

### 8.3. Trách nhiệm module

| Module | Trách nhiệm |
| --- | --- |
| `models.py` | Định nghĩa `CandidateProvision`, `GeneratedQAItem`, `RelevantDocument`, `RelevantLaw`, `QAItem`, `Manifest`; validate type. |
| `llm_client.py` | `GeminiClient.generate_json()`; gọi Gemini 2.5 Flash; retry/backoff; parse JSON; log. |
| `seed_catalog.py` | Đọc rules set; build candidate = Article node + Clause/Point được rule tham chiếu; kèm text Khoản cha nếu là Point; lấy hierarchy từ parent chain metadata; kiểm tra content. |
| `prompt_builder.py` | Build system/user prompt theo contract §12; load few-shot curated (`EX01–EX06`/`few_shot_examples.json`). |
| `citation_utils.py` | Parse citation `[n]`; reject grouped/malformed; map 1..n một lượt; helper dùng chung. |
| `post_processor.py` | Check `used_candidate_ids == set(citations)`; map candidate_id → citation_id; rewrite answer; build `relevant_documents`/`relevant_laws`; copy `content` nguyên văn. |
| `validator.py` | Validate schema, citation, hierarchy/article non-null, content khớp corpus, classification, context sufficiency, duplicate. |
| `judge.py` | LLM judge theo schema contract §11; trả verdict PASS/FAIL; ghi report. |
| `service.py` | `run_pilot()`, `run_all()`, `validate_dataset()`; ghi prompt snapshot + output + report bằng `FileUtil`. |
| `synthetic_data_generation.py` | Facade mỏng export `run_pilot`, `run_all`, `validate_dataset`. |

### 8.4. File sửa

| File | Thay đổi |
| --- | --- |
| `backend/src/common/setting_config.py` | Thêm config LLM. |
| `backend/pyproject.toml` | Thêm `google-genai`. |

### 8.5. File mới

| File | Mục đích |
| --- | --- |
| `backend/src/generation/models.py` | Pydantic models. |
| `backend/src/generation/llm_client.py` | Gemini client. |
| `backend/src/generation/seed_catalog.py` | Seed catalog. |
| `backend/src/generation/prompt_builder.py` | Prompt builder. |
| `backend/src/generation/post_processor.py` | Citation mapping + build row. |
| `backend/src/generation/citation_utils.py` | Parse/normalize citation dùng chung. |
| `backend/src/generation/validator.py` | Validator. |
| `backend/src/generation/judge.py` | LLM judge. |
| `backend/src/generation/service.py` | Orchestrator. |
| `backend/scripts/generate_synthetic_legal_qa.py` | CLI sinh QA. |
| `backend/scripts/validate_synthetic_legal_qa.py` | CLI validate + report. |
| `backend/data/datasets/qa/generated/` | Output dataset. |

### 8.6. Hàm chính

`seed_catalog.py`:

```python
def load_rules_set(config_path: Path) -> dict[str, object]: ...
def build_article_catalog(rules_set: dict[str, object]) -> list[dict[str, object]]: ...
def build_candidate_provisions(article: dict[str, object], nodes: list[dict[str, object]]) -> list[CandidateProvision]: ...
def build_hierarchy(node_id: str, node_index: dict[str, dict[str, object]]) -> dict[str, str | None]: ...
def validate_candidate_content(candidates: list[CandidateProvision]) -> list[str]: ...
```

`prompt_builder.py`:

```python
def load_few_shot_examples(path: Path, qa_type: str, limit: int = 3) -> list[dict[str, object]]: ...
def build_system_prompt() -> str: ...
def build_user_prompt(qa_type: str, candidates: list[CandidateProvision], examples: list[dict[str, object]]) -> str: ...
```

`post_processor.py`:

```python
def map_citations(item: GeneratedQAItem, candidates: list[CandidateProvision]) -> tuple[str, list[RelevantLaw]]: ...
def build_qa_row(item: GeneratedQAItem, article: dict[str, object], qa_type: str, qa_id: str) -> QAItem: ...
```

`validator.py`:

```python
def validate_schema(row: QAItem) -> list[str]: ...
def validate_citations(row: QAItem, allowed_node_ids: set[str]) -> list[str]: ...
def validate_hierarchy(row: QAItem, node_index: dict[str, dict[str, object]]) -> list[str]: ...
def validate_content_grounding(row: QAItem, node_index: dict[str, dict[str, object]]) -> list[str]: ...
def validate_classification(row: QAItem) -> list[str]: ...
def detect_duplicates(rows: list[QAItem]) -> list[str]: ...
def write_report(errors: dict[str, list[str]], output_path: Path) -> None: ...
```

`service.py`:

```python
def run_pilot(article_ids: list[str], min_per_article: int, max_per_article: int) -> None: ...
def run_all(min_per_article: int, max_per_article: int) -> None: ...
def validate_dataset(input_dir: Path, output_report: Path) -> None: ...
def assign_split(article_ids: list[str]) -> dict[str, str]: ...
def save_dataset(rows: list[QAItem], output_dir: Path) -> None: ...
```

Scripts:

```python
# generate_synthetic_legal_qa.py
def parse_args() -> argparse.Namespace: ...
def main() -> int: ...

# validate_synthetic_legal_qa.py
def parse_args() -> argparse.Namespace: ...
def main() -> int: ...
```

---

## 9. Validation rules

### 9.1. Automated checks

| Check | Mô tả | Mức |
| --- | --- | --- |
| Schema | Đúng field, đúng type, không field lạ | Bắt buộc |
| `qa_type` | `content` hoặc `scenario` | Bắt buộc |
| `id` | Unique toàn dataset | Bắt buộc |
| `citation_id` | 1..n, không trùng, không thiếu | Bắt buộc |
| `[n]` trong answer | Tồn tại trong `relevant_laws` | Bắt buộc |
| `node_id` | Thuộc phạm vi Article/corpus hợp lệ | Bắt buộc |
| `document_id` | Khớp prefix `node_id` | Bắt buộc |
| `hierarchy` | Đủ 7 key; `article` khác null; value từ metadata nguồn, không tự tạo | Bắt buộc |
| `content` | Non-empty, khớp nguyên văn text nguồn | Bắt buộc |
| `relevant_laws` | Mỗi entry được cite ít nhất 1 lần; đúng tập citation | Bắt buộc |
| `used_candidate_ids` | Bằng đúng tập citation trong answer (post-process) | Bắt buộc |
| `qa_type` classification | Đúng mục đích content/scenario, không `mixed` | Heuristic + judge |
| Context sufficiency | Đủ căn cứ/câu dẫn/ngoại lệ; nếu thiếu thì reject hoặc bổ sung context | Bắt buộc |
| Grounding | Mọi claim pháp lý được provision cite hỗ trợ | LLM judge |
| Restate content | Answer nhắc lại nội dung quy định | LLM judge |
| Duplicate | Không trùng question/answer | Bắt buộc |
| Length | Question/answer trong khoảng hợp lý | Cảnh báo |

### 9.2. LLM judge output (contract §11)

```json
{
  "qa_type_correct": true,
  "question_answerable": true,
  "answer_correct": true,
  "answer_complete": true,
  "legal_grounding": true,
  "citations_support_claims": true,
  "restates_legal_content": true,
  "exceptions_handled": true,
  "unsupported_legal_claims": [],
  "unsupported_scenario_details": [],
  "issues": [],
  "verdict": "PASS"
}
```

`verdict` chỉ `PASS`/`FAIL`; lỗi bắt buộc → `FAIL`; không mặc định PASS khi chưa xác định. Judge output lưu ngoài QA row (report/review artifact).

### 9.3. Human review

- Pilot: review **toàn bộ** mẫu trước khi scale (contract §11).
- Full: review tối thiểu 10% + 100% QA từ rule `PENDING_REVIEW`.
- Review checklist:
  - Answer có nội dung luật, không chỉ citation.
  - Citation đúng provision, đúng cấp độ.
  - Scenario nhất quán chủ thể/số liệu, không bịa tình tiết không cần.
  - Kết luận đúng và có điều kiện khi thiếu thông tin.
  - Điều kiện/ngoại lệ/dẫn chiếu được xử lý.

---

## 10. Volume & split

### 10.1. Pilot

| Hạng mục | Giá trị |
| --- | --- |
| Số Article | 5 |
| QA/type/Article | 5–10 |
| QA/type | 25–50 |
| Tổng QA | 50–100 |
| Human review | 10% |

### 10.2. Full

| Hạng mục | Giá trị |
| --- | --- |
| Số Article | 29 |
| QA/type/Article | 5–10 |
| QA/type | 145–290 |
| Tổng QA | 290–580 |
| Coverage | 58 source node |

### 10.3. Split

- Split theo Article, không theo row.
- Tỷ lệ 80/10/10.
- 29 Article → khoảng 23 train / 3 val / 3 test.
- Đảm bảo:
  - Không Article nào ở 2 split.
  - Cả BLDS và HNGĐ đều có mặt trong val/test nếu có thể.
  - Nếu không thể, ghi rõ trong manifest.

---

## 11. Acceptance criteria

### 11.1. Pilot

- [ ] 5 Article, 50–100 QA.
- [ ] 100% schema valid.
- [ ] 100% citation ID valid.
- [ ] 100% `node_id` thuộc phạm vi Article/corpus hợp lệ.
- [ ] 100% `hierarchy.article` khác null và đúng metadata nguồn.
- [ ] 0 citation grouped/phantom; `used_candidate_ids` khớp tập citation.
- [ ] ≥ 90% judge PASS; human review toàn bộ pilot không có lỗi nghiêm trọng.

### 11.2. Full

- [ ] 29 Article, 290–580 QA.
- [ ] 100% source node được cover ít nhất 1 lần/type.
- [ ] 100% schema valid.
- [ ] 100% citation valid; 0 grouped/phantom.
- [ ] ≥ 95% judge PASS.
- [ ] Split không leakage.
- [ ] Manifest + report đầy đủ (generated/passed/repaired/rejected, theo qa_type & Article, coverage, retry, shortfall, review).

---

## 12. Risks & mitigation

| Risk | Ảnh hưởng | Mitigation |
| --- | --- | --- |
| Rules set nhỏ (29 Article) | Ít đa dạng | 5–10 QA/Article, nhiều intent, few-shot curated |
| Rule `PENDING_REVIEW` | QA chưa kiểm chứng | Flag metadata, human review 100% |
| LLM bịa citation | Sai grounding | Chỉ cho dùng `candidate_id`, post-process + validator |
| LLM JSON lỗi | Fail generation | `response_mime_type=application/json`, retry/repair |
| Bias template | Dataset đơn điệu | Prompt đa dạng intent, kiểm tra duplicate |
| Scenario thiếu nhất quán | Kết luận sai | Consistency check + judge |
| Cost/rate limit | Chậm, tốn | Pilot 5 Article, batch, retry/backoff |
| Answer không nhắc lại luật | Kém chất lượng | Prompt + LLM judge + human review |

---

## 13. Out of scope / future phases

- Structured `facts`, `rules`, `predicate_verification`, `condition_verification`, `rule_verification`.
- Hard negative mining (retrieval contrastive / verification).
- Multi-hop QA.
- Evaluation protocol cho CoT/direct/syllogism/verification.
- Fine-tuning chat format.
- Real-world eval set chuẩn hóa từ dữ liệu LuatVietnam.

Các phase sau sẽ bổ sung annotation trên chính dataset này mà không thay đổi schema hiện tại.

---

## 14. Commands

Chạy từ `backend/`. Cấu hình provider trong `backend/.env`.

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"

# Cài dependency generation (google-genai + openai)
pip install -e ".[generation]"
```

### 14.1. Cấu hình OpenAI

```env
LLM_PROVIDER=openai
LLM_MODEL=gpt-4o-mini
OPENAI_API_KEY=key_của_bạn
# OPENAI_BASE_URL= # dùng cho OpenRouter, DeepSeek, Groq, Ollama...

# Model reasoning mới (ví dụ gpt-6-luna) cũng dùng được:
# LLM_MODEL=gpt-6-luna
```

### 14.2. Cấu hình Gemini

```env
LLM_PROVIDER=gemini
LLM_MODEL=gemini-2.5-flash
GEMINI_API_KEY=key_của_bạn
```

### 14.3. Chạy smoke 1 Article, 1 QA, không judge

```powershell
python scripts/generate_synthetic_legal_qa.py --pilot --article-ids BLDS_2015_D586 --qa-type content --min-per-article 1 --max-per-article 1 --no-judge --output-dir data/datasets/qa/smoke
```

### 14.4. Pilot 5 Article

```powershell
python scripts/generate_synthetic_legal_qa.py --pilot --articles 5 --qa-type both --min-per-article 5 --max-per-article 10 --no-judge --output-dir data/datasets/qa/pilot_v2
```

### 14.5. Chạy toàn bộ 29 Article

```powershell
python scripts/generate_synthetic_legal_qa.py --all --qa-type both --min-per-article 5 --max-per-article 10 --no-judge --output-dir data/datasets/qa/generated
```

### 14.6. Validate

```powershell
# Không judge
python scripts/validate_synthetic_legal_qa.py --input data/datasets/qa/generated

# Có judge
python scripts/validate_synthetic_legal_qa.py --input data/datasets/qa/generated --judge
```

### 14.7. Checkpoint / resume

- Sau mỗi `Article + qa_type`, service ghi:
  - `generation_checkpoint.json`
  - `content_qa.partial.jsonl`
  - `scenario_qa.partial.jsonl`
- Chạy lại **cùng output dir + cùng cấu hình** sẽ tự bỏ qua task đã xong.
- Khi run hoàn tất, checkpoint và file `.partial.jsonl` tự xóa.
- Nếu hết quota ngày, service dừng ngay, không retry vô ích; checkpoint giữ nguyên.

### 14.8. Theo dõi log

```powershell
Get-Content logs\synthetic_qa_generation_2026-12-07.log -Wait -Tail 30
```

Log có dạng:

```text
[15/58] Bắt đầu BLDS_2015_D133 | qa_type=content
Gọi Gemini/OpenAI cho BLDS_2015_D133 | qa_type=content | lần 1/2 | candidates=2
LLM trả về 5 items cho BLDS_2015_D133 | qa_type=content | 18.4s
[15/58] Xong BLDS_2015_D133 | qa_type=content | 5 QA | 0 rejected | 0 retries | 19.1s
Đã lưu checkpoint: 15 task hoàn thành, 62 QA tạm.
```

---

## 15. Checklist tiến độ

- [x] Phase 0: Config + dependency.
- [x] Phase 1: LLM client + seed catalog.
- [x] Phase 2: Prompt + generator.
- [x] Phase 3: Validator + citation_utils + judge.
- [ ] Phase 4: Pilot 5 Article, review toàn bộ mẫu.
- [ ] Phase 5: Review + refine prompt/few-shot curated.
- [ ] Phase 6: Scale 29 Article.
- [x] Phase 7: Split + manifest + report (đầy đủ field contract §13) — đã implement, chờ chạy thực tế.
- [x] Bổ sung: OpenAI provider, checkpoint/resume, log tiến độ, fail-fast quota ngày (2026-12-07).

> Cập nhật 2026-12-07: Phase 0–3, Phase 7 và hạ tầng provider/checkpoint đã implement. Phase 4–6 cần API key còn quota và review thủ công. Gemini free tier đã từng hết 500 request/ngày; ưu tiên OpenAI hoặc chờ reset.

---

## 16. Ghi chú

- Không sửa `docs/contracts/FORMAT_GENARATED_QA.md`; schema bám theo file đó.
- **Mục 18 là bản chuẩn hiện hành** (align contract cập nhật 2026-12-06). Khi mục 1–17 mâu thuẫn với mục 18, ưu tiên mục 18.
- Logic sinh dữ liệu nằm trong `src/generation/`; `scripts/` chỉ là client gọi service, không chứa logic nghiệp vụ.
- `src/generation/synthetic_data_generation.py` hiện có chỉ giữ vai trò facade/export entrypoint.
- Không commit/push khi chưa được yêu cầu.
- Không đọc/ghi `.env`; dùng `get_settings()` và biến môi trường.

## 18. Dataset format theo contract v1.0 (cập nhật 2026-12-06)

> Mục này thay thế toàn bộ nội dung mục 18 cũ và là bản chuẩn hiện hành. Contract `docs/contracts/FORMAT_GENARATED_QA.md` (bản cập nhật 2026-12-06) là nguồn chuẩn duy nhất. Không dựa vào `final_legal_qa_civil_family.jsonl` hay bất kỳ QA đã thu thập để định nghĩa format. Khi mục 1–17 mâu thuẫn với mục này, ưu tiên mục này.

### 18.1. Thay đổi so với plan cũ (supersedes)

| Hạng mục | Plan cũ | Contract mới | Hành động |
|---|---|---|---|
| Nguồn phạm vi | Chỉ dùng node trong rules set làm candidate | Rules xác định **phạm vi Article**; candidate = Article node + Clause/Point được rule tham chiếu; không suy luận từ formalized rules | Giữ rule-ref, **không mở rộng toàn bộ subtree**; nếu chỉ có Point thì kèm text Khoản cha làm ngữ cảnh; thiếu căn cứ thì bỏ mẫu |
| Few-shot | Lấy từ `final_legal_qa_civil_family.jsonl` | Phải curated; không chọn ngẫu nhiên từ dữ liệu thô; tách `style_examples` khỏi `legal_context` | Dùng `EX01–EX06` trong contract §8 làm few-shot curated; **không** dùng QA thu thập làm chuẩn format |
| Placeholder scenario | Cấm `anh A`, `chị X`, `công ty Z` | Cho phép “tôi”, “anh A”, “người bán” nếu chủ thể rõ; không ép họ tên/địa chỉ/thời điểm; không gán vụ việc giả cho chủ thể thật | Bỏ validator reject placeholder; thay bằng check consistency chủ thể/số liệu |
| Độ sâu suy luận | Sinh `single_hop` và `multi_hop` | V10 chỉ **single-article**; `single-hop` = giới hạn single-article, **không** phải nhãn độ sâu; multi-hop benchmark ngoài phạm vi | Bỏ nhãn hop khỏi dataset/report chính; chỉ dùng phân loại nội bộ khi audit, không ghi vào QA row |
| Phân loại | Heuristic theo tên/số tiền/độ dài | Phân loại theo **mục đích hỏi**; không có nhãn `mixed` | Sửa labeling + validator: content hỏi quy định; scenario hỏi áp dụng cho tình huống cụ thể |
| `content` | Tái tạo prefix `1.`/`a)` | Backend **sao chép nguyên văn** provision từ nguồn; không rút gọn, không LLM tái tạo | Bỏ prefix reconstruction; copy `text`/`full_text` nguyên trạng |
| `hierarchy` | Derive từ `node_id` | Lấy từ metadata nguồn; `article` MUST khác null; cấp không có metadata = null; không tự tạo số | Đi ngược `parent_id` để lấy `number` thật của Part/Chapter/Section/SubSection |
| `used_candidate_ids` | Không bắt buộc khớp | MUST bằng **đúng tập** candidate ID xuất hiện trong answer, không trùng/thiếu | Thêm check equality trong post-processor |
| Validation | Deterministic + heuristic | Thêm **LLM judge** + human review; judge output schema riêng | Bổ sung `judge.py`/service bước judge, report pass/fail/unknown |
| Output | 4 file | Thêm `prompts/system_prompt.txt`, `prompts/user_prompt_template.txt` | Cập nhật service ghi prompt snapshot |
| Report | `valid/invalid/errors` | Phải ghi generated/passed/repaired/rejected, phân bố theo qa_type và Article, coverage, retry, thiếu quota, model/prompt/source version, review status | Mở rộng schema report |

### 18.2. Cấu trúc thư mục output (bắt buộc)

```text
backend/data/datasets/qa/generated/
├── content_qa.jsonl
├── scenario_qa.jsonl
├── manifest.json
├── generation_report.json
└── prompts/
    ├── system_prompt.txt
    └── user_prompt_template.txt
```

Quy tắc:
- Hai file JSONL cùng schema, UTF-8, mỗi dòng một JSON object hợp lệ, không Markdown fence, không dòng comment.
- `qa_type` của row MUST khớp file chứa row.
- Không trùng `id` toàn dataset.
- Không thêm field ngoài contract.

### 18.3. Schema QA row (chính xác)

| Field | Type | Required | Constraint |
|---|---|---|---|
| `id` | string | Yes | Duy nhất; `QA_CONTENT_000001` / `QA_SCENARIO_000001` |
| `qa_type` | enum string | Yes | `content` hoặc `scenario` |
| `category` | string | Yes | `Dân sự` hoặc `Hôn nhân - Gia đình` |
| `source` | string | Yes | `synthetic` |
| `question` | string | Yes | Không rỗng; không lẫn lời giải |
| `answer` | string | Yes | Một string hoàn chỉnh, tiếng Việt, có inline citations |
| `relevant_documents` | array | Yes | Không rỗng; duy nhất theo `document_id` |
| `relevant_laws` | array | Yes | Không rỗng; chỉ provision thực sự được cite |
| `url` | string/null | No | Synthetic mặc định `null` |
| `title` | string/null | No | Mặc định `null` |
| `collected_at_utc` | string/null | No | Mặc định `null` |
| `raw_answer` | string/null | No | Mặc định `null` |

`relevant_documents[]`:
```json
{"document_id": "BLDS_2015", "document_name": "Bộ luật Dân sự 2015"}
```

`relevant_laws[]`:
| Field | Type | Constraint |
|---|---|---|
| `citation_id` | integer | Liên tục 1..n trong một row; theo thứ tự xuất hiện lần đầu trong answer |
| `document_id` | string | Khớp corpus |
| `document_name` | string | Khớp corpus |
| `node_id` | string | Node thật, duy nhất trong row |
| `citation` | string | Đúng cấp Điều/Khoản/Điểm + tên văn bản |
| `hierarchy` | object | Đủ 7 key: `article`, `clause`, `point`, `section`, `subsection`, `part`, `chapter` |
| `content` | string | Nguyên văn provision từ nguồn; không rỗng |

Hierarchy: giá trị string hoặc null, lấy từ metadata nguồn; `article` MUST khác null. Không suy đoán từ `node_id`.

### 18.4. Phân loại QA (theo contract §3)

- Phân loại theo **mục đích hỏi**, không theo từ khóa/tên/số tiền/độ tuổi/độ dài.
- `content`: hỏi quy định, điều kiện, quyền, nghĩa vụ, phạm vi, ngoại lệ, hậu quả, trình tự, so sánh; không yêu cầu áp dụng cho một vụ việc cụ thể.
- `scenario`: có tình tiết cần đối chiếu và yêu cầu áp dụng pháp luật để kết luận cho tình huống đó (kể cả tình huống giả định hoặc thiếu dữ kiện).
- Câu vừa hỏi quy định vừa yêu cầu áp dụng vào trường hợp cụ thể → `scenario`.
- Không có nhãn `mixed`.
- V10: mỗi QA trong **một Điều** (single-article). Một Điều có thể có nhiều Khoản/Điểm và nhiều bước lập luận; **không** dùng nhãn `single_hop`/`multi_hop` trong dataset.
- Phân loại hop (nếu cần audit nội bộ) chỉ là metadata vận hành ngoài QA row: `single-article` mặc định; multi-article/multi-document ngoài phạm vi V10.

### 18.5. Citation contract (theo contract §7)

- Dạng `[n]`, n nguyên dương; nhiều căn cứ `[1][2]`.
- Không dùng `[1,2]`, `[1-3]`, footnote Markdown, URL thay citation.
- Mỗi provision một citation ID trong row; dùng lại ID khi trích lại; thứ tự cuối = thứ tự xuất hiện lần đầu.
- Cite đúng cấp: áp dụng Khoản/Điểm cụ thể → cite Khoản/Điểm; dùng toàn Điều/cấu trúc tổng thể → cite Điều. Nếu Điểm phụ thuộc câu dẫn Khoản → bổ sung căn cứ cha hoặc chọn provision đủ ngữ cảnh.
- `relevant_laws` MUST đúng tập provision được cite; không distractor, không toàn bộ candidate context.
- Mọi nhận định pháp lý phải có citation hỗ trợ thực chất; không gắn citation máy móc.
- `used_candidate_ids` (output trung gian LLM) MUST bằng đúng tập candidate ID trong answer.

### 18.6. Ví dụ QA row hợp lệ (grounded corpus)

Content QA, một căn cứ, hierarchy lấy thật từ `nodes.json`:

```json
{
  "id": "QA_CONTENT_000001",
  "qa_type": "content",
  "category": "Dân sự",
  "source": "synthetic",
  "question": "Người từ đủ mười tám tuổi trở lên gây thiệt hại cho người khác thì có phải tự bồi thường không?",
  "answer": "Theo khoản 1 Điều 586 Bộ luật Dân sự 2015, người từ đủ mười tám tuổi trở lên gây thiệt hại thì phải tự bồi thường [1]. Như vậy, khi người đã đủ mười tám tuổi gây thiệt hại, người đó phải tự chịu trách nhiệm bồi thường thiệt hại bằng tài sản của mình theo quy định [1].",
  "relevant_documents": [
    {"document_id": "BLDS_2015", "document_name": "Bộ luật Dân sự 2015"}
  ],
  "relevant_laws": [
    {
      "citation_id": 1,
      "document_id": "BLDS_2015",
      "document_name": "Bộ luật Dân sự 2015",
      "node_id": "BLDS_2015_D586_K1",
      "citation": "khoản 1 Điều 586 Bộ luật Dân sự 2015",
      "hierarchy": {
        "article": "586",
        "clause": "1",
        "point": null,
        "section": "1",
        "subsection": null,
        "part": "thứ ba",
        "chapter": "XX"
      },
      "content": "Người từ đủ mười tám tuổi trở lên gây thiệt hại thì phải tự bồi thường."
    }
  ],
  "url": null,
  "title": null,
  "collected_at_utc": null,
  "raw_answer": null
}
```

Scenario QA, tình huống giả định, cùng một căn cứ:

```json
{
  "id": "QA_SCENARIO_000001",
  "qa_type": "scenario",
  "category": "Dân sự",
  "source": "synthetic",
  "question": "Anh Nguyễn Văn Hùng 25 tuổi, trong lúc chuyển hàng đã làm vỡ cửa kính của cửa hàng anh Trần Quốc Bảo, gây thiệt hại 15 triệu đồng. Anh Hùng có phải tự bồi thường không?",
  "answer": "Theo khoản 1 Điều 586 Bộ luật Dân sự 2015, người từ đủ mười tám tuổi trở lên gây thiệt hại thì phải tự bồi thường [1]. Anh Nguyễn Văn Hùng 25 tuổi thuộc trường hợp người từ đủ mười tám tuổi trở lên; việc anh Hùng làm vỡ cửa kính của cửa hàng anh Trần Quốc Bảo gây thiệt hại 15 triệu đồng là thiệt hại do anh Hùng gây ra. Do đó, anh Hùng phải tự bồi thường thiệt hại cho anh Bảo theo quy định [1].",
  "relevant_documents": [
    {"document_id": "BLDS_2015", "document_name": "Bộ luật Dân sự 2015"}
  ],
  "relevant_laws": [
    {
      "citation_id": 1,
      "document_id": "BLDS_2015",
      "document_name": "Bộ luật Dân sự 2015",
      "node_id": "BLDS_2015_D586_K1",
      "citation": "khoản 1 Điều 586 Bộ luật Dân sự 2015",
      "hierarchy": {
        "article": "586",
        "clause": "1",
        "point": null,
        "section": "1",
        "subsection": null,
        "part": "thứ ba",
        "chapter": "XX"
      },
      "content": "Người từ đủ mười tám tuổi trở lên gây thiệt hại thì phải tự bồi thường."
    }
  ],
  "url": null,
  "title": null,
  "collected_at_utc": null,
  "raw_answer": null
}
```

Ví dụ nhiều căn cứ trong cùng Điều (D117 K1 + Điểm a/b/c): xem contract §8 EX02/EX04 và dùng đúng hierarchy thật:
- `BLDS_2015_D117_K1` → article `117`, clause `1`, part `thứ nhất`, chapter `VIII`, section/subsection null.
- `BLDS_2015_D117_K1_DIEM_A/B/C` → article `117`, clause `1`, point `a/b/c`, part `thứ nhất`, chapter `VIII`.

### 18.7. Manifest (mẫu)

```json
{
  "dataset_name": "Vietnamese Legal QA",
  "version": "1.0",
  "language": "vi",
  "schema_version": "1.0",
  "qa_types": ["content", "scenario"],
  "files": {
    "content_qa": "content_qa.jsonl",
    "scenario_qa": "scenario_qa.jsonl"
  },
  "citation_format": "[n]",
  "reasoning_mode": "natural_language",
  "source_rules": "backend/data/processed/rule_graph_context_all.json",
  "source_version": "<hash/commit>",
  "generator": {"provider": "gemini", "model": "gemini-2.5-flash", "prompt_version": "v1"},
  "counts": {"content": 0, "scenario": 0, "total": 0},
  "split": {"train_articles": [], "val_articles": [], "test_articles": []}
}
```

Manifest ghi số liệu thực tế sau validation; `source_rules` là relative path; ghi provider/model thực tế.

### 18.8. `generation_report.json` (mẫu tối thiểu)

```json
{
  "run_id": "2026-12-06T00:00:00Z",
  "generated_at_utc": "2026-12-06T00:00:00Z",
  "contract": "docs/contracts/FORMAT_GENARATED_QA.md",
  "source_version": "rule_graph_context_all.json@<hash>",
  "generator": {"provider": "gemini", "model": "gemini-2.5-flash", "temperature": 0.4, "prompt_version": "v1"},
  "requested": {"articles": [], "qa_types": ["content", "scenario"], "per_article_min": 5, "per_article_max": 10},
  "counts": {"generated": 0, "passed": 0, "repaired": 0, "rejected": 0, "content": 0, "scenario": 0, "total": 0},
  "by_article": [{"article_id": "BLDS_2015_D586", "content": 0, "scenario": 0, "status": "PASS", "shortfall": 0}],
  "provision_coverage": {"covered_node_ids": [], "uncovered_node_ids": []},
  "validation": {"deterministic_errors": {}, "judge": {"pass": 0, "fail": 0, "unknown": 0}},
  "retries": 0,
  "review": {"pilot_full_review": false, "human_reviewed": 0, "pending": 0},
  "rejected_items": [{"article_id": "", "qa_type": "", "reason": "", "raw_item": {}}]
}
```

Không dùng `generated`/quota để hợp thức hóa mẫu sai. Thiếu quota ghi `shortfall` + report.

### 18.9. Prompt snapshot (bắt buộc ghi ra file)

- `prompts/system_prompt.txt`: đúng nội dung contract §12.1.
- `prompts/user_prompt_template.txt`: đúng template contract §12.2 (placeholder `{qa_type}`, `{candidate_provisions}`, `{few_shot_examples}`, `{per_article_min}`, `{per_article_max}`).

### 18.10. Few-shot curation (theo contract §9)

- Nguồn few-shot: **EX01–EX06 trong contract §8** (đã curated, đúng citation, đúng cấu trúc).
- Không dùng `final_legal_qa_civil_family.jsonl` làm mẫu format/citation. Nếu cần tham khảo văn phong, phải làm sạch, tách khỏi legal context, và không copy vào dataset.
- 2–3 mẫu/lần, chọn theo `qa_type` và dạng nội dung; kiểm tra trùng gần nghĩa với QA mới.
- Few-shot không được dùng đồng thời làm test set độc lập.

### 18.11. Post-processing (theo contract §10.3)

1. Parse JSON trung gian, validate schema.
2. Parse toàn bộ inline citations; kiểm tra tập ID **bằng đúng** `used_candidate_ids` và thuộc candidate list.
3. Sắp xếp ID theo lần xuất hiện đầu; map sang 1..n.
4. Rewrite citation bằng **một lượt** thay token có callback (tránh collision 2→1, 1→2).
5. Tạo `relevant_laws` từ candidate gốc: copy nguyên văn `content`, metadata, hierarchy; dedupe theo `node_id`.
6. Tạo `relevant_documents` từ tập document ID đã dùng.
7. Gán `id`, `qa_type`, `source`, metadata row; validate schema cuối.
8. Chuyển row sang validator (deterministic + LLM judge). Không tự sửa nội dung pháp lý, không thêm căn cứ để hợp thức hóa answer sai.

### 18.12. Validation & acceptance (theo contract §11)

- Deterministic: JSON/field/type/ID/qa_type, citation syntax + mapping + ID liên tục + tập ID, node/document/hierarchy/content khớp corpus và phạm vi.
- Heuristic/semantic: question leakage, nội dung crawl thừa, trùng lặp, phân loại QA đúng mục đích, context sufficiency.
- LLM judge + human review: legal correctness/completeness, citation support, scenario consistency, điều kiện/ngoại lệ/dẫn chiếu, answer style.
- Judge output ngoài QA row theo schema contract §11 (`qa_type_correct`, `question_answerable`, `answer_correct`, `answer_complete`, `legal_grounding`, `citations_support_claims`, `restates_legal_content`, `exceptions_handled`, `unsupported_legal_claims`, `unsupported_scenario_details`, `issues`, `verdict`).
- `verdict` chỉ `PASS`/`FAIL`; lỗi bắt buộc → `FAIL`; không mặc định PASS khi chưa xác định.
- Pilot review toàn bộ trước khi scale; không giữ mẫu lỗi để đủ quota.

### 18.13. Thay đổi code đã thực hiện (2026-12-06, cập nhật 2026-12-07)

| File | Thay đổi | Trạng thái |
|---|---|---|
| `src/generation/seed_catalog.py` | Giữ candidate = Article node + Clause/Point được rule tham chiếu; không mở rộng subtree; kèm text Khoản cha nếu là Point; hierarchy từ parent chain | Đã implement |
| `src/generation/models.py` | Bỏ field không thuộc contract; đảm bảo `QAItem` đúng 12 field; hierarchy đủ 7 key | Đã implement |
| `src/generation/prompt_builder.py` | `PROMPT_VERSION=v2`; prompt không tham chiếu tên file/EX; nhúng rule cụ thể; render toàn bộ few-shot; bỏ hướng dẫn cite gộp; thêm yêu cầu nhiều căn cứ tách đoạn và citation từng câu | Đã implement |
| `src/generation/service.py` | Load tối đa 5 few-shot/loại; lưu snapshot `few_shot_examples.json` | Đã implement |
| `src/generation/citation_utils.py` (mới) | Parse/normalize citation `[n]`; chuẩn hóa `[1, 2]` → `[1][2]`; reject range `[1-3]`; map 1..n một lượt | Đã implement |
| `src/generation/post_processor.py` | Check `used_candidate_ids == set(citations)`; dedupe node_id; copy content nguyên văn | Đã implement |
| `src/generation/validator.py` | Bỏ reject placeholder; thêm check hierarchy/article non-null, content khớp corpus, classification purpose (heuristic), câu chứa căn cứ pháp lý nhưng thiếu citation; context sufficiency do judge đảm nhiệm | Đã implement |
| `src/generation/judge.py` (mới) | LLM judge theo schema contract §11; ghi report pass/fail/unknown | Đã implement |
| `src/generation/service.py` | Ghi `prompts/` snapshot; report đầy đủ; reject/repair; shortfall; split theo Article 80/10/10; log tiến độ từng task; checkpoint/resume sau mỗi Article + qa_type | Đã implement |
| `src/generation/llm_client.py` (mới) | `BaseLLMClient`, `GeminiClient`, `OpenAIClient`, `create_llm_client()`; throttle; retry 429 rate-limit; fail-fast 400/401/403/404 và hết credit; model reasoning dùng `max_completion_tokens`, bỏ `temperature`; timeout | Đã implement |
| `src/common/setting_config.py` | Thêm `openai_base_url`, `llm_min_request_interval_seconds`, `llm_retry_max_wait_seconds`; tăng retry mặc định | Đã implement |
| `backend/pyproject.toml` | Thêm dependency `openai>=1.0.0` | Đã implement |
| `backend/.env.example` | Thêm mẫu `LLM_PROVIDER`, `LLM_MODEL`, `OPENAI_API_KEY`, `OPENAI_BASE_URL` | Đã cập nhật |
| `src/utils/file_util.py` | Bổ sung `save_text_file` cho prompt snapshot | Đã implement |
| `backend/data/datasets/qa/few_shot_examples.json` (mới) | Few-shot curated từ contract §8; bổ sung scenario nhiều điều kiện/ngoại lệ/thiếu tình tiết (7 mẫu) | Đã cập nhật |
| `scripts/generate_synthetic_legal_qa.py` | Giữ thin client; thêm cờ `--no-judge`; docstring + `--help` có ví dụ chạy | Đã implement |
| `scripts/validate_synthetic_legal_qa.py` | Giữ thin client; thêm cờ `--judge`; docstring + `--help` có ví dụ chạy | Đã implement |

### 18.14. Hành động tiếp theo

1. Chốt contract v1.0 làm nguồn chuẩn; mục 18 này thay thế mục 18 cũ.
2. Đã implement mục 18.13, OpenAI provider, checkpoint/resume và log tiến độ (2026-12-07).
3. Chờ quota API reset hoặc cấu hình `OPENAI_API_KEY`; chạy smoke 1 Article trước.
4. Chạy pilot 5 Article, review toàn bộ; sau đó mới scale 29 Article.
5. Chỉ xuất dataset khi pass deterministic + judge; report ghi rõ reject/shortfall.
6. Không dùng `final_legal_qa_civil_family.jsonl` để định nghĩa format hay làm gold answer.

### 18.15. Runbook hiện hành (2026-12-07)

Xem mục **14. Commands** để chạy. Tóm tắt:

- Provider mặc định khuyến nghị: `openai`; fallback `gemini`.
- Cấu hình trong `backend/.env`, không hard-code.
- Chạy smoke → pilot → full; giai đoạn đầu dùng `--no-judge`.
- Mỗi task xong ghi checkpoint + `.partial.jsonl`; chạy lại cùng output dir để resume.
- Hết quota ngày → dừng ngay, giữ checkpoint; không retry vô ích.
- Theo dõi tiến độ trong `logs/synthetic_qa_generation_<date>.log`.

### 18.16. Prompt V3 (2026-12-09)

Trạng thái: `IMPLEMENTED` (2026-12-09).

Người thực hiện: AI agent. Thời gian: 2026-12-09.

Đã implement:
- `prompt_builder.py`: `PROMPT_VERSION=v3`; system/user prompt khớp contract §12.1/§12.2; tách `article_context` và `provision_context`.
- `models.py` / `post_processor.py`: nhận `applicable_provisions`, `unresolved_facts`; kiểm tra citation khớp Article + provision áp dụng; không ghi hai field này vào QA row cuối.
- `validator.py`: thêm kiểm tra question lộ căn cứ/tên văn bản, placeholder A/B/X/Y, Article không nguyên văn, citation không có nội dung, citation gộp, citation chỉ xuất hiện ở kết luận.
- `service.py`: JSON schema output V3; fingerprint checkpoint gồm `prompt_version`, `llm_provider`, `llm_model`.
- `few_shot_examples.json`: 4 mẫu V3 (2 content, 2 scenario) lấy nguyên văn từ corpus, chỉ dùng candidate ID có trong catalog.
- Chưa có kiểm tra tự động cho `VARIANT_NOT_MATERIAL` và `VARIANT_CONTEXT_MISSING`; hai trường hợp này hiện dựa vào prompt và review thủ công.

Mục này ghi nhận phiên bản prompt V3 và các thay đổi so với V2. Nội dung cũ ở các mục trước được giữ nguyên để tra cứu lịch sử; khi có xung đột, mục 18.16 này được ưu tiên.

| Nội dung | V2 | V3 |
|---|---|---|
| Nội dung Điều | Diễn giải trung thành | Nguyên văn 100%, không sửa bất kỳ chữ nào |
| Nội dung Khoản/Điểm | Có thể diễn giải | Trích nguyên văn đúng đoạn tương ứng |
| Context | `candidate_provisions` gộp Article + Khoản/Điểm | Tách `article_context` và `provision_context`; context chỉ để tra cứu, không bắt buộc cite |
| Chọn provision | Model tự do cite mọi candidate | Thêm `applicable_provisions`; chỉ cite provision thực sự áp dụng |
| Citation | Kết luận tổng hợp citation | Không thêm citation mới ở kết luận; mỗi citation phải có nội dung/áp dụng |
| Question | Chưa cấm chi tiết | Cấm số hiệu/vị trí Điều, Khoản, Điểm; cấm tên văn bản; cấm chép câu chữ luật; cấm hỏi quá chi tiết |
| Tình tiết dư | Bỏ mẫu | Giữ mẫu, nêu rõ tình tiết dư/chưa đủ căn cứ; hạn chế tối đa tình tiết dư |
| Tình huống/biến thể | Bắt buộc sinh nhiều | Ưu tiên nhiều tình huống gốc khác nhau; mỗi tình huống gốc có thể có nhiều biến thể có ý nghĩa; mỗi biến thể đổi một tình tiết pháp lý và phải làm đổi provision/kết luận/lập luận |
| Quota | Dễ bị hiểu là phải đủ | `per_article_min`/`max` là mục tiêu; thà thiếu quota còn hơn sinh mẫu rối hoặc sai |
| Placeholder | Plan cũ cho phép “anh A”, “chị B” | Cấm hoàn toàn A, B, X, Y, “ông A”, “chị B”, “công ty Y”, “tài sản Z” |

Thay đổi contract đã thực hiện:

- `docs/contracts/FORMAT_GENARATED_QA.md` §12.1: thay system prompt bằng V3.
- `docs/contracts/FORMAT_GENARATED_QA.md` §12.2: thay user prompt template bằng V3; bổ sung `applicable_provisions`, `unresolved_facts`.
- `docs/contracts/FORMAT_GENARATED_QA.md` §15: sửa bullet placeholder.

Việc cần làm khi implement:

1. `src/generation/prompt_builder.py`
   - Đặt `PROMPT_VERSION = "v3"`.
   - Tách `article_context` và `provision_context` trong user prompt.
   - Thêm rule nguyên văn Article, citation theo `applicable_provisions`, tình tiết dư, tình huống/biến thể có điều kiện.
2. `src/generation/models.py` / `post_processor.py`
   - Nhận `applicable_provisions`, `unresolved_facts` từ output sinh.
   - Không ghi hai field này vào QA row cuối.
   - `used_candidate_ids` phải bằng `{article_id} ∪ applicable_provisions`.
3. `src/generation/validator.py`
   - `ARTICLE_CONTENT_NOT_VERBATIM`: khối nguyên văn lệch `article_context.content`.
   - `QUESTION_LEAKS_BASIS`: question chứa số hiệu/vị trí Điều, Khoản, Điểm hoặc tên văn bản.
   - `CITATION_NOT_APPLICABLE`: cite node ngoài `applicable_provisions`.
   - `CITATION_WITHOUT_CONTENT`: citation không có nội dung/áp dụng.
   - `UNUSED_RELEVANT_LAW`: `relevant_laws` chứa node không dùng.
   - `UNRESOLVED_FACT_NOT_REPORTED`: có tình tiết dư nhưng answer không nêu.
   - `VARIANT_NOT_MATERIAL`: biến thể không làm đổi provision/kết luận/lập luận.
   - `VARIANT_CONTEXT_MISSING`: tình tiết thay đổi không có căn cứ trong context.
4. `src/generation/service.py`
   - Fingerprint đổi do prompt/schema mới; dùng output dir mới, không resume checkpoint V2.
   - Snapshot `prompts/system_prompt.txt` và `prompts/user_prompt_template.txt` theo V3.

Ghi chú: mục 1 và mục 6 của plan vẫn mô tả V2; mục 18.16 thay thế các mô tả prompt và quy tắc sinh tương ứng. Không cần sửa lại nội dung lịch sử.

### 18.17. Prompt V3.1 — đa dạng tình huống và raw response (2026-12-09)

Trạng thái: `IMPLEMENTED` (2026-12-09), chưa chạy generation thật.

Người thực hiện: AI agent. Thời gian: 2026-12-09.

Đã implement:
- `prompt_builder.py`: ưu tiên nhiều tình huống gốc khác nhau trước khi tạo biến thể; mỗi tình huống gốc có thể có nhiều biến thể có ý nghĩa; không dùng biến thể để lấp quota; thêm self-check phân biệt tình huống gốc và biến thể.
- `prompt_builder.py`: `applicable_provisions` gồm Điều, Khoản hoặc Điểm thực sự áp dụng.
- `service.py`: lưu toàn bộ response LLM vào `<output_dir>/raw_responses.json`; khi resume thì đọc lại file này và tiếp tục ghi nối.
- `post_processor.py`: không còn loại `applicable_provisions` chỉ vì chứa Điều.
- `docs/contracts/FORMAT_GENARATED_QA.md`: cập nhật §12.1 cho tình huống/biến thể và `applicable_provisions`; thêm §12.3 raw response log.

Chưa làm:
- Chưa chạy generation/pilot thật để kiểm tra độ đa dạng và chất lượng.
- Chưa có kiểm tra tự động phân biệt tình huống gốc với biến thể; hiện dựa vào prompt và review thủ công.
- Raw log lưu parsed response, không lưu raw text gốc nếu LLM client không trả về.

### 18.18. Prompt V3.2 — mục tiêu 2-3 tình huống, 2-4 biến thể (2026-12-09)

Trạng thái: `IMPLEMENTED` (2026-12-09), chưa chạy generation thật.

Người thực hiện: AI agent. Thời gian: 2026-12-09.

Đã implement:
- `prompt_builder.py`: thêm mục tiêu số lượng cho scenario: ưu tiên 2-3 tình huống gốc/Điều; mỗi tình huống gốc 2-4 biến thể nếu context đủ căn cứ và còn quota.
- `prompt_builder.py`: trước khi tạo tình huống gốc mới, kiểm tra các tình huống đã tạo; nếu cùng bối cảnh hoặc chủ đề pháp lý thì chỉ tạo thành biến thể.
- `prompt_builder.py`: nếu `per_article_max` không đủ, ưu tiên đủ tình huống gốc trước rồi giảm số biến thể; không đổi tên/tuổi/số tiền/ngày tháng để tạo tình huống gốc mới.
- `docs/contracts/FORMAT_GENARATED_QA.md`: cập nhật §12.1 và §12.2 với cùng mục tiêu số lượng.

Chưa làm:
- Chưa chạy pilot để xác minh model thực sự tạo nhiều tình huống gốc thay vì nhiều biến thể.
- Chưa có kiểm tra tự động đếm số tình huống gốc/biến thể.


