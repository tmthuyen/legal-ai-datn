"""Đánh giá QA bằng LLM judge theo guideline và tính metric tổng hợp."""

import json
import re
from pathlib import Path
from statistics import mean
from typing import Optional

from src.common.custom_exception import CustomException
from src.common.setting_config import Settings, get_settings
from src.generation.llm_client import BaseLLMClient, create_llm_client
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

LOGGER = setup_logger(name="qa_evaluator", filename="qa_evaluator.log")

APPLICABILITY_METRICS = [
    "requires_multi_hop",
    "has_exception",
    "requires_missing_facts",
    "no_basis",
]
GENERAL_METRICS = [
    "answer_correct",
    "answer_complete",
    "legal_grounding",
    "citations_support_claims",
    "no_contradiction",
    "direct_answer",
    "no_hallucinated_facts",
]
CONDITIONAL_METRICS = [
    "multi_hop_valid",
    "exception_handled",
    "missing_facts_identified",
    "refusal_correct",
]
ALL_METRICS = APPLICABILITY_METRICS + GENERAL_METRICS + CONDITIONAL_METRICS
DEFAULT_GUIDELINE_FILE = (
    Path(__file__).resolve().parents[2]
    / "experiments"
    / "eval"
    / "reasoning"
    / "llm_judge_guidline.md"
)


