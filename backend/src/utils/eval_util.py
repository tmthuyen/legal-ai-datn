"""Đánh giá kết quả trích xuất fact theo exact match, type và evidence."""

import json
import re
import unicodedata
from collections import Counter
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from statistics import mean
from typing import Optional

from src.utils.file_util import FileUtil


def normalize_text(text: object) -> str:
    """Chuẩn hoá text để so khớp evidence.

    Args:
        text: Giá trị cần chuẩn hoá.

    Returns:
        str: Text đã chuẩn hoá NFC, lowercase và gộp khoảng trắng.
    """
    value = unicodedata.normalize("NFC", str(text or "")).lower()
    return re.sub(r"\s+", " ", value).strip()


def parse_bool_value(value: object) -> tuple[bool, bool]:
    """Chuẩn hoá giá trị fact về bool.

    Args:
        value: Giá trị gốc từ JSON.

    Returns:
        tuple[bool, bool]: Giá trị bool và cờ cho biết kiểu gốc có hợp lệ.
    """
    if isinstance(value, bool):
        return value, True
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "false"}:
            return lowered == "true", False
    return bool(value), False


def parse_facts(raw: object) -> list[dict[str, object]]:
    """Parse danh sách fact từ JSON object hoặc JSON string.

    Args:
        raw: Giá trị gold/pred dạng dict, list hoặc string JSON.

    Returns:
        list[dict[str, object]]: Danh sách fact đã chuẩn hoá.
    """
    data = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return []
    if isinstance(data, dict):
        facts = data.get("facts", [])
    elif isinstance(data, list):
        facts = data
    else:
        return []
    if not isinstance(facts, list):
        return []

    normalized: list[dict[str, object]] = []
    for fact in facts:
        if not isinstance(fact, dict):
            continue
        value, value_is_bool = parse_bool_value(fact.get("value"))
        predicate = str(fact.get("predicate") or "").strip()
        evidence = str(fact.get("evidence") or "")
        normalized.append(
            {
                "predicate": predicate,
                "value": value,
                "value_is_bool": value_is_bool,
                "evidence": evidence,
            }
        )
    return normalized


def safe_ratio(numerator: float, denominator: float) -> float:
    """Tính tỷ lệ an toàn, trả 0.0 khi mẫu số bằng 0.

    Args:
        numerator: Tử số.
        denominator: Mẫu số.

    Returns:
        float: Tỷ lệ đã làm tròn 4 chữ số.
    """
    if denominator == 0:
        return 0.0
    return round(float(numerator) / float(denominator), 4)


def f1_score(precision: float, recall: float) -> float:
    """Tính F1 từ precision và recall.

    Args:
        precision: Precision.
        recall: Recall.

    Returns:
        float: F1 đã làm tròn 4 chữ số.
    """
    if precision + recall == 0:
        return 0.0
    return round(2 * precision * recall / (precision + recall), 4)


def evidence_similarity(gold: str, pred: str) -> float:
    """Tính độ tương đồng evidence giữa gold và pred.

    Args:
        gold: Evidence gold.
        pred: Evidence dự đoán.

    Returns:
        float: Điểm tương đồng trong [0, 1].
    """
    a = normalize_text(gold)
    b = normalize_text(pred)
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return round(SequenceMatcher(None, a, b).ratio(), 4)


