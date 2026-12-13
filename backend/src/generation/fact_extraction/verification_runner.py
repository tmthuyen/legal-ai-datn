"""Chạy verification rules + facts cho row gốc."""

from typing import Any

from src.reasoning.evaluator import FALSE, TRUE, UNKNOWN, eval_atomic
from src.reasoning.rule_service import RuleService
from src.utils.logger import setup_logger

logger = setup_logger(
    "fact_extraction_verification", "fact_extraction_verification.log"
)


class VerificationRunner:
    """Verify rule bundle với facts của row gốc."""

    def __init__(self, rule_service: RuleService) -> None:
        """Khởi tạo runner.

        Args:
            rule_service: RuleService dùng để verify.
        """
        self.rule_service = rule_service

    def verify_row(self, row: dict[str, Any]) -> dict[str, Any]:
        """Verify row gốc và tạo narrative.

        Args:
            row: Row scenario gốc có rules và facts.

        Returns:
            dict[str, Any]: Object verification gồm results và narrative.
        """
        rules = row["rules"]["rule_bundle"]
        if not rules:
            return {"results": [], "narrative": []}

        facts = row["facts"]["values"]
        results = self.rule_service.verify_rules(rules=rules, facts=facts)
        narrative = self._build_narrative(
            results=results,
            rules=rules,
            predicate_specs=row["rules"]["predicate_specs"],
            facts=facts,
        )
        logger.info("Verified row %s với %s rule.", row["row_id"], len(results))
        return {"results": results, "narrative": narrative}

    def _build_narrative(
        self,
        results: list[dict[str, Any]],
        rules: list[dict[str, Any]],
        predicate_specs: dict[str, dict[str, Any]],
        facts: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Chuyển raw verification thành narrative không có rule ID.

        Args:
            results: Kết quả verify_rules.
            rules: Rule bundle.
            predicate_specs: Catalog predicate.
            facts: Facts values.

        Returns:
            list[dict[str, Any]]: Narrative gửi LLM.
        """
        rule_map = {str(rule.get("id")): rule for rule in rules}
        narrative: list[dict[str, Any]] = []

        for result in results:
            rule = rule_map.get(str(result.get("rule_id")), {})
            item = {
                "legal_basis": self._legal_basis(rule=rule),
                "status": result.get("applicability_status"),
                "compliance": result.get("compliance_status"),
                "satisfied": [],
                "failed": [],
                "missing": [],
            }
            if result.get("applicability_status") == "APPLICABLE":
                self._collect_conditions(
                    rule=rule,
                    facts=facts,
                    predicate_specs=predicate_specs,
                    item=item,
                )

            for predicate in result.get("missing_facts", []):
                description = predicate_specs.get(predicate, {}).get(
                    "description", predicate
                )
                missing_entry = {
                    "condition": description,
                    "expected": None,
                    "actual": None,
                    "result": UNKNOWN,
                }
                if missing_entry not in item["missing"]:
                    item["missing"].append(missing_entry)

            narrative.append(item)

        return narrative

    @staticmethod
    def _legal_basis(rule: dict[str, Any]) -> str:
        """Lấy tên căn cứ pháp lý của rule.

        Args:
            rule: Rule object.

        Returns:
            str: Tên điều/khoản hoặc node id nếu thiếu.
        """
        extensions = rule.get("extensions", {})
        if isinstance(extensions, dict) and extensions.get("article_label"):
            return str(extensions["article_label"])
        source = rule.get("source", {})
        node_ids = source.get("node_ids", []) if isinstance(source, dict) else []
        return str(node_ids[0]) if node_ids else "Căn cứ pháp luật liên quan"

    @staticmethod
    def _collect_conditions(
        rule: dict[str, Any],
        facts: dict[str, Any],
        predicate_specs: dict[str, dict[str, Any]],
        item: dict[str, Any],
    ) -> None:
        """Thu thập điều kiện thỏa/không thỏa/thiếu.

        Args:
            rule: Rule object.
            facts: Facts values.
            predicate_specs: Catalog predicate.
            item: Narrative item đang dựng.
        """
        for condition in rule.get("then", []):
            effect = condition.get("effect")
            if effect not in {"REQUIRE", "PROHIBIT"}:
                continue
            predicate = str(condition.get("predicate", ""))
            operator = str(condition.get("operator", "eq"))
            value = condition.get("value")
            status, missing = eval_atomic(
                predicate=predicate,
                operator=operator,
                target_val=value,
                facts=facts,
            )
            description = predicate_specs.get(predicate, {}).get(
                "description", predicate
            )
            condition_entry = {
                "condition": description,
                "expected": value,
                "actual": facts.get(predicate),
                "result": status,
            }
            if status == UNKNOWN:
                if condition_entry not in item["missing"]:
                    item["missing"].append(condition_entry)
                continue
            if status == TRUE and effect == "REQUIRE":
                item["satisfied"].append(condition_entry)
            elif status == FALSE and effect == "PROHIBIT":
                item["satisfied"].append(condition_entry)
            else:
                item["failed"].append(condition_entry)
