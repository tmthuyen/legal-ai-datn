# V27 — Dựng context Article được chọn cho QA thường (flatten con cháu + ngoại lệ/tham chiếu)

> Trạng thái: **Hoàn thành**
> Người thực hiện: agent
> Cập nhật: 2026-12-22
> Module liên quan: `backend/scripts/build_selected_article_context.py`, `backend/data/public/cac_dieu_luat_lua_chon.json`, `backend/data/processed/{nodes,relations}.json`, `backend/data/rules/*.json`, output `backend/data/processed/qa_selected_article_context.json`
> Phạm vi: Chỉ dựng file context cho QA thường. Chưa sửa prompt, chưa sinh dataset, chưa đụng fact extraction/verification.

---

## 1. Mục tiêu

Tạo trước một file context đầy đủ cho 239 Điều được chọn trong `cac_dieu_luat_lua_chon.json`, gồm:

1. Article chính được chọn.
2. Toàn bộ `Clause`/`Point` con cháu của Article (flatten theo `parent_id`).
3. Các node ngoại lệ (`EXCEPTION_REFERENCE`) và node tham chiếu (`RELATED_PROVISION`, `PREREQUISITE_CONDITION`, `CONSEQUENCE_OF_VIOLATION`, `REQUIRES_STATUTORY_GROUND`) từ rules mới trong `data/rules/*.json`.
4. Các node được tham chiếu qua graph relations (`REFERENCES`, `IMPLEMENTS`, `INTERPRETED_BY`) từ node trung tâm hoặc con cháu của nó.
5. Nếu node được kéo vào là `Article` thì flatten tiếp con cháu của Article đó, gắn role `exception` hoặc `reference`.
6. Thống kê số Điều resolve được/không resolve được, số node primary/exception/reference, số rule liên quan, số node link bị thiếu.

Nguyên tắc:

- Resolve Article theo `nodes.json` bằng `document_id + type + number`, không tự ghép `node_id` bằng tay.
- Đọc trực tiếp toàn bộ `data/rules/*.json` (55 rules hiện tại), không dùng `rule_graph_context_all.json` đang stale (45 rules).
- Mở rộng 1 hop exception/reference; không BFS vô hạn.
- Không sửa dataset QA, không sinh QA, không sửa prompt trong bước này.

---

## 2. Input / Output

### Input mặc định

- `backend/data/public/cac_dieu_luat_lua_chon.json`
- `backend/data/processed/nodes.json`
- `backend/data/processed/relations.json`
- `backend/data/rules/*.json`
- `backend/data/documents_config.json` (map tên văn bản trong selection → `document_id`)

### Output mặc định

```text
backend/data/processed/qa_selected_article_context.json
```

Cấu trúc:

```json
{
  "generated_at": "...",
  "sources": {...},
  "stats": {
    "selected_articles": 239,
    "resolved_articles": 0,
    "missing_articles": [],
    "total_primary_nodes": 0,
    "total_exception_relations": 0,
    "total_exception_nodes": 0,
    "total_reference_relations": 0,
    "total_reference_nodes": 0,
    "total_related_rules": 0,
    "missing_link_nodes": []
  },
  "articles": [
    {
      "article_id": "...",
      "document_id": "...",
      "document_name": "...",
      "article_number": 21,
      "display": "Điều 21",
      "topic": "...",
      "description": "...",
      "primary": {
        "tree": [],
        "nodes": []
      },
      "exception_context": [],
      "reference_context": [],
      "related_rules": []
    }
  ]
}
```

Mỗi entry `exception_context` / `reference_context` gồm:

```json
{
  "root_node_id": "...",
  "role": "exception | reference",
  "relation": "EXCEPTION_REFERENCE | RELATED_PROVISION | REFERENCES | ...",
  "linked_from_node_id": "...",
  "rule_id": "... | null",
  "target_rule_id": "... | null",
  "note": "...",
  "nodes": []
}
```

Trong đó `nodes[]` là node gốc + toàn bộ con cháu (nếu root là Article).

---

## 3. Thuật toán

### Phase 1 — Load và index dữ liệu

1. Load selection, documents config, nodes, relations, rules.
2. Map `document_name` trong selection → `document_id` bằng `document_id`, `ten_van_ban`, alias, hoặc `so_hieu` xuất hiện trong tên.
3. Index Article theo `(document_id, article_number)`.
4. Build `children_by_parent` từ `parent_id` của nodes.
5. Build `node_to_article` bằng cách đi ngược `parent_id` tới Article gần nhất.
6. Parse rule list từ mọi file `data/rules/*.json`; hỗ trợ cả dạng rule object trực tiếp và `{"rule": ...}`.

