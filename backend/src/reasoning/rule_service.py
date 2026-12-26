"""
Tìm kiếm rules, predicate
Tìm kiếm rule từ node_id
"""

import json
import re
from collections import defaultdict
from typing import Optional

from pydantic import BaseModel

from src.common.constants import LegalHierarchyLabels
from src.common.custom_exception import CustomException
from src.reasoning.evaluator import FALSE, TRUE, UNKNOWN, eval_atomic, evaluate_rule
from src.reasoning.fact_extractor import FactExtractionError, FactExtractor
from src.utils.dict_util import DictUtil
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger
from src.utils.time_util import TimeUtil

logger = setup_logger(name="LegalRule")


# 6 rule kinds
class RuleKind(BaseModel):
    name: str
    description: str


# 5 effects
class RuleEffect(BaseModel):
    name: str
    evaluation_mode: str
    description: str


class RulePredicate(BaseModel):
    name: str
    type: str
    allowed_values: list[str] | Optional[None]
    domain: str
    description: str


"""
    "description": "Khung giải thích chuẩn hóa theo trạng thái Applicability và Compliance của Rule Engine V1.",
"status_templates": {
"NOT_APPLICABLE": "Quy tắc [{rule_id}] không áp dụng cho tình huống này vì điều kiện kích hoạt (when) không thỏa mãn.",
"INDETERMINATE": "Chưa đủ dữ kiện để xác định khả năng áp dụng của quy tắc [{rule_id}]. Cần bổ sung: {missing_facts}.",
"EXCEPTED": "Quy tắc [{rule_id}] đáp ứng điều kiện kích hoạt ban đầu nhưng bị loại trừ do thỏa mãn điều kiện ngoại lệ (unless).",
"EXCEPTION_INDETERMINATE": "Quy tắc [{rule_id}] thỏa mãn điều kiện kích hoạt (when), nhưng chưa thể kết luận áp dụng vì còn thiếu dữ kiện để kiểm tra ngoại lệ (unless): {missing_facts}.",
"APPLICABLE_COMPLIANT": "Quy tắc [{rule_id}] có áp dụng và tình huống đã đáp ứng đầy đủ yêu cầu pháp lý (COMPLIANT).",
"APPLICABLE_VIOLATED": "Quy tắc [{rule_id}] có áp dụng nhưng tình huống vi phạm điều kiện/yêu cầu pháp lý bắt buộc (VIOLATED).",
"APPLICABLE_DERIVED": "Quy tắc [{rule_id}] có áp dụng và không vướng ngoại lệ; hệ thống suy diễn hệ quả pháp lý: {derived_facts}.",
"APPLICABLE_INDETERMINATE": "Quy tắc [{rule_id}] có áp dụng cho tình huống này, nhưng thiếu dữ kiện để đánh giá mức độ tuân thủ yêu cầu pháp lý (then): {missing_facts}."
}
"""


class RuleExplanationForStatus(BaseModel):
    NOT_APPLICABLE: str = (
        "Quy tắc [{rule_id}] không áp dụng cho tình huống này vì điều kiện kích hoạt (when) không thỏa mãn."
    )
    INDETERMINATE: str = (
        "Chưa đủ dữ kiện để xác định khả năng áp dụng của quy tắc [{rule_id}]. Cần bổ sung: {missing_facts}."
    )
    EXCEPTED: str = (
        "Quy tắc [{rule_id}] đáp ứng điều kiện kích hoạt ban đầu nhưng bị loại trừ do thỏa mãn điều kiện ngoại lệ (unless)."
    )
    EXCEPTION_INDETERMINATE: str = (
        "Quy tắc [{rule_id}] thỏa mãn điều kiện kích hoạt (when), nhưng chưa thể kết luận áp dụng vì còn thiếu dữ kiện để kiểm tra ngoại lệ (unless): {missing_facts}."
    )
    APPLICABLE_COMPLIANT: str = (
        "Quy tắc [{rule_id}] có áp dụng và tình huống đã đáp ứng đầy đủ yêu cầu pháp lý (COMPLIANT)."
    )
    APPLICABLE_VIOLATED: str = (
        "Quy tắc [{rule_id}] có áp dụng nhưng tình huống vi phạm điều kiện/yêu cầu pháp lý bắt buộc (VIOLATED)."
    )
    APPLICABLE_DERIVED: str = (
        "Quy tắc [{rule_id}] có áp dụng và không vướng ngoại lệ; hệ thống suy diễn hệ quả pháp lý: {derived_facts}."
    )
    APPLICABLE_INDETERMINATE: str = (
        "Quy tắc [{rule_id}] có áp dụng cho tình huống này, nhưng thiếu dữ kiện để đánh giá mức độ tuân thủ yêu cầu pháp lý (then): {missing_facts}."
    )


BACKEND_DIR = FileUtil.get_project_root()
DATA_DIR = FileUtil.get_data_dir()
RULES_DIR = DATA_DIR / "rules"

# các file và mô tả
PREDICATES_FILE = RULES_DIR / "catalogs" / "predicates.json"
EFFECTS_FILE = RULES_DIR / "catalogs" / "effects.json"
BLDS_RULES_FILE = RULES_DIR / "blds_2015.json"
HNGD_RULES_FILE = RULES_DIR / "hngd_2014.json"