class EvalQa:
    """Gọi LLM judge cho từng row QA và tổng hợp báo cáo metric."""

    def __init__(
        self,
        predict_file: Path,
        eval_output_file: Path,
        question: str = "input,question",
        generated: str = "output,pred,generated",
        legal_context: str = "legal_context",
        llm_client: Optional[BaseLLMClient] = None,
        settings: Optional[Settings] = None,
        max_retries: int = 3,
    ) -> None:
        """Khởi tạo bộ đánh giá QA.

        Args:
            predict_file: File JSONL chứa prediction cần đánh giá.
            eval_output_file: File JSON đầu ra gồm items và report.
            question: Danh sách key question, phân tách bằng dấu phẩy.
            generated: Danh sách key generated, phân tách bằng dấu phẩy.
            legal_context: Key bắt buộc chứa legal_context.
            llm_client: Client LLM tùy chọn.
            settings: Cấu hình hệ thống tùy chọn.
            max_retries: Số lần thử tối đa khi gọi/parse judge lỗi.
        """
        if max_retries < 1:
            raise CustomException(
                message="max_retries phải >= 1.",
                status_code=400,
                error_code="INVALID_MAX_RETRIES",
            )
        self.predict_file = Path(predict_file)
        self.eval_output_file = Path(eval_output_file)
        self.question_keys = _parse_keys(value=question)
        self.generated_keys = _parse_keys(value=generated)
        self.legal_context_keys = _parse_keys(value=legal_context)
        self.settings = settings or get_settings()
        self._llm_client = llm_client
        self.max_retries = max_retries
        self.system_prompt, self.user_prompt_template = _load_guideline_prompts()

    def get_question(self, row: dict[str, object]) -> str:
        """Lấy question từ row theo danh sách key fallback.

        Args:
            row: Row prediction.

        Returns:
            str: Question đã lấy.

        Raises:
            CustomException: Khi không có key hợp lệ.
        """
        return _extract_first_text(
            row=row,
            keys=self.question_keys,
            label="question",
            error_code="MISSING_QUESTION",
        )

    def get_generated(self, row: dict[str, object]) -> str:
        """Lấy generated answer từ row theo danh sách key fallback.

        Args:
            row: Row prediction.

        Returns:
            str: Generated answer đã lấy.

        Raises:
            CustomException: Khi không có key hợp lệ.
        """
        return _extract_first_text(
            row=row,
            keys=self.generated_keys,
            label="generated",
            error_code="MISSING_GENERATED",
        )

    def get_legal_context(self, row: dict[str, object]) -> str:
        """Lấy legal_context bắt buộc từ row.

        Args:
            row: Row prediction.

        Returns:
            str: Legal context đã lấy.

        Raises:
            CustomException: Khi thiếu legal_context.
        """
        return _extract_first_text(
            row=row,
            keys=self.legal_context_keys,
            label="legal_context",
            error_code="MISSING_LEGAL_CONTEXT",
        )

    def evaluate(self, limit: Optional[int] = None) -> dict[str, object]:
        """Chạy judge trên toàn bộ hoặc một phần file input.

        Args:
            limit: Số row tối đa cần đánh giá; None là toàn bộ.

        Returns:
            dict[str, object]: Dữ liệu gồm items và report.

        Raises:
            CustomException: Khi file input không tồn tại.
        """
        if not self.predict_file.exists():
            raise CustomException(
                message=f"Không tìm thấy file input: {self.predict_file}",
                status_code=404,
                error_code="INPUT_FILE_NOT_FOUND",
            )
        rows = FileUtil.load_jsonl_file(file_path=self.predict_file)
        if limit is not None:
            rows = rows[: max(limit, 0)]
        items: list[dict[str, object]] = []
        skipped: list[dict[str, object]] = []
        errors: list[dict[str, object]] = []
        for index, row in enumerate(rows):
            row_id = str(row.get("row_id") or row.get("id") or f"row_{index}")
            try:
                question = self.get_question(row)
                generated = self.get_generated(row)
                legal_context = self.get_legal_context(row)
            except CustomException as exc:
                skipped.append(
                    {
                        "row_index": index,
                        "row_id": row_id,
                        "reason": exc.error_code,
                        "message": exc.message,
                    }
                )
                LOGGER.warning("Bỏ qua row %s: %s", row_id, exc.message)
                continue
            try:
                item = self._evaluate_row(
                    row_id=row_id,
                    question=question,
                    generated=generated,
                    legal_context=legal_context,
                )
                items.append(item)
                LOGGER.info(
                    "Đã đánh giá row %s: verdict=%s faithfulness=%s relevance=%s",
                    row_id,
                    item.get("verdict"),
                    item.get("faithfulness"),
                    item.get("answer_relevance"),
                )
            except Exception as exc:
                error_code = str(getattr(exc, "error_code", "JUDGE_EVALUATION_FAILED"))
                errors.append(
                    {
                        "row_index": index,
                        "row_id": row_id,
                        "error_code": error_code,
                        "message": str(exc),
                    }
                )
                LOGGER.warning("Lỗi đánh giá row %s: %s", row_id, exc)
        result: dict[str, object] = {
            "items": items,
            "report": _build_report(
                items=items,
                skipped=skipped,
                errors=errors,
            ),
        }
        FileUtil.save_json_object(
            data=result,
            dir=self.eval_output_file.parent,
            file_name=self.eval_output_file.name,
        )
        LOGGER.info(
            "Đã ghi kết quả eval: %s | items=%s skipped=%s errors=%s",
            self.eval_output_file,
            len(items),
            len(skipped),
            len(errors),
        )
        return result

    def _evaluate_row(
        self,
        row_id: str,
        question: str,
        generated: str,
        legal_context: str,
    ) -> dict[str, object]:
        """Gọi judge và chuẩn hóa kết quả cho một row.

        Args:
            row_id: ID của row.
            question: Câu hỏi.
            generated: Answer cần đánh giá.
            legal_context: Context pháp lý.

        Returns:
            dict[str, object]: Item kết quả đầy đủ metric.

        Raises:
            CustomException: Khi judge lỗi sau tất cả lần thử.
        """
        user_prompt = (
            self.user_prompt_template.replace("{question}", question)
            .replace("{legal_context}", legal_context)
            .replace("{generated}", generated)
        )
        last_error: Optional[Exception] = None
        for attempt in range(1, self.max_retries + 1):
            try:
                client = self._get_llm_client()
                response = client.generate_json(
                    prompt=user_prompt,
                    system_prompt=self.system_prompt,
                )
                normalized = _normalize_judge_response(response=response)
                item: dict[str, object] = {
                    "row_id": row_id,
                    "question": question,
                    "generated": generated,
                    "legal_context": legal_context,
                }
                for metric in ALL_METRICS:
                    item[metric] = normalized.get(metric)
                item["claims"] = normalized["claims"]
                item["question_aspects"] = normalized["question_aspects"]
                item["issues"] = normalized["issues"]
                item["verdict"] = normalized["verdict"]
                claims = normalized["claims"]
                aspects = normalized["question_aspects"]
                total_claims = len(claims)
                supported_claims = sum(
                    1 for claim in claims if claim.get("supported") is True
                )
                total_aspects = len(aspects)
                covered_aspects = sum(
                    1 for aspect in aspects if aspect.get("covered") is True
                )
                if total_claims > 0:
                    faithfulness = round(supported_claims / total_claims, 4)
                elif (
                    item.get("no_basis") is True and item.get("refusal_correct") is True
                ):
                    faithfulness = 1.0
                else:
                    faithfulness = 0.0
                if total_aspects > 0:
                    answer_relevance = round(covered_aspects / total_aspects, 4)
                else:
                    answer_relevance = 1.0 if item.get("direct_answer") is True else 0.0
                item.update(
                    {
                        "total_claims": total_claims,
                        "supported_claims": supported_claims,
                        "faithfulness": faithfulness,
                        "total_aspects": total_aspects,
                        "covered_aspects": covered_aspects,
                        "answer_relevance": answer_relevance,
                    }
                )
                return item
            except Exception as exc:
                last_error = exc
                LOGGER.warning(
                    "Judge row %s lỗi lần %s/%s: %s",
                    row_id,
                    attempt,
                    self.max_retries,
                    exc,
                )
        raise CustomException(
            message=f"Judge thất bại row {row_id}: {last_error}",
            status_code=502,
            error_code="JUDGE_EVALUATION_FAILED",
        )

    def _get_llm_client(self) -> BaseLLMClient:
        """Tạo LLM client một lần khi cần.

        Returns:
            BaseLLMClient: Client LLM theo cấu hình.
        """
        if self._llm_client is None:
            client_settings = self.settings.model_copy(update={"llm_max_retries": 1})
            self._llm_client = create_llm_client(settings=client_settings)
        return self._llm_client


