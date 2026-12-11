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
from src.reasoning.fact_extractor import FactExtractor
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
        self.rule_kinds: list[RuleKind] = self._load_rule_kinds()
        self.rule_effects: list[RuleEffect] = self._load_rule_effects()
        self.rule_explanations: RuleExplanationForStatus = RuleExplanationForStatus()
        self._predicate_catalogs: dict[str, dict] = None
        self.rule_predicates: list[RulePredicate] = self._load_rule_predicates()
        self._rule_by_id: dict[str, dict] = {}
        self._rule_by_article_id = defaultdict(list)
        self._rule_by_node_id = defaultdict(list)
        self._load_rules()

        if self._predicate_catalogs is None:
            logger.error("Không tải được catalog predicates từ file predicates.json.")
            raise CustomException(
                message="Không tải được catalog predicates từ file predicates.json.",
                status_code=500,
                error_code="INTERNAL_ERROR",
            )
        self._fact_extractor = FactExtractor(
            predicates_catalog=self._predicate_catalogs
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

    def _load_rules(self) -> list[dict]:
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

        # build index
        """
        [
            {
                "schema_version": "1.0",
                "id": "BLDS_D117_K1_01",
                "source": {
                "node_ids": [
                    "BLDS_2015_D117_K1",
                    "BLDS_2015_D117_K1_DIEM_A",
                    "BLDS_2015_D117_K1_DIEM_B",
                    "BLDS_2015_D117_K1_DIEM_C"
                ],
                "document_version": "ORIGINAL"
                },
        """

        """
        for rule in rules:
            rule_id = rule["id"]
            self._rules_by_id[rule_id] = rule

            seen_articles = set()

            for node_id in rule["source"]["node_ids"]:
                self._rule_by_node[node_id].append(rule)

                article_id = get_article_id(node_id)
                if article_id not in seen_articles:
                    self._rule_by_article[article_id].append(rule)
                    seen_articles.add(article_id)

            predicates = self._fact_extractor.collect_rule_predicates(rule)
            for predicate in predicates:
                self._rule_by_predicate[predicate].append(rule)
        """

        for rule in rules:
            rule_id = rule.get("id")
            source = rule.get("source")
            node_ids = source.get("node_ids", [])

            if not source:
                raise CustomException(
                    message=f"Rule {rule.get('id')} không có trường 'source'.",
                    status_code=500,
                    error_code="INTERNAL_SERVER_ERROR",
                )
            if not node_ids:
                raise CustomException(
                    message=f"Rule {rule.get('id')} không có trường 'node_ids'.",
                    status_code=500,
                    error_code="INTERNAL_SERVER_ERROR",
                )

            self._rule_by_id[rule_id] = rule
            seen_articles = set()

            for node_id in node_ids:
                self._rule_by_node_id[node_id].append(rule_id)

                article_id = extract_article_id(node_id)
                if article_id not in seen_articles:
                    self._rule_by_article_id[article_id].append(rule_id)
                    seen_articles.add(article_id)

        logger.info(
            f"Loaded {len(rules)} rules from {BLDS_RULES_FILE} and {HNGD_RULES_FILE}."
        )
        logger.info(f"Indexed rules by ID, Article ID, and Node ID.")

    def is_article(self, label: list[str]) -> bool:
        return any(l == LegalHierarchyLabels.Article for l in label)

    def get_rule_by_law(self, law: dict) -> list[dict]:
        if not DictUtil.check_required_keys(
            data=law, required_keys=["node_id", "label"]
        ):
            raise CustomException(
                message=f"Law object missing required keys: {law}",
                status_code=400,
                error_code="INVALID_LAW_OBJECT",
            )

        label = law["label"]
        node_id = law["node_id"]

        law_rules = []
        rule_ids = []

        # nếu là Article thì lấy rule theo article_id
        if self.is_article(label=label):
            rule_ids = self._rule_by_article_id.get(node_id, [])

            logger.info(f"Found {len(rule_ids)} rules for Article ID {node_id}.")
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

    def retrieve_rules(self, relevant_laws: list[dict]):
        """
        Truy xuất các luật liên quan dựa trên câu hỏi và luật đã tìm thấy.
        """
        start_time = TimeUtil.start_time("Rule retrieval")

        rules = []

        for law in relevant_laws:

            found_rules = self.get_rule_by_law(law=law)
            rules.extend(found_rules)

        logger.info(
            f"Retrieved {len(rules)} rules for {len(relevant_laws)} relevant laws."
        )

        TimeUtil.end_time("Rule retrieval", start_time)
        return rules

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
