"""Trích xuất và kiểm định facts từ câu hỏi tình huống pháp lý."""

import json
from pathlib import Path
from typing import Any, Iterator, Literal, Mapping, Optional

from pydantic import BaseModel, ConfigDict, Field, create_model

from src.utils.logger import setup_logger

logger = setup_logger("fact_extractor", "fact_extractor.log")

FACT_EXTRACTION_TASK_ID = "LEGAL_FACT_EXTRACTION"
_CONDITION_OPERATORS = {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "exists"}
_INPUT_EFFECTS = {"REQUIRE", "PROHIBIT"}
_FEW_SHOT_EXAMPLES = """
Ví dụ minh họa (predicate chỉ là ví dụ):
Ví dụ 1 - INPUT không nêu dữ kiện:
INPUT: "Tôi muốn hỏi điều kiện kết hôn."
PREDICATE: ["person.male_age", "person.female_age"]
OUTPUT:
{
  "facts": []
}

Ví dụ 2 - INPUT nêu rõ dữ kiện:
INPUT: "Anh A 28 tuổi, chị B 23 tuổi."
PREDICATE: ["person.male_age", "person.female_age"]
OUTPUT:
{
  "facts": [
    {
      "predicate": "person.male_age",
      "value": "28",
      "evidence": "Anh A 28 tuổi"
    },
    {
      "predicate": "person.female_age",
      "value": "23",
      "evidence": "chị B 23 tuổi"
    }
  ]
}

Ví dụ 3 - INPUT không nói rõ tự nguyện hay cưỡng ép:
INPUT: "Tôi và cô ấy đăng ký kết hôn."
PREDICATE: ["marriage.is_voluntary"]
OUTPUT:
{
  "facts": []
}

Chỉ thêm item khi INPUT có dữ kiện trực tiếp. Evidence phải là nguyên văn
trong INPUT và hỗ trợ trực tiếp value. Không dùng im lặng làm giá trị false.
""".strip()


class FactExtractionError(ValueError):
    """Lỗi khi output facts không phù hợp với rule hoặc predicate catalog."""


