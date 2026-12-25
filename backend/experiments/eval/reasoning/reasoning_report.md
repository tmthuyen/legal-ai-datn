# Báo cáo suy luận QA

> Ghi chú: đã loại row dư `source_id = 95cea8f41201fe11` khỏi tập verification. Tập verification còn đúng 66 row = 33 non-verification + 33 verification.

## 1. Dataset scenario

| Dataset | Nhóm         |    Train |     Val |    Test |     Tổng |
| ------- | ------------ | -------: | ------: | ------: | -------: |
| V3      | QA thường    |      269 |      32 |      34 |      335 |
| V3      | Verification |      255 |      28 |      33 |      316 |
| V3      | **Tổng**     |  **524** |  **60** |  **67** |  **651** |
| V5      | Scenario mới |     1790 |     190 |     266 |     2246 |
| V5      | Verification |      255 |      28 |      33 |      316 |
| V5      | **Tổng**     | **2045** | **218** | **299** | **2562** |

## 2. BLEU / ROUGE / BERTScore

| Type                 | Mode       | Task                                       | Count | ROUGE-1 | ROUGE-2 | ROUGE-L |    BLEU | BERT P | BERT R | BERT F1 |
| -------------------- | ---------- | ------------------------------------------ | ----: | ------: | ------: | ------: | ------: | -----: | -----: | ------: |
| without_verification | sequential | LEGAL_QUESTION_ANSWERING                   |    33 |  0.9003 |  0.8209 |  0.8085 | 73.6292 | 0.9695 | 0.9604 |  0.9649 |
| with_verification    | sequential | LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION |    33 |  0.7765 |  0.6553 |  0.6251 | 51.0437 | 0.9397 | 0.9281 |  0.9337 |
| variant              | batch      | LEGAL_QUESTION_ANSWERING                   |   303 |  0.8334 |  0.7285 |  0.7288 | 59.8979 | 0.9537 | 0.9508 |  0.9521 |
| with_verification    | batch      | LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION |    33 |  0.7828 |  0.6570 |  0.6296 | 49.8759 | 0.9400 | 0.9264 |  0.9330 |

## 3. Overall LLM Judge

| Nhóm                 |   N | PASS | FAIL | Pass rate | Faithfulness | Answer Relevance | Reasoning Acc | Citation Recall |
| -------------------- | --: | ---: | ---: | --------: | -----------: | ---------------: | ------------: | --------------: |
| V3 non-verification  |  33 |   17 |   16 |    0.5152 |       0.9103 |           0.9040 |        0.6364 |          0.9182 |
| V3 verification      |  33 |   18 |   15 |    0.5455 |       0.8730 |           0.9091 |        0.6364 |          0.8369 |
| V3 verification tổng |  66 |   35 |   31 |    0.5303 |       0.8916 |           0.9066 |        0.6364 |          0.8775 |
| V5 variant           | 266 |   99 |  167 |    0.3722 |       0.7711 |           0.8130 |        0.5752 |          0.9039 |

Ghi chú: Citation Recall của V5 variant tính trên 224 row có citation trong gold; 42 row refusal không có gold citation.

## 4. Subset LLM Judge

| Subset        | Nhóm                    |   N | PASS | Pass rate | Faithfulness | Answer Relevance |                        Target Acc |
| ------------- | ----------------------- | --: | ---: | --------: | -----------: | ---------------: | --------------------------------: |
| Multi-hop     | V3 verification (chuẩn) |  14 |    6 |    0.4286 |       0.8393 |           0.7857 |          `multi_hop_valid=0.5000` |
| Multi-hop     | V3 non-verification     |  14 |    6 |    0.4286 |       0.8528 |           0.9167 |          `multi_hop_valid=0.3571` |
| Exception     | V3 verification (chuẩn) |  12 |    7 |    0.5833 |       0.8792 |           0.7917 |        `exception_handled=0.8333` |
| Exception     | V3 non-verification     |  12 |    6 |    0.5000 |       0.8764 |           1.0000 |        `exception_handled=0.5000` |
| Missing facts | V3 verification (chuẩn) |  10 |    2 |    0.2000 |       0.7883 |           0.7500 | `missing_facts_identified=0.7000` |
| Missing facts | V3 non-verification     |  10 |    2 |    0.2000 |       0.8572 |           0.8833 | `missing_facts_identified=0.1000` |
| Multi-hop     | V5 variant              |  18 |    5 |    0.2778 |       0.7348 |           0.7407 |          `multi_hop_valid=0.1667` |
| Exception     | V5 variant              |   9 |    5 |    0.5556 |       0.8796 |           0.9444 |        `exception_handled=0.5556` |
| Missing facts | V5 variant              |  11 |    4 |    0.3636 |       0.7136 |           0.8106 | `missing_facts_identified=0.5455` |
| Refusal       | V5 variant              |  42 |   14 |    0.3333 |       0.9603 |           0.4167 |          `refusal_correct=0.9524` |

## 5. Đánh giá theo 6 metric cuối cùng

### Cách tính

- **Faithfulness** = trung bình `supported_claims / total_claims` của từng item.
- **Citation Recall** = trung bình `|citation_id(pred) ∩ citation_id(gold)| / |citation_id(gold)|` trên các row có citation trong gold.
- **Reasoning Accuracy** = số row có `answer_correct = true` / tổng số row.
- **Abstention Accuracy** = số row abstain-expected trả refusal đúng / tổng số row abstain-expected.
  - V3: dùng các row judge `no_basis = true`, đếm `refusal_correct = true`.
  - V5: dùng `row_type = KHONG_CO_CAN_CU`, đếm exact refusal.
- **Multi-hop Reasoning Accuracy** = số row `multi_hop_valid = true` / số row `requires_multi_hop = true`.
  - V3 dùng 14 `source_id` chuẩn của verification cho cả hai nhóm.
  - V5 dùng 18 row `is_multi_hop`.
- **Exception Reasoning Accuracy** = số row `exception_handled = true` / số row `has_exception = true`.
  - V3 dùng 12 `source_id` chuẩn của verification cho cả hai nhóm.
  - V5 dùng 9 row `is_exception`.
- V5 variant: 42 row refusal không có gold citation nên Citation Recall tính trên 224 row còn lại; False Abstention Rate = `0/224`.

### Bảng 6 metric

| Metric | V3 non-verification | V3 verification | V5 variant |
|---|---:|---:|---:|
| Faithfulness | 0.9103 | 0.8730 | 0.7711 |
| Citation Recall | 0.9182 | 0.8369 | 0.9039 |
| Reasoning Accuracy | 0.6364 (21/33) | 0.6364 (21/33) | 0.5752 (153/266) |
| Abstention Accuracy | 0.0000 (0/3) | 0.3333 (1/3) | 0.9762 (41/42) |
| Multi-hop Reasoning Accuracy | 0.3571 (5/14) | 0.5000 (7/14) | 0.1667 (3/18) |
| Exception Reasoning Accuracy | 0.5000 (6/12) | 0.8333 (10/12) | 0.5556 (5/9) |

Ghi chú thêm:
- V5 variant `missing_facts_identified = 6/11 = 0.5455`.
- V5 variant `refusal_correct` theo judge = `40/42 = 0.9524`; exact refusal = `41/42 = 0.9762`.
- V5 variant False Abstention Rate = `0/224 = 0.0000`.