DOCUMENT_NAMES: dict[str, str] = {
    "BLDS_2015": "Bộ luật Dân sự 2015",
    "LUAT_HNGD_2014": "Luật Hôn nhân và Gia đình 2014",
}

ARTICLE_ID_PATTERN = re.compile(r"^(.+?_D\d+)")

RULE_KIND_LABELS: dict[str, str] = {
    "REQUIREMENT": "Quy tắc bắt buộc",
    "PROHIBITION": "Quy tắc cấm",
    "PERMISSION": "Quy tắc cho phép",
    "NON_RECOGNITION": "Quy tắc không công nhận",
    "LIABILITY": "Quy tắc trách nhiệm",
    "DERIVATION": "Quy tắc suy diễn hệ quả",
}

APPLICABILITY_LABELS: dict[str, str] = {
    "APPLICABLE": "Có áp dụng",
    "NOT_APPLICABLE": "Không áp dụng",
    "INDETERMINATE": "Chưa đủ dữ kiện xác định",
    "EXCEPTED": "Bị loại trừ bởi ngoại lệ",
    "EXCEPTION_INDETERMINATE": "Chưa đủ dữ kiện xét ngoại lệ",
}

COMPLIANCE_LABELS: dict[str, str] = {
    "COMPLIANT": "Tuân thủ",
    "VIOLATED": "Vi phạm",
    "DERIVED": "Suy diễn hệ quả",
    "INDETERMINATE": "Chưa đủ dữ kiện kết luận",
    "NOT_EVALUATED": "Không đánh giá",
}

TRUTH_LABELS: dict[str, str] = {
    TRUE: "Có",
    FALSE: "Không",
    UNKNOWN: "Chưa xác định",
}

INPUT_EFFECTS: set[str] = {"REQUIRE", "PROHIBIT"}


def extract_article_id(node_id: str) -> str:
    """Trích Article node_id từ một node_id bất kỳ.

    Args:
        node_id: Node ID.

    Returns:
        str: Article node_id.

    Raises:
        CustomException: Khi không trích được Article ID.
    """
    match = ARTICLE_ID_PATTERN.match(node_id)
    if not match:
        raise CustomException(
            message=f"Không thể trích Article ID từ node_id: {node_id}",
            status_code=400,
            error_code="INVALID_NODE_ID",
        )
    return match.group(1)