class FactExtractor:
    """Tạo prompt và kiểm định facts theo predicate của một legal rule."""

    def __init__(
        self,
        model: Any = None,
        predicates_catalog: Mapping[str, Mapping[str, Any]] | None = None,
        task_id: str = FACT_EXTRACTION_TASK_ID,
    ) -> None:
        """Khởi tạo fact extractor.

        Args:
            model: Model có phương thức ``predict(task_id, input_text)``. Có thể
                để ``None`` khi chỉ cần tạo prompt hoặc kiểm định output.
            predicates_catalog: Catalog predicate; nếu bỏ qua sẽ đọc catalog chuẩn.
            task_id: Mã task JSON đã đăng ký trong legal model.
        """
        self.model = model
        self.predicates_catalog = dict(
            predicates_catalog or self._load_default_predicates_catalog()
        )
        self.task_id = task_id

        logger.info(
            f"FactExtractor khởi tạo với {len(self.predicates_catalog)} predicate trong catalog."
        )

    @staticmethod
    def _load_default_predicates_catalog() -> dict[str, Mapping[str, Any]]:
        """Đọc catalog predicate mặc định của backend."""
        catalog_path = (
            Path(__file__).resolve().parents[2]
            / "data"
            / "rules"
            / "catalogs"
            / "predicates.json"
        )
        with catalog_path.open("r", encoding="utf-8") as file:
            return json.load(file)["predicates"]

    @staticmethod
    def iter_conditions(expression: Any) -> Iterator[list]:
        """Sinh lần lượt các điều kiện đơn trong biểu thức lồng nhau.

        Args:
            expression: Biểu thức ``all``/``any``/``not`` hoặc điều kiện đơn.

        Yields:
            list: Điều kiện đơn dạng ``[predicate, operator, value]``.
        """
        if isinstance(expression, list) and len(expression) == 3:
            yield expression
            return
        if isinstance(expression, dict):
            for child in expression.values():
                if isinstance(child, list):
                    for item in child:
                        yield from FactExtractor.iter_conditions(item)
                else:
                    yield from FactExtractor.iter_conditions(child)

    def collect_rule_predicates(self, rule: Mapping[str, Any]) -> list[str]:
        """Thu thập predicate đầu vào cần trích xuất cho rule.

        Chỉ lấy điều kiện ``when``, ``unless`` và các effect ``REQUIRE``/
        ``PROHIBIT``. Các predicate được sinh ra bởi ``DERIVE``, ``PERMIT``
        hoặc ``DENY_RECOGNITION`` không phải fact đầu vào.
        """
        predicates: list[str] = []

        def add(predicate: Any) -> None:
            if isinstance(predicate, str) and predicate not in predicates:
                predicates.append(predicate)

        for condition in self.iter_conditions(expression=rule.get("when")):
            add(condition[0])
        for exception in rule.get("unless", []):
            for condition in self.iter_conditions(expression=exception):
                add(condition[0])
        for item in rule.get("then", []):
            if item.get("effect") in _INPUT_EFFECTS:
                add(item.get("predicate"))
        return predicates

    def collect_rules_predicates(self, rules: list[Mapping[str, Any]]) -> list[str]:
        """Thu thập union predicate đầu vào của nhiều rule.

        Args:
            rules: Danh sách rule cần lấy predicate.

        Returns:
            list[str]: Danh sách predicate không trùng, giữ thứ tự xuất hiện.

        Raises:
            FactExtractionError: Khi predicate chưa có trong catalog.
        """
        predicates: list[str] = []
        for rule in rules:
            for predicate in self.collect_rule_predicates(rule):
                if predicate not in predicates:
                    predicates.append(predicate)

        unknown_predicates = [
            name for name in predicates if name not in self.predicates_catalog
        ]
        if unknown_predicates:
            raise FactExtractionError(
                f"Predicate chưa có trong catalog: {unknown_predicates}"
            )
        return predicates

    def render_predicate_specs(self, predicate_names: list[str]) -> dict[str, str]:
        """Render khối predicate và khối schema cho prompt fact extraction.

        Args:
            predicate_names: Danh sách predicate cần render.

        Returns:
            dict[str, str]: ``predicates`` (thông tin catalog) và
                ``schema`` (cấu trúc output bắt buộc).
        """
        predicate_specs: dict[str, dict[str, Any]] = {}
        for name in predicate_names:
            spec = self.predicates_catalog.get(name, {})
            predicate_specs[name] = {
                "type": spec.get("type"),
                "domain": spec.get("domain"),
                "description": str(spec.get("description", "")).strip(),
                "allowed_values": spec.get("allowed_values"),
            }

        schema = {
            "facts": [
                {
                    "predicate": "<predicate trong PREDICATE>",
                    "value": "<giá trị theo type/enum>",
                    "evidence": "<đoạn nguyên văn trong INPUT>",
                }
            ]
        }
        return {
            "predicates": json.dumps(predicate_specs, ensure_ascii=False, indent=2),
            "schema": json.dumps(schema, ensure_ascii=False, indent=2),
        }

    def render_schema(self, rules: list[Mapping[str, Any]]) -> dict[str, str]:
        """Render các khối dữ liệu cho prompt fact extraction theo rule.

        Args:
            rules: Danh sách rule cần lấy union predicate.

        Returns:
            dict[str, str]: ``predicates`` và ``schema`` dạng text JSON.

        Raises:
            FactExtractionError: Khi predicate chưa có trong catalog.
        """
        return self.render_predicate_specs(self.collect_rules_predicates(rules))

    def describe_predicate(self, predicate: str) -> str:
        """Lấy mô tả tiếng Việt của predicate để render payload.

        Args:
            predicate: Tên predicate.

        Returns:
            str: Mô tả từ catalog hoặc nhãn trung tính khi thiếu.
        """
        spec = self.predicates_catalog.get(predicate, {})
        description = str(spec.get("description", "")).strip().rstrip(".")
        return description or "Điều kiện pháp lý"

    def build_prompt(self, question: str, rule: Mapping[str, Any]) -> str:
        """Tạo prompt trích xuất facts theo rule và catalog."""
        predicate_names = self.collect_rule_predicates(rule)
        return self._build_prompt(
            question=question,
            rule_ids=[str(rule.get("id", "<unknown>"))],
            predicate_names=predicate_names,
        )

    def build_prompt_for_rules(
        self,
        question: str,
        rules: list[Mapping[str, Any]],
    ) -> str:
        """Tạo prompt trích xuất facts cho nhiều rule.

        Args:
            question: Câu hỏi/tình huống cần trích xuất.
            rules: Danh sách rule cần lấy union predicate.

        Returns:
            str: Prompt theo schema facts/missing_facts/evidence.

        Raises:
            FactExtractionError: Khi predicate chưa có trong catalog.
        """
        predicate_names = self.collect_rules_predicates(rules)
        rule_ids = [str(rule.get("id", "<unknown>")) for rule in rules]
        return self._build_prompt(
            question=question,
            rule_ids=rule_ids,
            predicate_names=predicate_names,
        )

    def build_extraction_model(
        self,
        rules: list[Mapping[str, Any]],
    ) -> type[BaseModel]:
        """Sinh Pydantic model cho output fact extraction theo union predicate.

        Args:
            rules: Danh sách rule cần lấy union predicate.

        Returns:
            type[BaseModel]: Model có facts, missing_facts, evidence.

        Raises:
            FactExtractionError: Khi predicate chưa có trong catalog hoặc
                predicate enum không có allowed_values.
        """
        predicate_names = self.collect_rules_predicates(rules)
        if not predicate_names:
            raise FactExtractionError("Không có predicate để sinh schema extraction.")

        predicate_type = Literal[tuple(predicate_names)]
        fact_model = create_model(
            "ExtractedFact",
            __config__=ConfigDict(extra="forbid"),
            predicate=(
                predicate_type,
                Field(..., description="Predicate thuộc PREDICATE."),
            ),
            value=(
                str,
                Field(..., description="Giá trị theo type/enum của predicate."),
            ),
            evidence=(
                str,
                Field(
                    ...,
                    description="Đoạn nguyên văn trong INPUT hỗ trợ trực tiếp value.",
                ),
            ),
        )

        return create_model(
            "FactExtractionResult",
            __config__=ConfigDict(extra="forbid"),
            facts=(list[fact_model], Field(...)),
        )

    @staticmethod
    def _get_predicate_python_type(
        predicate: str,
        spec: Mapping[str, Any],
    ) -> type:
        """Ánh xạ type trong catalog sang kiểu Python cho Pydantic.

        Args:
            predicate: Tên predicate.
            spec: Định nghĩa predicate trong catalog.

        Returns:
            type: Kiểu Python tương ứng.

        Raises:
            FactExtractionError: Khi type không hỗ trợ hoặc enum rỗng.
        """
        expected_type = spec.get("type")
        if expected_type == "boolean":
            return bool
        if expected_type == "integer":
            return int
        if expected_type == "number":
            return float
        if expected_type == "string":
            return str
        if expected_type == "enum":
            allowed_values = spec.get("allowed_values") or []
            if not allowed_values:
                raise FactExtractionError(
                    f"Predicate enum không có allowed_values: {predicate}"
                )
            return Literal[tuple(allowed_values)]
        raise FactExtractionError(
            f"Type predicate không hỗ trợ: {predicate} ({expected_type})"
        )

    def _build_prompt(
        self,
        question: str,
        rule_ids: list[str],
        predicate_names: list[str],
    ) -> str:
        """Sinh prompt extraction từ rule ids và predicate names."""
        if not isinstance(question, str) or not question.strip():
            raise ValueError("question phải là chuỗi không rỗng.")

        unknown_predicates = [
            name for name in predicate_names if name not in self.predicates_catalog
        ]
        if unknown_predicates:
            raise FactExtractionError(
                f"Predicate chưa có trong catalog: {unknown_predicates}"
            )

        predicate_specs = {
            name: self.predicates_catalog[name] for name in predicate_names
        }
        schema = {
            "facts": [
                {
                    "predicate": "<predicate trong PREDICATE>",
                    "value": "<giá trị theo type/enum>",
                    "evidence": "<đoạn nguyên văn trong INPUT>",
                }
            ]
        }
        return (
            f"Rule đang xét: {', '.join(rule_ids)}\n"
            "Trích xuất dữ kiện thực tế từ INPUT theo PREDICATE.\n"
            "- Chỉ thêm item vào facts khi INPUT nói trực tiếp dữ kiện đó.\n"
            "- Không suy diễn từ việc INPUT không nhắc tới; không mặc định boolean true/false.\n"
            "- Không tự suy diễn kết luận pháp lý hay đánh giá đúng/sai.\n"
            "- Evidence phải là đoạn nguyên văn trong INPUT và hỗ trợ trực tiếp value.\n"
            "- Không có dữ kiện phù hợp thì trả facts rỗng: [].\n"
            "Danh sách predicate được phép và mô tả:\n"
            f"{json.dumps(predicate_specs, ensure_ascii=False, indent=2)}\n\n"
            "Schema JSON bắt buộc:\n"
            f"{json.dumps(schema, ensure_ascii=False, indent=2)}\n\n"
            f"{_FEW_SHOT_EXAMPLES}\n\n"
            f"Tình huống cần phân tích:\n{question.strip()}"
        )

    def extract(self, question: str, rule: Mapping[str, Any]) -> dict[str, Any]:
        """Gọi model, parse và kiểm định facts theo rule."""
        if self.model is None:
            raise FactExtractionError("FactExtractor chưa được cung cấp model.")

        prompt = self.build_prompt(question, rule)
        response = self.model.predict(self.task_id, prompt)
        output = self._unwrap_model_output(response)
        result = self.validate_output(output, rule, input_text=question)
        result["prompt"] = prompt
        return result

    def validate_output(
        self,
        output: Any,
        rule: Mapping[str, Any],
        input_text: str | None = None,
    ) -> dict[str, Any]:
        """Kiểm tra output facts về predicate, kiểu dữ liệu và enum."""
        required_predicates = self.collect_rule_predicates(rule)
        if isinstance(output, dict) and isinstance(output.get("facts"), list):
            return self._validate_output_list(
                output=output,
                required_predicates=required_predicates,
                input_text=input_text,
            )
        return self._validate_output(
            output=output,
            required_predicates=required_predicates,
            strict_evidence=False,
            strict_top_level=False,
            input_text=input_text,
        )

    def validate_output_for_rules(
        self,
        output: Any,
        rules: list[Mapping[str, Any]],
        input_text: str | None = None,
    ) -> dict[str, Any]:
        """Kiểm tra output facts theo union predicate của nhiều rule.

        Args:
            output: Object JSON do LLM trả về.
            rules: Danh sách rule dùng để lấy union predicate.
            input_text: Câu hỏi/tình huống gốc dùng để kiểm tra grounding của
                evidence. Nếu bỏ qua, chỉ kiểm tra schema và kiểu dữ liệu.

        Returns:
            dict[str, Any]: facts, missing_facts, evidence đã chuẩn hoá.

        Raises:
            FactExtractionError: Khi output sai schema, predicate, kiểu dữ liệu
                hoặc enum.
        """
        required_predicates = self.collect_rules_predicates(rules)
        if isinstance(output, dict) and isinstance(output.get("facts"), list):
            return self._validate_output_list(
                output=output,
                required_predicates=required_predicates,
                input_text=input_text,
            )
        return self._validate_output(
            output=output,
            required_predicates=required_predicates,
            strict_evidence=True,
            strict_top_level=True,
            input_text=input_text,
        )

    def _validate_output_list(
        self,
        output: Any,
        required_predicates: list[str],
        input_text: str | None = None,
    ) -> dict[str, Any]:
        """Chuẩn hoá output facts dạng danh sách item predicate/value/evidence."""
        if not isinstance(output, dict):
            raise FactExtractionError("Output fact phải là một object JSON.")

        extra_keys = sorted(set(output) - {"facts"})
        if extra_keys:
            raise FactExtractionError(
                "Output chứa key không hợp lệ: " + ", ".join(extra_keys)
            )

        items = output.get("facts")
        if not isinstance(items, list):
            raise FactExtractionError("Output phải có trường facts dạng list.")

        normalized_facts: dict[str, Any] = {}
        normalized_evidence: dict[str, str] = {}
        grounding_dropped: list[str] = []

        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise FactExtractionError(f"facts[{index}] phải là object.")
            if set(item) != {"predicate", "value", "evidence"}:
                raise FactExtractionError(
                    f"facts[{index}] phải có đúng 3 key predicate, value, evidence."
                )

            predicate = item.get("predicate")
            if not isinstance(predicate, str) or predicate not in required_predicates:
                grounding_dropped.append(f"{predicate}: predicate không thuộc rule")
                continue
            if predicate in normalized_facts:
                grounding_dropped.append(f"{predicate}: predicate bị trùng")
                continue

            raw_value = item.get("value")
            evidence = item.get("evidence")
            if not isinstance(raw_value, str) or not raw_value.strip():
                grounding_dropped.append(f"{predicate}: value phải là string")
                continue

            grounding_reason = self._validate_evidence_grounding(
                evidence=evidence,
                input_text=input_text or "",
            )
            if grounding_reason:
                grounding_dropped.append(f"{predicate}: {grounding_reason}")
                continue

            parsed_value, value_error = self._parse_string_value(
                predicate=predicate,
                raw_value=raw_value,
            )
            if value_error:
                grounding_dropped.append(f"{predicate}: {value_error}")
                continue

            normalized_facts[predicate] = parsed_value
            normalized_evidence[predicate] = evidence

        if grounding_dropped:
            logger.warning(
                "Loại facts không đủ grounding: %s",
                "; ".join(grounding_dropped),
            )

        return {
            "facts": normalized_facts,
            "missing_facts": [
                predicate
                for predicate in required_predicates
                if predicate not in normalized_facts
            ],
            "evidence": normalized_evidence,
            "grounding_dropped": grounding_dropped,
        }

    def _parse_string_value(
        self,
        predicate: str,
        raw_value: str,
    ) -> tuple[Any, str | None]:
        """Parse value dạng string theo type/enum trong predicate catalog.

        Args:
            predicate: Tên predicate.
            raw_value: Giá trị dạng string do model trả về.

        Returns:
            tuple[Any, str | None]: Giá trị đã parse và lỗi nếu có.
        """
        spec = self.predicates_catalog[predicate]
        expected_type = spec.get("type")
        text = raw_value.strip()
        if expected_type == "boolean":
            lowered = text.casefold()
            if lowered == "true":
                return True, None
            if lowered == "false":
                return False, None
            return None, "value boolean phải là true hoặc false"
        if expected_type == "integer":
            try:
                return int(text), None
            except ValueError:
                return None, "value không phải integer"
        if expected_type == "number":
            try:
                return float(text), None
            except ValueError:
                return None, "value không phải number"
        if expected_type == "string":
            return text, None
        if expected_type == "enum":
            if text not in spec.get("allowed_values", []):
                return None, f"value phải thuộc enum {spec.get('allowed_values', [])}"
            return text, None
        return None, f"type predicate không hỗ trợ: {expected_type}"

    def _validate_output(
        self,
        output: Any,
        required_predicates: list[str],
        strict_evidence: bool,
        strict_top_level: bool,
        input_text: str | None = None,
    ) -> dict[str, Any]:
        """Chuẩn hoá và kiểm tra output facts theo danh sách predicate."""
        if not isinstance(output, dict):
            raise FactExtractionError("Output fact phải là một object JSON.")

        errors: list[str] = []
        if strict_top_level:
            allowed_keys = {"facts", "missing_facts", "evidence"}
            extra_keys = sorted(set(output) - allowed_keys)
            if extra_keys:
                errors.append("Output chứa key không hợp lệ: " + ", ".join(extra_keys))

        facts = output.get("facts")
        if not isinstance(facts, dict):
            errors.append("Output phải có trường facts dạng object.")
            facts = {}

        normalized_facts: dict[str, Any] = {}
        for predicate, value in facts.items():
            if predicate not in required_predicates:
                errors.append(f"Predicate không thuộc rule: {predicate}")
                continue
            if value is None:
                continue
            value_errors = self._validate_value(predicate, value)
            errors.extend(value_errors)
            if not value_errors:
                normalized_facts[predicate] = value

        missing = output.get("missing_facts", [])
        if not isinstance(missing, list) or any(
            item not in required_predicates for item in missing
        ):
            errors.append("missing_facts phải là danh sách predicate thuộc rule.")

        evidence = output.get("evidence", {})
        if not isinstance(evidence, dict):
            errors.append("evidence phải là object.")
            evidence = {}
        normalized_evidence: dict[str, str] = {}
        for key, value in evidence.items():
            if value is None:
                continue
            if key not in normalized_facts:
                if strict_evidence:
                    errors.append(
                        f"Evidence chứa predicate không có trong facts: {key}"
                    )
                continue
            if not isinstance(value, str):
                if strict_evidence:
                    errors.append(f"Evidence của {key} phải là string.")
                continue
            normalized_evidence[key] = value

        if errors:
            raise FactExtractionError("; ".join(dict.fromkeys(errors)))

        grounding_dropped: list[str] = []
        if input_text is not None:
            grounded_facts: dict[str, Any] = {}
            grounded_evidence: dict[str, str] = {}
            for predicate, value in normalized_facts.items():
                evidence_value = normalized_evidence.get(predicate)
                reason = self._validate_evidence_grounding(
                    evidence=evidence_value,
                    input_text=input_text,
                )
                if reason:
                    grounding_dropped.append(f"{predicate}: {reason}")
                    continue
                grounded_facts[predicate] = value
                grounded_evidence[predicate] = evidence_value

            if grounding_dropped:
                logger.warning(
                    "Loại facts không đủ grounding: %s",
                    "; ".join(grounding_dropped),
                )

            normalized_facts = grounded_facts
            normalized_evidence = grounded_evidence

        return {
            "facts": normalized_facts,
            "missing_facts": [
                predicate
                for predicate in required_predicates
                if predicate not in normalized_facts
            ],
            "evidence": normalized_evidence,
            "grounding_dropped": grounding_dropped,
        }

    @staticmethod
    def _normalize_text(value: str) -> str:
        """Chuẩn hoá text để so khớp evidence với input."""
        return " ".join(value.casefold().split())

    def _validate_evidence_grounding(
        self,
        evidence: str | None,
        input_text: str,
    ) -> str | None:
        """Kiểm tra evidence có thực sự xuất hiện trong input hay không.

        Args:
            evidence: Đoạn trích model trả về.
            input_text: Câu hỏi/tình huống gốc.

        Returns:
            str | None: Lý do không hợp lệ, hoặc ``None`` nếu hợp lệ.
        """
        if not isinstance(evidence, str) or not evidence.strip():
            return "thiếu evidence"

        normalized_evidence = self._normalize_text(evidence)
        normalized_input = self._normalize_text(input_text)
        if not normalized_input:
            return "input rỗng"
        if normalized_evidence not in normalized_input:
            return "evidence không nằm trong input"
        if "?" in normalized_evidence:
            return "evidence là câu hỏi, không phải dữ kiện"

        return None

    def _validate_value(self, predicate: str, value: Any) -> list[str]:
        """Kiểm tra một giá trị theo định nghĩa predicate."""
        spec = self.predicates_catalog[predicate]
        expected_type = spec.get("type")
        errors: list[str] = []
        if expected_type == "boolean" and type(value) is not bool:
            errors.append(f"{predicate} phải có kiểu boolean.")
        elif expected_type == "integer" and (type(value) is not int):
            errors.append(f"{predicate} phải có kiểu integer.")
        elif expected_type == "number" and (
            not isinstance(value, (int, float)) or isinstance(value, bool)
        ):
            errors.append(f"{predicate} phải có kiểu number.")
        elif expected_type == "string" and not isinstance(value, str):
            errors.append(f"{predicate} phải có kiểu string.")
        elif expected_type == "enum" and value not in spec.get("allowed_values", []):
            errors.append(
                f"{predicate} phải thuộc enum {spec.get('allowed_values', [])}."
            )
        return errors

    @staticmethod
    def parse_output(response: Any) -> Any:
        """Parse response thô của model thành object JSON.

        Args:
            response: Chuỗi JSON, object đã parse, hoặc response chuẩn có ``result``.

        Returns:
            Any: Object JSON đã parse.

        Raises:
            FactExtractionError: Khi chuỗi không chứa JSON hợp lệ.
        """
        return FactExtractor._unwrap_model_output(response)

    @staticmethod
    def _unwrap_model_output(response: Any) -> Any:
        """Lấy JSON output từ response chuẩn của LegalReasoningModel hoặc chuỗi raw."""
        output = response
        if isinstance(response, dict) and "result" in response:
            output = response["result"].get("output")
        if isinstance(output, str):
            cleaned = output.strip()
            if cleaned.startswith("```"):
                lines = cleaned.splitlines()
                if len(lines) >= 2 and lines[-1].strip().startswith("```"):
                    cleaned = "\n".join(lines[1:-1]).strip()
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start != -1 and end != -1 and end >= start:
                cleaned = cleaned[start : end + 1]
            try:
                return json.loads(cleaned)
            except json.JSONDecodeError as error:
                raise FactExtractionError("Model trả về JSON không hợp lệ.") from error
        return output