def _parse_keys(value: str) -> list[str]:
    """Tách danh sách key phân tách bằng dấu phẩy.

    Args:
        value: Chuỗi key.

    Returns:
        list[str]: Danh sách key đã bỏ khoảng trắng.

    Raises:
        CustomException: Khi danh sách rỗng.
    """
    keys = [item.strip() for item in str(value).split(",") if item.strip()]
    if not keys:
        raise CustomException(
            message="Danh sách key không được rỗng.",
            status_code=400,
            error_code="EMPTY_KEY_LIST",
        )
    return keys


def _extract_first_text(
    row: dict[str, object],
    keys: list[str],
    label: str,
    error_code: str,
) -> str:
    """Lấy giá trị text đầu tiên không rỗng theo danh sách key.

    Args:
        row: Row dữ liệu.
        keys: Danh sách key fallback.
        label: Tên trường để báo lỗi.
        error_code: Mã lỗi khi thiếu.

    Returns:
        str: Giá trị text.

    Raises:
        CustomException: Khi không tìm thấy giá trị.
    """
    for key in keys:
        value = row.get(key)
        if value is not None and str(value).strip():
            return str(value)
    raise CustomException(
        message=f"Thiếu {label} trong các key: {keys}",
        status_code=400,
        error_code=error_code,
    )


def _load_guideline_prompts() -> tuple[str, str]:
    """Đọc system prompt và user prompt từ file guideline.

    Returns:
        tuple[str, str]: System prompt và user prompt template.

    Raises:
        CustomException: Khi file guideline thiếu hoặc không đủ code block.
    """
    if not DEFAULT_GUIDELINE_FILE.exists():
        raise CustomException(
            message=f"Không tìm thấy guideline: {DEFAULT_GUIDELINE_FILE}",
            status_code=404,
            error_code="GUIDELINE_NOT_FOUND",
        )
    text = DEFAULT_GUIDELINE_FILE.read_text(encoding="utf-8")
    blocks = re.findall(r"```[a-zA-Z]*\n(.*?)```", text, flags=re.S)
    if len(blocks) < 2:
        raise CustomException(
            message="Guideline phải có 2 code block system prompt và user prompt.",
            status_code=400,
            error_code="INVALID_GUIDELINE",
        )
    return blocks[0].strip(), blocks[1].strip()


