# H??ng d?n run ? Fact extraction dataset generation

## 1. M?i tr??ng

```powershell
cd backend
.\.venv\Scripts\activate
$env:PYTHONIOENCODING="utf-8"
```

## 2. M? notebook

```powershell
jupyter notebook notebooks\12_fact_extraction_dataset_generation.ipynb
```

## 3. Tham s?

Cell c?u h?nh:

```python
ARTICLE_IDS = []
N_VARIANTS = 10
MAX_SOURCE_ROWS = None
FORCE_RERUN = False
FACT_MAX_RETRIES = 2
ANSWER_MAX_RETRIES = 2
RETRY_ON_GROUNDING = True
```

| Tham s? | ? ngh?a |
|---|---|
| `ARTICLE_IDS` | Danh s?ch Article c?n sinh scenario. R?ng = t?t c? 29 Article. Content rows lu?n ???c g?p to?n b?, kh?ng ph? thu?c tham s? n?y. |
| `N_VARIANTS` | S? bi?n th? m?i scenario g?c. M?c ??nh 10. |
| `MAX_SOURCE_ROWS` | Gi?i h?n s? scenario g?c. `None` = kh?ng gi?i h?n. Ch? ?p d?ng cho scenario, kh?ng ?p d?ng content. |
| `FORCE_RERUN` | `False` = skip row ?? c? output; `True` = ch?y l?i v? ghi ??. |
| `FACT_MAX_RETRIES` | S? l?n retry cho call fact. T?ng attempt = `FACT_MAX_RETRIES + 1`. |
| `ANSWER_MAX_RETRIES` | S? l?n retry cho call answer. T?ng attempt = `ANSWER_MAX_RETRIES + 1`. |
| `RETRY_ON_GROUNDING` | `True` = evidence sai th? retry; `False` = drop fact v? ??a v?o missing. |

## 4. V? d? truy?n tham s?

Pilot 3 Article:

```python
ARTICLE_IDS = [
    "BLDS_2015_D586",
    "BLDS_2015_D117",
    "LUAT_HNGD_2014_D8",
]
N_VARIANTS = 10
MAX_SOURCE_ROWS = None
FORCE_RERUN = False
```

Ch?y th? 2 scenario ??u:

```python
ARTICLE_IDS = []
N_VARIANTS = 2
MAX_SOURCE_ROWS = 2
FORCE_RERUN = True
```

Ch?y to?n b? 29 Article:

```python
ARTICLE_IDS = []
N_VARIANTS = 10
MAX_SOURCE_ROWS = None
FORCE_RERUN = False
```

## 5. Th? t? ch?y cell

1. Cell import + config.
2. Cell kh?i t?o `pipeline`.
3. Phase 1 ? collect rules.
4. Phase 2 ? extract facts + sinh bi?n th?.
5. Phase 3 ? verify row g?c.
6. Phase 4 ? sinh answer + merge.
7. Cell report.

M?i phase ghi output ri?ng. C? th? d?ng, ki?m tra file, r?i ch?y ti?p phase sau.

## 6. Output

```text
backend/data/datasets/fact_extraction/
??? variants.json
??? all_rows.jsonl
??? fact_extraction_calls.json
??? answer_with_verification_calls.json
??? step1_all_rows_base.jsonl
??? step3_verification.jsonl
??? reports/
    ??? run_summary.json
    ??? planned_calls.json
    ??? progress.json
```

## 7. Danh s?ch 29 Article

| Article ID | Scenario | Content | Split |
|---|---:|---:|---|
| `BLDS_2015_D117` | 13 | 14 | test |
| `BLDS_2015_D122` | 8 | 14 | train |
| `BLDS_2015_D123` | 14 | 13 | train |
| `BLDS_2015_D124` | 14 | 9 | test |
| `BLDS_2015_D126` | 14 | 12 | train |
| `BLDS_2015_D127` | 7 | 15 | train |
| `BLDS_2015_D131` | 12 | 14 | train |
| `BLDS_2015_D133` | 7 | 8 | val |
| `BLDS_2015_D236` | 14 | 9 | val |
| `BLDS_2015_D254` | 14 | 14 | train |
| `BLDS_2015_D328` | 7 | 10 | train |
| `BLDS_2015_D418` | 14 | 9 | train |
| `BLDS_2015_D584` | 14 | 11 | train |
| `BLDS_2015_D585` | 12 | 9 | train |
| `BLDS_2015_D586` | 14 | 12 | train |
| `BLDS_2015_D600` | 7 | 10 | train |
| `BLDS_2015_D601` | 14 | 19 | train |
| `BLDS_2015_D603` | 15 | 14 | train |
| `BLDS_2015_D611` | 8 | 14 | train |
| `BLDS_2015_D620` | 9 | 9 | train |
| `BLDS_2015_D621` | 7 | 14 | test |
| `BLDS_2015_D644` | 16 | 8 | train |
| `BLDS_2015_D651` | 10 | 14 | train |
| `BLDS_2015_D652` | 11 | 14 | val |
| `LUAT_HNGD_2014_D24` | 10 | 8 | train |
| `LUAT_HNGD_2014_D35` | 14 | 12 | train |
| `LUAT_HNGD_2014_D5` | 14 | 10 | train |
| `LUAT_HNGD_2014_D74` | 7 | 9 | train |
| `LUAT_HNGD_2014_D8` | 15 | 14 | train |

T?ng: 335 scenario, 342 content.

## 8. L?u ?

- `ARTICLE_IDS` ch? l?c scenario. Content rows lu?n ???c g?p to?n b? v?o `all_rows.jsonl`.
- Phase 2 t?n token nh?t: m?i scenario g?i LLM m?t l?n ?? tr? v? facts g?c + N bi?n th?.
- Phase 4 ch? g?i LLM cho row g?c c? rules + verification results.
- Bi?n th? kh?ng g?i verify, kh?ng g?i answer.
- M?i call LLM accepted/rejected ??u ???c l?u v?o 2 file call log.
- Kh?ng commit/push n?u ch?a ???c y?u c?u.
