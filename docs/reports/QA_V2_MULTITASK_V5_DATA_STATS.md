# Thống kê dữ liệu QA V2 & Multitask v5

Ngày thống kê: 2026-12-24  
Nguồn dữ liệu:
- `backend/data/datasets/multitask/v4/`
- `backend/data/datasets/qa/v2/generated_gemini_v1_regen/scenario_qa.jsonl`
- `backend/data/datasets/qa/v2/generated_ref_exception_articles/scenario_qa.jsonl`
- `backend/data/datasets/multitask/v5/`

---

## 1. Lần sinh cũ (v4)

| Loại | Số row |
|---|---:|
| QA `content` gốc | 342 |
| QA `scenario` cũ | 335 |
| `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION` | 316 |
| `LEGAL_FACT_EXTRACTION` | 3535 |
| **Tổng v4** | **4528** |

Riêng QA cũ: `content=342`, `scenario=335`, `verification=316` → **993 row**.

---

## 2. Lần sinh mới (scenario mới)

| Nguồn | Tổng sinh | ok | warning | failed | Giữ lại | Article |
|---|---:|---:|---:|---:|---:|---:|
| `generated_gemini_v1_regen` | 2325 | 1186 | 624 | 515 | 1810 | 105 |
| `generated_ref_exception_articles` | 451 | 240 | 196 | 15 | 436 | 26 |
| **Tổng** | **2776** | **1426** | **820** | **530** | **2246** | |

- Tổng scenario mới sinh: **2776**
- Failed: **530**
- Còn dùng được: **2246**

### Lỗi failed nguồn `regen`

| Lỗi | Số row |
|---|---:|
| `UNEXPECTED_UNRESOLVED_FACTS` | 236 |
| `USED_CANDIDATE_MISMATCH` | 192 |
| `REFUSAL_HAS_CITATION` | 128 |
| `INVALID_REFUSAL_ANSWER` | 128 |
| `INVALID_METADATA_LAW_COUNT` | 128 |
| `INVALID_REFUSAL_USED_IDS` | 64 |
| `ANSWER_MISSING_FULL_CITATION` | 61 |
| `MISSING_CITATIONS` | 8 |

### Lỗi failed nguồn `ref_exc`

| Lỗi | Số row |
|---|---:|
| `ANSWER_MISSING_FULL_CITATION` | 17 |
| `QUESTION_HAS_PROVISION_REF` | 3 |
| `REFERENCE_MISSING_CITATIONS` | 2 |
| `USED_CANDIDATE_MISMATCH` | 1 |

---

## 3. Dataset v5 sau khi gộp

| Thành phần | Số row |
|---|---:|
| Fact extraction (v4) | 3535 |
| QA content cũ (v4) | 342 |
| QA verification (v4) | 316 |
| Scenario mới (2 nguồn, đã bỏ failed) | 2246 |
| **Tổng v5** | **6439** |

Scenario cũ 335 row đã bị loại khỏi v5, chỉ còn ở v4.

### Phân bố task v5

| Task | Số row |
|---|---:|
| `LEGAL_FACT_EXTRACTION` | 3535 |
| `LEGAL_QUESTION_ANSWERING` | 2588 |
| `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION` | 316 |

### Phân bố split v5

| Split | Số row |
|---|---:|
| train | 5183 |
| val | 557 |
| test | 699 |

### `LEGAL_QUESTION_ANSWERING` (2588 row)

- `qa_type=content` cũ: **342** (`source=synthetic`)
- `qa_type=scenario` mới: **2246** (`source=synthetic_v2`)
- Category: `Dân sự=1865`, `Hôn nhân - Gia đình=723`
- Split: `train=2064`, `val=221`, `test=303`
- Scenario mới: 105 Article; row/Article min 3, max 56
- `relevant_laws` trung bình 2.81 law/row, min 1, max 10

#### Scenario theo variant

| Variant (`row_type`) | Số row |
|---|---:|
| `PHAN_THUC` | 1114 |
| `DU_DIEU_KIEN` | 406 |
| `KHONG_CO_CAN_CU` | 309 |
| `THIEU_DU_KIEN` | 150 |
| `THAM_CHIEU` | 101 |
| `NGOAI_LE_TRONG_DIEU` | 71 |
| `TINH_TIET_DU` | 62 |
| `NGOAI_LE_DIEU_KHAC` | 33 |

#### Scenario theo reasoning

| Reasoning | Số row |
|---|---:|
| `1_hop` | 1588 |
| `multi_hop` | 349 |
| `no_basis_refusal` | 309 |

#### Split scenario mới

| Split | Số row |
|---|---:|
| train | 1790 |
| val | 190 |
| test | 266 |

Row ngoại lệ: **104** (`NGOAI_LE_TRONG_DIEU=71`, `NGOAI_LE_DIEU_KHAC=33`)  
Split ngoại lệ: `train=84`, `val=11`, `test=9`.

### `LEGAL_FACT_EXTRACTION` (3535 row)

- `row_type=original`: 323
- `row_type=variant`: 3212
- 29 Article
- Split: `train=2864`, `val=308`, `test=363`

### `LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION` (316 row)

- `qa_type=scenario`, `source=synthetic`
- 28 Article
- Split: `train=255`, `val=28`, `test=33`

---

## 4. File output v5

```text
backend/data/datasets/multitask/v5/
├── all_rows.jsonl                    # 6439
├── legal_qa.jsonl                    # 2588
├── fact_extraction.jsonl             # 3535
├── legal_qa_with_verification.jsonl  # 316
├── schema.json
└── eda_report.json
```

Validation: 0 lỗi; không trùng `row_id`; `messages` đủ 3 role; `output = answers.original = messages[2].content`; exception có mặt ở cả train/val/test.