def _normalize_judge_response(
    response: dict[str, object],
) -> dict[str, object]:
    """Kiểm tra và chuẩn hóa JSON judge trả về.

    Args:
        response: JSON object từ LLM judge.

    Returns:
        dict[str, object]: Dữ liệu đã chuẩn hóa.

    Raises:
        CustomException: Khi response sai cấu trúc.
    """
    if not isinstance(response, dict):
        raise CustomException(
            message="Judge response phải là JSON object.",
            status_code=502,
            error_code="INVALID_JUDGE_RESPONSE",
        )
    normalized: dict[str, object] = {}
    for metric in APPLICABILITY_METRICS:
        value = response.get(metric)
        if not isinstance(value, bool):
            raise CustomException(
                message=f"Metric applicability {metric} phải là boolean.",
                status_code=502,
                error_code="INVALID_JUDGE_RESPONSE",
            )
        normalized[metric] = value
    for metric in GENERAL_METRICS + CONDITIONAL_METRICS:
        value = response.get(metric)
        if value is not None and not isinstance(value, bool):
            raise CustomException(
                message=f"Metric {metric} phải là boolean hoặc null.",
                status_code=502,
                error_code="INVALID_JUDGE_RESPONSE",
            )
        normalized[metric] = value
    claims = _normalize_claims(value=response.get("claims"))
    aspects = _normalize_aspects(value=response.get("question_aspects"))
    issues = _normalize_issues(value=response.get("issues"))
    verdict = str(response.get("verdict") or "").upper()
    if verdict not in {"PASS", "FAIL"}:
        raise CustomException(
            message="verdict phải là PASS hoặc FAIL.",
            status_code=502,
            error_code="INVALID_JUDGE_RESPONSE",
        )
    normalized["claims"] = claims
    normalized["question_aspects"] = aspects
    normalized["issues"] = issues
    normalized["verdict"] = verdict
    return normalized


def _normalize_claims(value: object) -> list[dict[str, object]]:
    """Chuẩn hóa danh sách claims của judge.

    Args:
        value: Giá trị claims thô.

    Returns:
        list[dict[str, object]]: Danh sách claims.

    Raises:
        CustomException: Khi claims sai cấu trúc.
    """
    if not isinstance(value, list):
        raise CustomException(
            message="claims phải là mảng.",
            status_code=502,
            error_code="INVALID_JUDGE_RESPONSE",
        )
    result: list[dict[str, object]] = []
    for index, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            raise CustomException(
                message="Mỗi claim phải là object.",
                status_code=502,
                error_code="INVALID_JUDGE_RESPONSE",
            )
        claim = item.get("claim")
        supported = item.get("supported")
        if not isinstance(claim, str) or not claim.strip():
            raise CustomException(
                message="claim thiếu nội dung.",
                status_code=502,
                error_code="INVALID_JUDGE_RESPONSE",
            )
        if not isinstance(supported, bool):
            raise CustomException(
                message="claim.supported phải là boolean.",
                status_code=502,
                error_code="INVALID_JUDGE_RESPONSE",
            )
        result.append(
            {
                "claim_id": int(item.get("claim_id") or index),
                "claim": claim.strip(),
                "supported": supported,
                "evidence": str(item.get("evidence") or ""),
            }
        )
    return result


def _normalize_aspects(value: object) -> list[dict[str, object]]:
    """Chuẩn hóa danh sách question_aspects của judge.

    Args:
        value: Giá trị question_aspects thô.

    Returns:
        list[dict[str, object]]: Danh sách aspects.

    Raises:
        CustomException: Khi aspects sai cấu trúc.
    """
    if not isinstance(value, list):
        raise CustomException(
            message="question_aspects phải là mảng.",
            status_code=502,
            error_code="INVALID_JUDGE_RESPONSE",
        )
    result: list[dict[str, object]] = []
    for index, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            raise CustomException(
                message="Mỗi aspect phải là object.",
                status_code=502,
                error_code="INVALID_JUDGE_RESPONSE",
            )
        aspect = item.get("aspect")
        covered = item.get("covered")
        if not isinstance(aspect, str) or not aspect.strip():
            raise CustomException(
                message="aspect thiếu nội dung.",
                status_code=502,
                error_code="INVALID_JUDGE_RESPONSE",
            )
        if not isinstance(covered, bool):
            raise CustomException(
                message="aspect.covered phải là boolean.",
                status_code=502,
                error_code="INVALID_JUDGE_RESPONSE",
            )
        result.append(
            {
                "aspect_id": int(item.get("aspect_id") or index),
                "aspect": aspect.strip(),
                "covered": covered,
                "evidence": str(item.get("evidence") or ""),
            }
        )
    return result


