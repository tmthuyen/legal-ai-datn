"""Thu thập rule và predicate cho từng scenario QA."""

import re
from pathlib import Path
from typing import Any

from src.generation.fact_extraction.models import (
    build_content_row,
    build_scenario_row,
)
from src.reasoning.fact_extractor import FactExtractor
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

logger = setup_logger(
    "fact_extraction_rule_collector", "fact_extraction_rule_collector.log"
)

_ARTICLE_ID_PATTERN = re.compile(r"^(.+?_D\d+)")


class RuleCollector:
    """Đọc QA dataset, rules set và predicate catalog."""

    def __init__(
        self,
        qa_path: Path,
        rules_path: Path,
        predicates_path: Path,
    ) -> None:
        """Khởi tạo collector.

        Args:
            qa_path: Đường dẫn JSONL QA.
            rules_path: Đường dẫn rules set JSON.
            predicates_path: Đường dẫn predicate catalog JSON.
        """
        self.qa_path = qa_path
        self.rules_path = rules_path
        self.predicates_path = predicates_path
        self.predicates_catalog = self._load_predicates()
        self.fact_extractor = FactExtractor(
            predicates_catalog=self.predicates_catalog,
        )
        self.rule_bundle_by_article = self._load_rules_by_article()

    def _load_predicates(self) -> dict[str, dict[str, Any]]:
        """Đọc predicate catalog.

        Returns:
            dict[str, dict[str, Any]]: Mapping predicate -> spec.
        """
        data = FileUtil.load_json_file(file_path=self.predicates_path)
        return dict(data.get("predicates", {}))

    def _load_rules_by_article(self) -> dict[str, list[dict[str, Any]]]:
        """Đọc rules set và group theo Article.

        Returns:
            dict[str, list[dict[str, Any]]]: Mapping article_id -> rule objects.
        """
        data = FileUtil.load_json_file(file_path=self.rules_path)
        rules = data.get("rules", []) if isinstance(data, dict) else []
        grouped: dict[str, list[dict[str, Any]]] = {}
        for item in rules:
            if not isinstance(item, dict):
                continue
            rule = item.get("rule")
            if not isinstance(rule, dict):
                continue
            source = rule.get("source", {})
            node_ids = source.get("node_ids", []) if isinstance(source, dict) else []
            article_ids: set[str] = set()
            for node_id in node_ids:
                match = _ARTICLE_ID_PATTERN.match(str(node_id))
                if match:
                    article_ids.add(match.group(1))
            for article_id in article_ids:
                grouped.setdefault(article_id, []).append(rule)
        return grouped

    def _build_predicate_specs(
        self,
        rules: list[dict[str, Any]],
    ) -> dict[str, dict[str, Any]]:
        """Lấy full predicate spec cho union predicate của rules.

        Args:
            rules: Danh sách rule object.

        Returns:
            dict[str, dict[str, Any]]: Mapping predicate -> full catalog entry.
        """
        predicate_names = self.fact_extractor.collect_rules_predicates(rules=rules)
        return {
            name: self.predicates_catalog[name]
            for name in predicate_names
            if name in self.predicates_catalog
        }

    def load_base_rows(
        self,
        article_ids: list[str] | None = None,
        max_rows: int | None = None,
    ) -> list[dict[str, Any]]:
        """Load và chuẩn hoá toàn bộ row QA.

        Args:
            article_ids: Danh sách article cần lấy scenario. Nếu rỗng lấy tất cả.
            max_rows: Giới hạn số row scenario.

        Returns:
            list[dict[str, Any]]: Row content + scenario đã chuẩn hoá.
        """
        source_rows = FileUtil.load_jsonl_file(file_path=self.qa_path)
        allowed_articles = set(article_ids or [])
        scenario_count = 0
        rows: list[dict[str, Any]] = []

        for source_row in source_rows:
            qa_type = source_row.get("qa_type")
            if qa_type == "content":
                rows.append(build_content_row(source_row=source_row))
                continue
            if qa_type != "scenario":
                continue

            article_id = str(source_row.get("article_id", ""))
            if allowed_articles and article_id not in allowed_articles:
                continue
            if max_rows is not None and scenario_count >= max_rows:
                continue

            rule_bundle = self.rule_bundle_by_article.get(article_id, [])
            rule_ids = [str(rule.get("id")) for rule in rule_bundle]
            predicate_specs = self._build_predicate_specs(rules=rule_bundle)
            rows.append(
                build_scenario_row(
                    source_row=source_row,
                    rule_ids=rule_ids,
                    rule_bundle=rule_bundle,
                    predicate_specs=predicate_specs,
                )
            )
            scenario_count += 1

        logger.info(
            "Loaded base rows: total=%s, scenario=%s, articles=%s",
            len(rows),
            scenario_count,
            len(allowed_articles) if allowed_articles else "all",
        )
        return rows
