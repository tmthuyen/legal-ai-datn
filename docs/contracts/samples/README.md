# Format mẫu QA row

Thư mục này chứa artifact định dạng cho synthetic Legal QA theo contract
`docs/contracts/FORMAT_GENARATED_QA.md` (schema `1.0`).

| File | Mô tả |
|---|---|
| `legalai_qa_row.schema.json` | JSON Schema cho một QA row (12 field) |
| `legalai_qa_samples.jsonl` | 3 QA row hợp lệ: 2 `content`, 1 `scenario` |

Các mẫu dùng đúng phạm vi rule-ref hiện tại:

- `BLDS_2015_D586` chỉ có candidate `K2` (không có `K1`).
- `BLDS_2015_D117` gồm Article + `K1`, điểm `a/b/c`, `K2`.
- Citation dạng `[n]`, không dùng `[1, 2]` hoặc `[1-3]`.
- `relevant_laws[].content` là nguyên văn node nguồn.
- `used_candidate_ids` chỉ dùng trong output thô của LLM, không có trong QA row cuối.

Chạy kiểm tra lại mẫu:

```powershell
cd backend
$env:PYTHONIOENCODING="utf-8"
.\.venv\Scripts\python.exe -c "import json, jsonschema; from pathlib import Path; schema=json.loads(Path('../docs/contracts/samples/legalai_qa_row.schema.json').read_text(encoding='utf-8')); rows=[json.loads(x) for x in Path('../docs/contracts/samples/legalai_qa_samples.jsonl').read_text(encoding='utf-8').splitlines() if x.strip()]; [jsonschema.validate(r, schema) for r in rows]; print('OK', len(rows))"
```

Dataset sinh thật nằm ở `backend/data/datasets/qa/generated/` và không commit.
Các file đang có trong thư mục đó là output cũ, cần chạy lại pilot để thay thế.