def _normalize_issues(value: object) -> list[dict[str, str]]:
    """Chuẩn hóa danh sách issues của judge.

    Args:
        value: Giá trị issues thô.

    Returns:
        list[dict[str, str]]: Danh sách issues gồm metric và explanation.

    Raises:
        CustomException: Khi issues sai cấu trúc.
    """
    if not isinstance(value, list):
        raise CustomException(
            message="issues phải là mảng.",
            status_code=502,
            error_code="INVALID_JUDGE_RESPONSE",
        )
    result: list[dict[str, str]] = []
    for item in value:
        if not isinstance(item, dict):
            raise CustomException(
                message="Mỗi issue phải là object gồm metric và explanation.",
                status_code=502,
                error_code="INVALID_JUDGE_RESPONSE",
            )
        metric = str(item.get("metric") or "")
        explanation = str(item.get("explanation") or "").strip()
        if metric not in ALL_METRICS or not explanation:
            raise CustomException(
                message="issue phải có metric hợp lệ và explanation.",
                status_code=502,
                error_code="INVALID_JUDGE_RESPONSE",
            )
        result.append({"metric": metric, "explanation": explanation})
    return result


def _build_report(
    items: list[dict[str, object]],
    skipped: list[dict[str, object]],
    errors: list[dict[str, object]],
) -> dict[str, object]:
    """Tổng hợp report từ các item đã đánh giá.

    Args:
        items: Danh sách item kết quả.
        skipped: Danh sách row bị bỏ qua.
        errors: Danh sách row lỗi.

    Returns:
        dict[str, object]: Báo cáo metric tổng hợp.
    """
    total_items = len(items)
    pass_count = sum(1 for item in items if item.get("verdict") == "PASS")
    fail_count = sum(1 for item in items if item.get("verdict") == "FAIL")
    metric_counts: dict[str, dict[str, int]] = {}
    metric_rates: dict[str, dict[str, float]] = {}
    for metric in ALL_METRICS:
        true_count = sum(1 for item in items if item.get(metric) is True)
        false_count = sum(1 for item in items if item.get(metric) is False)
        null_count = sum(1 for item in items if item.get(metric) is None)
        metric_counts[metric] = {
            "true": true_count,
            "false": false_count,
            "null": null_count,
        }
        denominator = total_items or 1
        metric_rates[metric] = {
            "true_rate": round(true_count / denominator, 4) if total_items else 0.0,
            "false_rate": round(false_count / denominator, 4) if total_items else 0.0,
            "null_rate": round(null_count / denominator, 4) if total_items else 0.0,
        }
    total_claims = sum(int(item.get("total_claims") or 0) for item in items)
    supported_claims = sum(int(item.get("supported_claims") or 0) for item in items)
    total_aspects = sum(int(item.get("total_aspects") or 0) for item in items)
    covered_aspects = sum(int(item.get("covered_aspects") or 0) for item in items)
    issues_by_metric: dict[str, int] = {}
    issues_count = 0
    for item in items:
        for issue in item.get("issues") or []:
            if not isinstance(issue, dict):
                continue
            issues_count += 1
            metric = str(issue.get("metric") or "")
            issues_by_metric[metric] = issues_by_metric.get(metric, 0) + 1
    faithfulness_values = [float(item.get("faithfulness") or 0.0) for item in items]
    relevance_values = [float(item.get("answer_relevance") or 0.0) for item in items]
    return {
        "total_items": total_items,
        "skipped_count": len(skipped),
        "error_count": len(errors),
        "pass_count": pass_count,
        "fail_count": fail_count,
        "pass_rate": round(pass_count / total_items, 4) if total_items else 0.0,
        "metric_counts": metric_counts,
        "metric_rates": metric_rates,
        "total_claims": total_claims,
        "supported_claims": supported_claims,
        "claim_support_rate": (
            round(supported_claims / total_claims, 4) if total_claims else 0.0
        ),
        "total_aspects": total_aspects,
        "covered_aspects": covered_aspects,
        "aspect_coverage_rate": (
            round(covered_aspects / total_aspects, 4) if total_aspects else 0.0
        ),
        "faithfulness_mean": (
            round(mean(faithfulness_values), 4) if faithfulness_values else 0.0
        ),
        "answer_relevance_mean": (
            round(mean(relevance_values), 4) if relevance_values else 0.0
        ),
        "issues_count": issues_count,
        "issues_by_metric": issues_by_metric,
        "skipped": skipped,
        "errors": errors,
    }