class FactEvaluator:
    """Tính metric đánh giá fact extraction trên file prediction JSONL."""

    def __init__(
        self,
        prediction_file: Path,
        report_file: Optional[Path] = None,
    ) -> None:
        """Khởi tạo evaluator.

        Args:
            prediction_file: File JSONL chứa prediction và gold.
            report_file: File JSON report đầu ra.
        """
        self.prediction_file = Path(prediction_file)
        self.report_file = Path(report_file) if report_file else None
        self.rows = FileUtil.load_jsonl_file(file_path=self.prediction_file)

    def evaluate(self) -> dict[str, object]:
        """Chạy đánh giá và trả về report JSON.

        Returns:
            dict[str, object]: Report tổng hợp.
        """
        gold_predicates = {
            fact["predicate"]
            for row in self.rows
            for fact in parse_facts(row.get("gold"))
        }
        all_predicates = set(gold_predicates)
        for row in self.rows:
            all_predicates.update(
                fact["predicate"] for fact in parse_facts(row.get("pred"))
            )

        row_details: list[dict[str, object]] = []
        predicate_stats: dict[str, Counter] = {
            predicate: Counter() for predicate in sorted(all_predicates)
        }

        total_tp = total_fp = total_fn = 0
        total_gold = total_pred = 0
        total_value_flip = 0
        total_pred_facts = 0
        valid_predicate_count = 0
        bool_value_count = 0
        evidence_in_input_raw = 0
        evidence_in_input_norm = 0
        evidence_pairs = 0
        evidence_similarity_total = 0.0
        evidence_exact_total = 0

        for row in self.rows:
            input_text = str(row.get("input") or "")
            normalized_input = normalize_text(input_text)
            gold_facts = parse_facts(row.get("gold"))
            pred_facts = parse_facts(row.get("pred"))

            gold_map = {f["predicate"]: f for f in gold_facts}
            pred_map = {f["predicate"]: f for f in pred_facts}
            gold_keys = {(p, f["value"]) for p, f in gold_map.items()}
            pred_keys = {(p, f["value"]) for p, f in pred_map.items()}

            tp = len(gold_keys & pred_keys)
            fp = len(pred_keys - gold_keys)
            fn = len(gold_keys - pred_keys)
            gold_count = len(gold_facts)
            pred_count = len(pred_facts)
            exact_match = int(gold_keys == pred_keys)

            total_tp += tp
            total_fp += fp
            total_fn += fn
            total_gold += gold_count
            total_pred += pred_count

            row_value_flips = 0
            for predicate in sorted(set(gold_map) & set(pred_map)):
                gold_fact = gold_map[predicate]
                pred_fact = pred_map[predicate]
                predicate_stats[predicate]["gold"] += 1
                predicate_stats[predicate]["pred"] += 1
                if gold_fact["value"] == pred_fact["value"]:
                    predicate_stats[predicate]["tp"] += 1
                    evidence_pairs += 1
                    similarity = evidence_similarity(
                        str(gold_fact["evidence"]), str(pred_fact["evidence"])
                    )
                    evidence_similarity_total += similarity
                    evidence_exact_total += int(
                        normalize_text(gold_fact["evidence"])
                        == normalize_text(pred_fact["evidence"])
                    )
                else:
                    predicate_stats[predicate]["value_flip"] += 1
                    row_value_flips += 1
                    total_value_flip += 1
            for predicate in gold_map:
                if predicate not in pred_map:
                    predicate_stats[predicate]["gold"] += 1
                    predicate_stats[predicate]["fn"] += 1
            for predicate in pred_map:
                if predicate not in gold_map:
                    predicate_stats[predicate]["pred"] += 1
                    predicate_stats[predicate]["fp"] += 1

            for fact in pred_facts:
                total_pred_facts += 1
                valid_predicate_count += int(fact["predicate"] in gold_predicates)
                bool_value_count += int(bool(fact["value_is_bool"]))
                evidence = str(fact["evidence"])
                evidence_in_input_raw += int(
                    bool(evidence) and evidence in input_text
                )
                evidence_in_input_norm += int(
                    bool(evidence)
                    and normalize_text(evidence) in normalized_input
                )

            row_precision = (
                1.0
                if pred_count == 0 and gold_count == 0
                else safe_ratio(tp, pred_count)
            )
            row_recall = (
                1.0
                if gold_count == 0 and pred_count == 0
                else safe_ratio(tp, gold_count)
            )
            row_details.append(
                {
                    "row_id": row.get("row_id"),
                    "source_id": row.get("source_id"),
                    "row_type": row.get("row_type"),
                    "variant_index": row.get("variant_index"),
                    "gold_count": gold_count,
                    "pred_count": pred_count,
                    "tp": tp,
                    "fp": fp,
                    "fn": fn,
                    "exact_match": exact_match,
                    "value_flip": row_value_flips,
                    "precision": row_precision,
                    "recall": row_recall,
                    "f1": f1_score(row_precision, row_recall),
                }
            )

        micro_precision = safe_ratio(total_tp, total_tp + total_fp)
        micro_recall = safe_ratio(total_tp, total_tp + total_fn)
        macro_precision = round(mean(r["precision"] for r in row_details), 4)
        macro_recall = round(mean(r["recall"] for r in row_details), 4)
        macro_f1 = round(mean(r["f1"] for r in row_details), 4)

        per_predicate: dict[str, dict[str, object]] = {}
        for predicate, counter in predicate_stats.items():
            p_precision = safe_ratio(counter["tp"], counter["tp"] + counter["fp"])
            p_recall = safe_ratio(counter["tp"], counter["tp"] + counter["fn"])
            per_predicate[predicate] = {
                "gold": counter["gold"],
                "pred": counter["pred"],
                "tp": counter["tp"],
                "fp": counter["fp"],
                "fn": counter["fn"],
                "value_flip": counter["value_flip"],
                "precision": p_precision,
                "recall": p_recall,
                "f1": f1_score(p_precision, p_recall),
            }

        report: dict[str, object] = {
            "meta": {
                "predictions_file": str(self.prediction_file),
                "n_rows": len(self.rows),
                "evaluated_at": datetime.now().isoformat(timespec="seconds"),
                "gold_source": "field gold",
                "matching": "exact (predicate, value)",
            },
            "summary": {
                "n_rows": len(self.rows),
                "n_unique_source_id": len(
                    {r.get("source_id") for r in self.rows if r.get("source_id")}
                ),
                "total_gold_facts": total_gold,
                "total_pred_facts": total_pred,
                "tp": total_tp,
                "fp": total_fp,
                "fn": total_fn,
                "exact_match": safe_ratio(
                    sum(r["exact_match"] for r in row_details), len(row_details)
                ),
                "precision": micro_precision,
                "recall": micro_recall,
                "f1": f1_score(micro_precision, micro_recall),
                "macro_precision": macro_precision,
                "macro_recall": macro_recall,
                "macro_f1": macro_f1,
                "value_flip_count": total_value_flip,
                "value_accuracy": safe_ratio(
                    total_tp, total_tp + total_value_flip
                ),
                "type_accuracy": {
                    "valid_predicate_rate": safe_ratio(
                        valid_predicate_count, total_pred_facts
                    ),
                    "bool_value_rate": safe_ratio(bool_value_count, total_pred_facts),
                    "predicate_value_type_valid_rate": safe_ratio(
                        valid_predicate_count + bool_value_count, total_pred_facts * 2
                    ),
                },
                "evidence": {
                    "pred_fact_count": total_pred_facts,
                    "in_input_raw_rate": safe_ratio(
                        evidence_in_input_raw, total_pred_facts
                    ),
                    "in_input_normalized_rate": safe_ratio(
                        evidence_in_input_norm, total_pred_facts
                    ),
                    "matched_pair_count": evidence_pairs,
                    "similarity_mean": round(
                        evidence_similarity_total / evidence_pairs, 4
                    )
                    if evidence_pairs
                    else 0.0,
                    "exact_match_rate_on_true_positive": safe_ratio(
                        evidence_exact_total, evidence_pairs
                    ),
                },
                "avg_gold_facts_per_row": round(
                    total_gold / len(row_details), 4
                )
                if row_details
                else 0.0,
                "avg_pred_facts_per_row": round(
                    total_pred / len(row_details), 4
                )
                if row_details
                else 0.0,
            },
            "per_predicate": per_predicate,
            "breakdown": {
                "by_row_type": self._summarize_groups(row_details, "row_type"),
                "by_variant_index": self._summarize_groups(
                    row_details, "variant_index"
                ),
                "by_source_id": self._summarize_groups(row_details, "source_id"),
            },
            "worst_rows": sorted(
                row_details,
                key=lambda item: (item["f1"], item["exact_match"], item["row_id"]),
            )[:10],
        }
        if self.report_file is not None:
            FileUtil.save_json_object(
                data=report,
                dir=self.report_file.parent,
                file_name=self.report_file.name,
            )
        return report

    @staticmethod
    def _summarize_groups(
        row_details: list[dict[str, object]], key: str
    ) -> dict[str, dict[str, object]]:
        """Tổng hợp metric theo một trường phân nhóm.

        Args:
            row_details: Danh sách metric từng row.
            key: Tên trường phân nhóm.

        Returns:
            dict[str, dict[str, object]]: Metric tổng hợp theo từng giá trị nhóm.
        """
        groups: dict[str, list[dict[str, object]]] = {}
        for detail in row_details:
            group_key = str(detail.get(key))
            groups.setdefault(group_key, []).append(detail)
        output: dict[str, dict[str, object]] = {}
        for group_key, items in sorted(groups.items()):
            tp = sum(item["tp"] for item in items)
            fp = sum(item["fp"] for item in items)
            fn = sum(item["fn"] for item in items)
            precision = safe_ratio(tp, tp + fp)
            recall = safe_ratio(tp, tp + fn)
            output[group_key] = {
                "n_rows": len(items),
                "exact_match": safe_ratio(
                    sum(item["exact_match"] for item in items), len(items)
                ),
                "precision": precision,
                "recall": recall,
                "f1": f1_score(precision, recall),
                "macro_f1": round(mean(item["f1"] for item in items), 4),
                "value_flip_count": sum(item["value_flip"] for item in items),
            }
        return output