### Phase 2 — Resolve 239 Article

Với từng entry trong selection:

1. Parse số Điều từ `"Điều 21"` → `21`.
2. Tìm Article node theo `(document_id, 21)`.
3. Nếu không có → ghi vào `missing_articles`, tiếp tục.
4. Nếu có → tạo record article với metadata `topic`, `description`, `display`.

### Phase 3 — Flatten con cháu

1. Duyệt đệ quy `children_by_parent` từ Article node.
2. Tạo `tree` (có `children` lồng nhau) và `nodes` (flat list) cho `primary`.
3. Sort con theo loại (`Clause` trước `Point`), số/điểm tăng dần.
4. Mỗi node chuẩn hóa gồm: `node_id`, `document_id`, `type`, `number`, `title`, `parent_id`, `text`, `full_text`, `content`, `citation`.

### Phase 4 — Gom exception/reference từ rules

1. Với từng rule, xác định các Article sở hữu từ `rule.source.node_ids` qua `node_to_article`.
2. Với Article nằm trong selected set:
   - Ghi rule summary vào `related_rules` (dedupe theo `rule_id`).
   - Duyệt `rule.links`:
     - `EXCEPTION_REFERENCE` → role `exception`.
     - `RELATED_PROVISION`, `PREREQUISITE_CONDITION`, `CONSEQUENCE_OF_VIOLATION`, `REQUIRES_STATUTORY_GROUND` → role `reference`.
   - Lấy node đích từ `link.source_node_id`.
   - Bỏ qua nếu node đích đã nằm trong `primary` của Article hiện tại.
   - Nếu node đích là Article → flatten con cháu của Article đó vào `nodes[]`.
   - Gắn metadata: `linked_from_node_id`, `rule_id`, `target_rule_id`, `relation`, `note`.
3. Dedupe theo `(role, relation, root_node_id, linked_from_node_id, rule_id, target_rule_id)`.

### Phase 5 — Gom reference từ graph relations

1. Duyệt `relations.json`, bỏ qua `CONTAINS`.
2. Nếu `source_id` thuộc `primary` (Article hoặc con cháu) và `target_id` tồn tại trong nodes:
   - Bỏ qua nếu `target_id` đã nằm trong `primary`.
   - Thêm vào `reference_context` với `relation = type`, `linked_from_node_id = source_id`, `note = evidence`.
   - Nếu target là Article → flatten con cháu vào `nodes[]`.

### Phase 6 — Ghi output + thống kê

1. Tính stats.
2. Ghi JSON UTF-8 `ensure_ascii=False`, indent 2.
3. In log tóm tắt số liệu và danh sách `missing_articles` (nếu có).

---

## 4. Task checklist

- [x] Tạo `backend/scripts/build_selected_article_context.py` với CLI args và docstring đầy đủ.
- [x] Resolve document name → `document_id` từ `documents_config.json` (kèm fallback mapping 2 văn bản).
- [x] Resolve 239 Article, flatten `Clause`/`Point`.
- [x] Load rules mới từ `data/rules/*.json`, gom exception/reference links.
- [x] Gom `REFERENCES`/`IMPLEMENTS`/`INTERPRETED_BY` từ `relations.json`.
- [x] Flatten con cháu cho target Article.
- [x] Xuất `data/processed/qa_selected_article_context.json`.
- [x] Chạy script `scripts/build_selected_article_context.py`, xác nhận không lỗi và 239/239 Article resolve.
- [x] Cập nhật kết quả thực tế vào plan.

---

## 5. Not Doing

- Không sửa `prompt_builder.py`, `service.py`, `seed_catalog.py` trong bước này.
- Không sinh QA mới, không sửa dataset QA hiện có.
- Không đụng fact extraction, QA verification, notebook training/serving.
- Không viết/sửa test.
- Không commit/push.

---

## 6. Kết quả thực tế

Đã chạy `python scripts/build_selected_article_context.py` (không chạy test):

```text
selected_articles: 239
resolved_articles: 239
missing_articles: []
rule_count: 55
total_primary_nodes: 1032
total_exception_relations: 5
total_exception_nodes: 5
total_reference_relations: 156
total_reference_nodes: 686
total_related_rules: 26
missing_link_nodes: []
```

Output: `backend/data/processed/qa_selected_article_context.json`.

Ghi chú: exception/reference chỉ xuất hiện ở các Article được chọn có rule link hoặc graph relation tương ứng; ví dụ `BLDS_2015_D122` có 2 ngoại lệ (Điều 129) và 4 tham chiếu (Điều 117, Điều 133); `LUAT_HNGD_2014_D74` có 3 ngoại lệ (Điều 599) và 1 tham chiếu (Điều 586).