class RuleService:
    def __init__(self):
        """Khởi tạo RuleService và nạp toàn bộ catalog, rule, index."""
        self.rule_kinds: list[RuleKind] = self._load_rule_kinds()
        self.rule_effects: list[RuleEffect] = self._load_rule_effects()
        self.rule_explanations: RuleExplanationForStatus = RuleExplanationForStatus()
        self._predicate_catalogs: dict[str, dict] = {}
        self.rule_predicates: list[RulePredicate] = self._load_rule_predicates()
        self._fact_extractor = FactExtractor(
            predicates_catalog=self._predicate_catalogs
        )
        self._rule_by_id: dict[str, dict] = {}
        self._rule_by_article_id: defaultdict[str, list[str]] = defaultdict(list)
        self._rule_by_node_id: defaultdict[str, list[str]] = defaultdict(list)
        self._load_rules()

        if not self._predicate_catalogs:
            logger.error("Không tải được catalog predicates từ file predicates.json.")
            raise CustomException(
                message="Không tải được catalog predicates từ file predicates.json.",
                status_code=500,
                error_code="INTERNAL_ERROR",
            )

        stats = json.dumps(
            {
                "rule_kinds_length": len(self.rule_kinds),
                "rule_effects_length": len(self.rule_effects),
                "rule_predicates_length": len(self.rule_predicates),
            },
            ensure_ascii=False,
            indent=2,
        )
        logger.info(f"RuleService loaded with {stats}")
        logger.info("RuleService initialized successfully.")

    def _load_rule_kinds(self) -> list[RuleKind]:
        """Tải danh sách rule kinds từ file effects.json."""
        effects_data = FileUtil.load_json_file(file_path=EFFECTS_FILE)

        """"rule_kinds": {
        "REQUIREMENT": {
        "description": "Quy tắc đặt ra điều kiện hoặc nghĩa vụ pháp lý bắt buộc phải đáp ứng khi thuộc phạm vi điều chỉnh."
        },
        """
        rule_kinds: dict[str, dict] = effects_data.get("rule_kinds", {})
        return [
            RuleKind(name=key, description=value.get("description", ""))
            for key, value in rule_kinds.items()
        ]

    def _load_rule_effects(self) -> list[RuleEffect]:
        """Tải danh sách rule effects từ file effects.json."""
        effects_data = FileUtil.load_json_file(file_path=EFFECTS_FILE)

        """""effects": {
        "REQUIRE": {
        "evaluation_mode": "COMPLIANCE_CHECK",
        "description": "Đòi hỏi vị từ đích trong facts phải thỏa mãn giá trị/toán tử quy định (TRUE -> COMPLIANT, FALSE -> VIOLATED, UNKNOWN -> INDETERMINATE)."
        },
        """

        rule_effects: dict[str, dict] = effects_data.get("effects", {})
        return [
            RuleEffect(
                name=key,
                evaluation_mode=value.get("evaluation_mode", ""),
                description=value.get("description", ""),
            )
            for key, value in rule_effects.items()
        ]

    def _load_rule_predicates(self) -> list[RulePredicate]:
        """Tải danh sách rule predicates từ file predicates.json."""
        effects_data = FileUtil.load_json_file(file_path=PREDICATES_FILE)

        """"predicates": {
            "asset.ownership": {
            "type": "enum",
            "allowed_values": [
                "JOINT_SPOUSAL",
                "SEPARATE",
                "OTHER_CO_OWNERSHIP"
            ],
            "domain": "asset",
            "description": "Hình thức sở hữu tài sản (tài sản chung vợ chồng, tài sản riêng, hoặc đồng sở hữu khác)."
            },
            }
        """

        rule_predicates: dict[str, dict] = effects_data.get("predicates", {})
        self._predicate_catalogs = rule_predicates
        return [
            RulePredicate(
                name=key,
                type=value.get("type"),
                allowed_values=value.get("allowed_values", None),
                domain=value.get("domain"),
                description=value.get("description"),
            )
            for key, value in rule_predicates.items()
        ]

    def _load_rules(self) -> None:
        """Tải rule từ file và xây index theo rule, Article và node."""
        rules: list[dict] = []
        for rule_file in [BLDS_RULES_FILE, HNGD_RULES_FILE]:
            if not rule_file.exists():
                logger.error(f"Không tìm thấy file luật: {rule_file}")
                raise CustomException(
                    message=f"Không tìm thấy file luật: {rule_file}",
                    status_code=404,
                    error_code="NOT_FOUND",
                )
            rules.extend(FileUtil.load_json_file(file_path=rule_file))

        for rule in rules:
            rule_id = rule.get("id")
            if not rule_id:
                raise CustomException(
                    message="Rule không có trường 'id'.",
                    status_code=500,
                    error_code="INTERNAL_SERVER_ERROR",
                )

            source = rule.get("source")
            if not source:
                raise CustomException(
                    message=f"Rule {rule_id} không có trường 'source'.",
                    status_code=500,
                    error_code="INTERNAL_SERVER_ERROR",
                )

            node_ids = source.get("node_ids", [])
            if not node_ids:
                raise CustomException(
                    message=f"Rule {rule_id} không có trường 'node_ids'.",
                    status_code=500,
                    error_code="INTERNAL_SERVER_ERROR",
                )

            self._rule_by_id[rule_id] = rule
            seen_articles: set[str] = set()

            for node_id in node_ids:
                self._rule_by_node_id[node_id].append(rule_id)

                article_id = extract_article_id(node_id)
                if article_id not in seen_articles:
                    self._rule_by_article_id[article_id].append(rule_id)
                    seen_articles.add(article_id)

        logger.info(
            f"Loaded {len(rules)} rules from {BLDS_RULES_FILE} and {HNGD_RULES_FILE}."
        )
        logger.info(
            f"Indexed rules by ID, Article ID, and Node ID: "
            f"articles={len(self._rule_by_article_id)}, "
            f"nodes={len(self._rule_by_node_id)}."
        )

    @staticmethod
    def _get_labels(law: dict) -> list[str]:
        """Lấy labels của law, hỗ trợ cả key ``labels`` và ``label``.

        Args:
            law: Law node từ retrieval.

        Returns:
            list[str]: Danh sách label của node.
        """
        labels = law.get("labels")
        if isinstance(labels, list) and labels:
            return labels

        label = law.get("label")
        if isinstance(label, str) and label:
            return [label]

        return []

    def is_article(self, labels: str | list[str]) -> bool:
        """Kiểm tra labels có phải Article.

        Args:
            labels: Label đơn hoặc danh sách label của node.

        Returns:
            bool: True nếu labels chứa Article.
        """
        normalized_labels = [labels] if isinstance(labels, str) else labels
        return LegalHierarchyLabels.Article in normalized_labels

    def get_rule_by_law(self, law: dict) -> list[dict]:
        """Lấy rule theo Article hoặc theo node chính xác của law.

        Args:
            law: Law node có ``node_id`` và label/labels.

        Returns:
            list[dict]: Danh sách rule object tương ứng.

        Raises:
            CustomException: Khi law thiếu key bắt buộc.
        """
        if not DictUtil.check_required_keys(data=law, required_keys=["node_id"]):
            raise CustomException(
                message=f"Law object missing required keys: {law}",
                status_code=400,
                error_code="INVALID_LAW_OBJECT",
            )

        labels = self._get_labels(law=law)
        if not labels:
            raise CustomException(
                message=f"Law object missing labels: {law}",
                status_code=400,
                error_code="INVALID_LAW_OBJECT",
            )

        node_id = law["node_id"]

        law_rules = []
        rule_ids = []

        # nếu là Article thì lấy rule theo article_id
        if self.is_article(labels=labels):
            article_id = extract_article_id(node_id)
            rule_ids = self._rule_by_article_id.get(article_id, [])

            logger.info(f"Found {len(rule_ids)} rules for Article ID {article_id}.")
        # nếu là level khác thì lấy rule theo node_id
        else:
            rule_ids = self._rule_by_node_id.get(node_id, [])
            logger.info(f"Found {len(rule_ids)} rules for Node ID {node_id}.")

        for rid in rule_ids:
            rule = self._rule_by_id.get(rid)
            if rule:
                law_rules.append(rule)
            else:
                logger.warning(f"Rule ID {rid} not found in _rule_by_id index.")

        return law_rules

    def retrieve_rules(
        self,
        relevant_laws: list[dict],
        max_articles: int = 5,
        max_rules: int = 12,
    ) -> list[dict]:
        """Truy xuất rule từ relevant_laws, gom theo Article và dedupe.

        Args:
            relevant_laws: Danh sách law node từ retrieval.
            max_articles: Số Article tối đa được lấy.
            max_rules: Số rule tối đa sau khi dedupe.

        Returns:
            list[dict]: Danh sách rule object đầy đủ.
        """
        rules, _ = self.retrieve_rules_with_stats(
            relevant_laws=relevant_laws,
            max_articles=max_articles,
            max_rules=max_rules,
        )
        return rules

    def retrieve_rules_with_stats(
        self,
        relevant_laws: list[dict],
        max_articles: int = 5,
        max_rules: int = 12,
    ) -> tuple[list[dict], dict]:
        """Truy xuất rule và trả kèm thống kê phục vụ SSE.

        Args:
            relevant_laws: Danh sách law node từ retrieval.
            max_articles: Số Article tối đa được lấy.
            max_rules: Số rule tối đa sau khi dedupe.

        Returns:
            tuple[list[dict], dict]: Danh sách rule và thống kê retrieval.
        """
        start_time = TimeUtil.start_time("Rule retrieval")

        articles: dict[str, dict] = {}
        for law in relevant_laws:
            if not isinstance(law, dict):
                continue

            node_id = law.get("node_id")
            if not node_id:
                continue

            try:
                article_id = extract_article_id(node_id)
            except CustomException:
                logger.warning(f"Bỏ qua law có node_id không hợp lệ: {node_id}.")
                continue

            score = self._to_float(law.get("score"))
            rank = self._to_int(law.get("rank"), default=10**9)
            group = articles.setdefault(
                article_id,
                {
                    "article_id": article_id,
                    "score": score,
                    "rank": rank,
                    "laws": [],
                },
            )
            group["score"] = max(group["score"], score)
            group["rank"] = min(group["rank"], rank)
            group["laws"].append(law)

        sorted_articles = sorted(
            articles.values(),
            key=lambda item: (-item["score"], item["rank"]),
        )
        selected_articles = sorted_articles[:max_articles]

        rule_ids: list[str] = []
        for article in selected_articles:
            laws = article["laws"]
            exact_laws = [
                law
                for law in laws
                if not self.is_article(labels=self._get_labels(law=law))
            ]
            article_laws = [
                law for law in laws if self.is_article(labels=self._get_labels(law=law))
            ]

            for law in [*exact_laws, *article_laws]:
                for rule in self.get_rule_by_law(law=law):
                    rule_id = rule.get("id")
                    if rule_id and rule_id not in rule_ids:
                        rule_ids.append(rule_id)

        base_rule_ids = rule_ids[:max_rules]
        expanded_rule_ids = self._expand_linked_rules(
            rule_ids=base_rule_ids,
            max_rules=max_rules,
        )
        truncated = (
            len(sorted_articles) > max_articles
            or len(rule_ids) > max_rules
            or len(expanded_rule_ids) > max_rules
        )
        rule_ids = expanded_rule_ids[:max_rules]
        rules = [self._rule_by_id[rule_id] for rule_id in rule_ids]

        stats = {
            "relevant_law_count": len(relevant_laws),
            "article_count": len(articles),
            "selected_article_count": len(selected_articles),
            "rule_count": len(rules),
            "rule_ids": rule_ids,
            "truncated": truncated,
        }
        logger.info(
            f"Rule retrieval: laws={len(relevant_laws)}, "
            f"articles={len(articles)}, selected_articles={len(selected_articles)}, "
            f"rules={len(rules)}, truncated={truncated}, rule_ids={rule_ids}."
        )

        TimeUtil.end_time("Rule retrieval", start_time)
        return rules, stats

    def _expand_linked_rules(
        self,
        rule_ids: list[str],
        max_rules: int,
        relations: set[str] | None = None,
    ) -> list[str]:
        """Mở rộng thêm các rule liên kết bắt buộc/ngoại lệ trong giới hạn max_rules."""
        target_relations = relations or {
            "REQUIRES_STATUTORY_GROUND",
            "EXCEPTION_REFERENCE",
        }
        expanded = list(rule_ids)
        idx = 0
        while idx < len(expanded) and len(expanded) < max_rules:
            rule = self._rule_by_id.get(expanded[idx])
            idx += 1
            if not rule:
                continue
            for link in rule.get("links", []):
                if link.get("relation") not in target_relations:
                    continue
                linked_id = link.get("rule_id")
                if (
                    linked_id
                    and linked_id in self._rule_by_id
                    and linked_id not in expanded
                ):
                    expanded.append(linked_id)
                    if len(expanded) >= max_rules:
                        break
        return expanded

    @staticmethod
    def _to_float(value: object) -> float:
        """Chuyển giá trị score về float an toàn."""
        try:
            return float(value) if value is not None else 0.0
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _to_int(value: object, default: int) -> int:
        """Chuyển giá trị rank về int an toàn."""
        try:
            return int(value) if value is not None else default
        except (TypeError, ValueError):
            return default

    def collect_rule_predicates(self, rule: dict) -> list[str]:
        """Thu thập danh sách predicate đầu vào của một rule."""
        return self._fact_extractor.collect_rule_predicates(rule)

    def collect_predicates(self, rules: list[dict]) -> list[str]:
        """Thu thập union predicate đầu vào của nhiều rule.

        Args:
            rules: Danh sách rule cần lấy predicate.

        Returns:
            list[str]: Predicate không trùng, giữ thứ tự xuất hiện.
        """
        predicates = self._fact_extractor.collect_rules_predicates(rules)
        logger.info(
            f"Predicate union: rules={len(rules)}, "
            f"predicates={len(predicates)}, names={predicates}."
        )
        return predicates

    def build_extraction_input(self, input: str, rules: list[dict]) -> dict:
        """Xây dựng prompt và metadata cho fact extraction.

        Args:
            input: Câu hỏi/tình huống.
            rules: Danh sách rule liên quan.

        Returns:
            dict: input, rule_ids, predicate_names và prompt.
        """
        predicate_names = self.collect_predicates(rules)
        prompt = self._fact_extractor.build_prompt_for_rules(
            question=input,
            rules=rules,
        )
        rule_ids = [str(rule.get("id")) for rule in rules]
        return {
            "input": input,
            "rule_ids": rule_ids,
            "predicate_names": predicate_names,
            "prompt": prompt,
        }

    def render_extraction_schema(self, rules: list[dict]) -> dict[str, str]:
        """Render các khối dữ liệu cho prompt fact extraction.

        Args:
            rules: Danh sách rule cần lấy union predicate.

        Returns:
            dict[str, str]: ``predicates`` và ``schema`` dạng text JSON.
        """
        return self._fact_extractor.render_schema(rules=rules)

    def build_extraction_model(self, rules: list[dict]) -> type[BaseModel]:
        """Sinh Pydantic model cho output fact extraction theo union predicate.

        Args:
            rules: Danh sách rule cần lấy union predicate.

        Returns:
            type[BaseModel]: Model dùng làm ``response_format`` cho LLM.
        """
        return self._fact_extractor.build_extraction_model(rules=rules)

    def validate_extraction_output(
        self,
        raw_output: object,
        rules: list[dict],
        input_text: str | None = None,
    ) -> dict:
        """Parse và validate output extraction theo union predicate.

        Args:
            raw_output: Response thô từ LLM.
            rules: Danh sách rule dùng để validate.
            input_text: Câu hỏi/tình huống gốc dùng để kiểm tra grounding.

        Returns:
            dict: facts, missing_facts, evidence đã chuẩn hoá.
        """
        output = self._fact_extractor.parse_output(raw_output)
        validated = self._fact_extractor.validate_output_for_rules(
            output=output,
            rules=rules,
            input_text=input_text,
        )
        logger.info(
            f"Validated extraction: facts={len(validated['facts'])}, "
            f"missing={len(validated['missing_facts'])}, "
            f"evidence={len(validated['evidence'])}, rules={len(rules)}."
        )
        return validated

    def verify_rules(self, rules: list[dict], facts: dict) -> list[dict]:
        """Đánh giá danh sách rule theo suy diễn lặp nhiều bước (multi-hop).

        Args:
            rules: Danh sách rule cần đánh giá.
            facts: Mapping predicate -> value.

        Returns:
            list[dict]: Kết quả evaluate_rule kèm rule_status ở trạng thái hội tụ.
        """
        return self.verify_rules_with_state(rules=rules, facts=facts)["results"]

    def verify_rules_with_state(
        self, rules: list[dict], facts: dict
    ) -> dict[str, object]:
        """Đánh giá rule và trả kèm working facts cuối cùng.

        Ở mỗi lượt, các ``derived_facts`` từ rule ``APPLICABLE`` sẽ được nạp
        vào ``working_facts`` (không ghi đè ``facts`` đầu vào gốc) để các rule
        phụ thuộc đánh giá tiếp cho tới khi hội tụ.

        Args:
            rules: Danh sách rule cần đánh giá.
            facts: Mapping predicate -> value.

        Returns:
            dict[str, object]: ``results`` (kết quả hội tụ) và
                ``working_facts`` (facts sau multi-hop).
        """
        working_facts = dict(facts) if isinstance(facts, dict) else {}
        if not rules:
            return {"results": [], "working_facts": working_facts}

        max_passes = len(rules) + 1
        results: list[dict] = []

        for _ in range(max_passes):
            results = []
            added_new_fact = False
            for rule in rules:
                result = evaluate_rule(rule=rule, facts=working_facts)
                result["rule_status"] = rule.get("meta", {}).get("status", "UNKNOWN")
                results.append(result)

                if result.get("applicability_status") == "APPLICABLE":
                    for pred, val in (result.get("derived_facts") or {}).items():
                        if pred not in working_facts:
                            working_facts[pred] = val
                            added_new_fact = True

            if not added_new_fact:
                break

        logger.info(f"Verified {len(results)} rules.")
        return {"results": results, "working_facts": working_facts}

    def render_verified_facts(self, facts: dict) -> str:
        """Render dữ kiện đã kiểm chứng thành text tiếng Việt.

        Args:
            facts: Kết quả fact extraction gồm ``facts``, ``missing_facts``,
                ``evidence``.

        Returns:
            str: Text gồm dữ kiện, dữ kiện còn thiếu và bằng chứng.
        """
        payload = facts if isinstance(facts, dict) else {}
        values = payload.get("facts")
        values = values if isinstance(values, dict) else {}
        missing = payload.get("missing_facts") or []
        evidence = payload.get("evidence")
        evidence = evidence if isinstance(evidence, dict) else {}

        lines: list[str] = []
        for predicate, value in values.items():
            lines.append(
                f"- {self._describe_predicate(predicate)}: "
                f"{self._format_value(value)}"
            )
        if not lines:
            lines.append("- Không")

        lines.append("")
        lines.append("Dữ kiện còn thiếu:")
        if missing:
            for predicate in missing:
                lines.append(f"- {self._describe_predicate(predicate)}")
        else:
            lines.append("- Không")

        lines.append("")
        lines.append("Bằng chứng:")
        if evidence:
            for predicate, quote in evidence.items():
                lines.append(f'- {self._describe_predicate(predicate)}: "{quote}"')
        else:
            lines.append("- Không")

        return "\n".join(lines)

    def render_verification(
        self,
        results: list[dict],
        rules: list[dict],
        facts: dict,
        working_facts: dict,
    ) -> str:
        """Render kết quả kiểm chứng thành text tiếng Việt gửi LLM.

        Args:
            results: Kết quả đã select để trả lời.
            rules: Danh sách rule tương ứng.
            facts: Payload facts đã validate (dùng cho bằng chứng).
            working_facts: Facts sau multi-hop dùng để đánh giá điều kiện.

        Returns:
            str: Các block kết quả kiểm chứng, cách nhau bằng ``---``.
        """
        if not results:
            return ""

        rule_map = {str(rule.get("id")): rule for rule in rules}
        eval_facts = working_facts if isinstance(working_facts, dict) else {}
        payload = facts if isinstance(facts, dict) else {}
        evidence = payload.get("evidence")
        evidence = evidence if isinstance(evidence, dict) else {}
        derived_index: list[tuple[str, str]] = []
        blocks: list[str] = []

        for result in results:
            rule = rule_map.get(str(result.get("rule_id")), {})
            legal_basis = self._legal_basis(rule=rule)
            linked = self._collect_derived_links(
                rule=rule,
                derived_index=derived_index,
            )
            blocks.append(
                self._render_rule_block(
                    result=result,
                    rule=rule,
                    facts=eval_facts,
                    evidence=evidence,
                    legal_basis=legal_basis,
                    linked_legal_bases=linked,
                )
            )
            if result.get("applicability_status") == "APPLICABLE":
                for predicate in result.get("derived_facts") or {}:
                    derived_index.append((predicate, legal_basis))

        return "\n\n---\n\n".join(blocks)

    def _render_rule_block(
        self,
        result: dict,
        rule: dict,
        facts: dict,
        evidence: dict,
        legal_basis: str,
        linked_legal_bases: list[str],
    ) -> str:
        """Render một block kết quả kiểm chứng.

        Args:
            result: Kết quả evaluate_rule.
            rule: Rule tương ứng.
            facts: Facts dùng để đánh giá điều kiện.
            evidence: Mapping predicate -> bằng chứng.
            legal_basis: Tên căn cứ pháp lý.
            linked_legal_bases: Căn cứ đã sinh ra dữ kiện được rule sử dụng.

        Returns:
            str: Nội dung block.
        """
        applicability = result.get("applicability_status", "")
        compliance = result.get("compliance_status", "")
        derived_facts = result.get("derived_facts") or {}
        kind_label = RULE_KIND_LABELS.get(str(rule.get("kind")), "Quy tắc pháp luật")

        lines = [
            f"Căn cứ pháp lý: {legal_basis}",
            f"Loại quy tắc: {kind_label}",
            f"Trạng thái áp dụng: {APPLICABILITY_LABELS.get(applicability, 'Chưa xác định')}",
            f"Mức độ tuân thủ: {COMPLIANCE_LABELS.get(compliance, 'Không đánh giá')}",
            f"Kết luận: {self._conclusion(result=result)}",
            "",
            "Điều kiện kích hoạt:",
        ]
        lines.extend(
            self._render_condition_lines(
                expression=rule.get("when"),
                facts=facts,
                evidence=evidence,
            )
        )

        lines.append("")
        lines.append("Ngoại lệ:")
        exception_lines: list[str] = []
        for expression in rule.get("unless", []) or []:
            exception_lines.extend(
                self._render_condition_lines(
                    expression=expression,
                    facts=facts,
                    evidence=evidence,
                )
            )
        lines.extend(exception_lines or ["- Không có"])

        lines.append("")
        lines.append("Điều kiện bắt buộc:")
        if applicability == "APPLICABLE":
            lines.extend(
                self._render_requirement_lines(
                    rule=rule,
                    facts=facts,
                    evidence=evidence,
                )
            )
        else:
            lines.append("- Không có")

        lines.append("")
        lines.append("Hệ quả suy diễn:")
        if derived_facts:
            for predicate in derived_facts:
                lines.append(f"- {self._describe_predicate(predicate)}: Có")
        else:
            lines.append("- Không có")

        if linked_legal_bases:
            lines.append("")
            lines.append("Liên kết suy diễn:")
            for basis in linked_legal_bases:
                lines.append(f"- Sử dụng hệ quả từ quy tắc tại {basis}")

        lines.append("")
        lines.append("Dữ kiện còn thiếu:")
        missing = result.get("missing_facts") or []
        if missing:
            for predicate in missing:
                lines.append(f"- {self._describe_predicate(predicate)}")
        else:
            lines.append("- Không")

        return "\n".join(lines)

    def _render_requirement_lines(
        self,
        rule: dict,
        facts: dict,
        evidence: dict,
    ) -> list[str]:
        """Render các điều kiện bắt buộc trong ``then``.

        Args:
            rule: Rule object.
            facts: Facts dùng để đánh giá điều kiện.
            evidence: Mapping predicate -> bằng chứng.

        Returns:
            list[str]: Các dòng điều kiện bắt buộc.
        """
        lines: list[str] = []
        for item in rule.get("then", []) or []:
            if item.get("effect") not in INPUT_EFFECTS:
                continue
            predicate = str(item.get("predicate", ""))
            operator = str(item.get("operator", "eq"))
            value = item.get("value")
            status, _ = eval_atomic(
                predicate=predicate,
                operator=operator,
                target_val=value,
                facts=facts,
            )
            lines.append(
                f"- {self._describe_predicate(predicate)}: "
                f"{TRUTH_LABELS.get(status, 'Chưa xác định')}"
            )
            quote = evidence.get(predicate)
            if quote:
                lines.append(f"  Bằng chứng: {quote}")

        return lines or ["- Không có"]

    def _render_condition_lines(
        self,
        expression: object,
        facts: dict,
        evidence: dict,
    ) -> list[str]:
        """Render một biểu thức điều kiện thành các dòng tiếng Việt.

        Args:
            expression: Biểu thức điều kiện (when/unless).
            facts: Facts dùng để đánh giá điều kiện.
            evidence: Mapping predicate -> bằng chứng.

        Returns:
            list[str]: Các dòng điều kiện.
        """
        lines: list[str] = []
        for predicate, operator, value in self._flatten_conditions(expression):
            status, _ = eval_atomic(
                predicate=predicate,
                operator=operator,
                target_val=value,
                facts=facts,
            )
            lines.append(
                f"- {self._describe_predicate(predicate)}: "
                f"{TRUTH_LABELS.get(status, 'Chưa xác định')}"
            )
            quote = evidence.get(predicate)
            if quote:
                lines.append(f"  Bằng chứng: {quote}")

        return lines or ["- Không có"]

    def _collect_derived_links(
        self,
        rule: dict,
        derived_index: list[tuple[str, str]],
    ) -> list[str]:
        """Tìm các rule trước đã sinh ra predicate mà rule hiện tại sử dụng.

        Args:
            rule: Rule đang render.
            derived_index: Danh sách (predicate, căn cứ pháp lý) đã suy diễn.

        Returns:
            list[str]: Căn cứ pháp lý của các rule liên quan, không trùng.
        """
        input_predicates = set(self.collect_rule_predicates(rule=rule))
        linked: list[str] = []
        for predicate, legal_basis in derived_index:
            if predicate in input_predicates and legal_basis not in linked:
                linked.append(legal_basis)
        return linked

    def _flatten_conditions(self, expression: object) -> list[list]:
        """Chuyển biểu thức điều kiện lồng nhau thành danh sách điều kiện đơn.

        Args:
            expression: Biểu thức ``all``/``any``/``not`` hoặc điều kiện đơn.

        Returns:
            list[list]: Danh sách ``[predicate, operator, value]``.
        """
        return [
            list(condition)
            for condition in self._fact_extractor.iter_conditions(expression=expression)
        ]

    def _describe_predicate(self, predicate: str) -> str:
        """Lấy mô tả tiếng Việt của predicate.

        Args:
            predicate: Tên predicate.

        Returns:
            str: Mô tả từ catalog hoặc nhãn trung tính khi thiếu.
        """
        return self._fact_extractor.describe_predicate(predicate=predicate)

    @staticmethod
    def _format_value(value: object) -> str:
        """Định dạng giá trị fact cho payload tiếng Việt.

        Args:
            value: Giá trị fact.

        Returns:
            str: Nhãn Có/Không/Chưa xác định hoặc giá trị gốc.
        """
        if value is True:
            return "Có"
        if value is False:
            return "Không"
        if value is None:
            return "Chưa xác định"
        return str(value)

    @staticmethod
    def _legal_basis(rule: dict) -> str:
        """Lấy tên căn cứ pháp lý của rule.

        Args:
            rule: Rule object.

        Returns:
            str: Nhãn điều/khoản hoặc nhãn trung tính khi thiếu.
        """
        extensions = rule.get("extensions", {})
        if isinstance(extensions, dict) and extensions.get("article_label"):
            return str(extensions["article_label"])
        return "Căn cứ pháp luật liên quan"

    def _conclusion(self, result: dict) -> str:
        """Sinh kết luận pháp lý từ trạng thái kiểm chứng.

        Args:
            result: Kết quả evaluate_rule.

        Returns:
            str: Kết luận tiếng Việt.
        """
        compliance = result.get("compliance_status")
        applicability = result.get("applicability_status")
        if compliance == "COMPLIANT":
            return "Đáp ứng yêu cầu"
        if compliance == "VIOLATED":
            return "Không đáp ứng yêu cầu"
        if compliance == "DERIVED":
            derived_facts = result.get("derived_facts") or {}
            descriptions = [
                self._describe_predicate(predicate) for predicate in derived_facts
            ]
            return "; ".join(descriptions) or "Suy diễn hệ quả pháp lý"
        if applicability == "EXCEPTED":
            return "Không áp dụng do ngoại lệ"
        if applicability == "EXCEPTION_INDETERMINATE":
            return "Chưa đủ dữ kiện xét ngoại lệ"
        if applicability == "NOT_APPLICABLE":
            return "Quy tắc không áp dụng vì điều kiện kích hoạt không thỏa"
        if applicability == "INDETERMINATE":
            return "Chưa đủ dữ kiện xác định quy tắc có áp dụng"
        return "Chưa đủ dữ kiện kết luận"

    def filter_verified_results(self, results: list[dict]) -> list[dict]:
        """Lọc kết quả verification có rule_status VERIFIED.

        Args:
            results: Danh sách kết quả verify_rules.

        Returns:
            list[dict]: Các kết quả đủ điều kiện đưa vào prompt trả lời.
        """
        return [result for result in results if result.get("rule_status") == "VERIFIED"]

    def select_answerable_results(self, results: list[dict]) -> list[dict]:
        """Chọn kết quả verification được dùng để trả lời.

        Chỉ loại kết quả của rule chưa được verify; giữ toàn bộ trạng thái
        applicability và compliance của các rule đã verify.

        Args:
            results: Danh sách kết quả verify_rules.

        Returns:
            list[dict]: Các kết quả của rule có rule_status VERIFIED.
        """
        filtered_rule_status = self.filter_verified_results(results=results)

        # loại rule not applicable
        blacklist_applicability_status = ["NOT_APPLICABLE"]
        rule_results = [
            result
            for result in filtered_rule_status
            if result.get("applicability_status") not in blacklist_applicability_status
        ]

        return rule_results

    def build_verification_context(self, results: list[dict]) -> str:
        """Tạo text verification để log/debug.

        Args:
            results: Danh sách kết quả verification.

        Returns:
            str: Text mô tả từng rule đã verify.
        """
        verified_results = self.filter_verified_results(results)
        if not verified_results:
            return ""

        lines = [
            "KẾT QUẢ KIỂM CHỨNG RULE "
            "(chỉ dùng để tham khảo, không thay thế LEGAL_CONTEXT):"
        ]
        for result in verified_results:
            lines.append(
                f"- Rule {result['rule_id']} | "
                f"status={result['rule_status']} | "
                f"applicability={result['applicability_status']} | "
                f"compliance={result['compliance_status']} | "
                f"missing={result.get('missing_facts', [])} | "
                f"explanation={result.get('explanation', '')}"
            )
        return "\n".join(lines)

    # find by rule kind, effects.json, key rule_kinds
    def find_by_rule_kind(self, rule_kind: str) -> RuleKind:
        """Truy xuất danh sách các loại rule kind từ file effects.json."""
        rule_kind = rule_kind.upper()
        founded = [rk for rk in self.rule_kinds if rk.name.upper() == rule_kind]

        if not founded:
            logger.error(
                f"Không tìm thấy rule kind '{rule_kind}' trong danh sách rule kinds."
            )
            raise CustomException(
                message=f"Không tìm thấy rule kind '{rule_kind}' trong danh sách rule kinds.",
                status_code=404,
                error_code="NOT_FOUND",
            )

        return founded[0] if founded else None

    # find by effect
    def find_by_rule_effect(self, rule_effect: str) -> RuleEffect:
        """Truy xuất danh sách các loại rule effect từ file effects.json."""
        rule_effect = rule_effect.upper()
        founded = [re for re in self.rule_effects if re.name.upper() == rule_effect]

        if not founded:
            logger.error(
                f"Không tìm thấy rule effect '{rule_effect}' trong danh sách rule effects."
            )
            raise CustomException(
                message=f"Không tìm thấy rule effect '{rule_effect}' trong danh sách rule effects.",
                status_code=404,
                error_code="NOT_FOUND",
            )

        return founded[0] if founded else None

    # find by predicate
    def find_by_rule_predicate(self, rule_predicate: str) -> RulePredicate:
        """Truy xuất danh sách các loại rule predicate từ file predicates.json."""
        rule_predicate = rule_predicate.lower()
        founded = [
            rp for rp in self.rule_predicates if rp.name.lower() == rule_predicate
        ]

        if not founded:
            logger.error(
                f"Không tìm thấy rule predicate '{rule_predicate}' trong danh sách rule predicates."
            )
            raise CustomException(
                message=f"Không tìm thấy rule predicate '{rule_predicate}' trong danh sách rule predicates.",
                status_code=404,
                error_code="NOT_FOUND",
            )

        return founded[0] if founded else None
