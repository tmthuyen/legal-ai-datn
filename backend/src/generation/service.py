"""Service điều phối sinh và validate synthetic legal QA.

Module này cung cấp luồng pilot/full generation, judge và validate dataset theo
contract.
"""

import json
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from src.common.custom_exception import CustomException
from src.common.setting_config import Settings, get_settings
from src.generation.judge import QAJudge
from src.generation.llm_client import BaseLLMClient, create_llm_client
from src.generation.models import (
    CandidateProvision,
    DatasetManifest,
    GeneratedQAItem,
    JudgeResult,
    ManifestCounts,
    ManifestGenerator,
    ManifestSplit,
    QAItem,
)
from src.generation.post_processor import build_qa_row
from src.generation.prompt_builder import (
    PROMPT_VERSION,
    build_prompt_snapshot,
    build_system_prompt,
    build_user_prompt,
    load_few_shot_examples,
)
from src.generation.seed_catalog import (
    build_article_catalog,
    extract_article_id,
    load_nodes_index,
    load_rules_set,
)
from src.generation.validator import (
    build_report,
    load_qa_rows,
    validate_rows,
    write_report,
)
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

DEFAULT_PILOT_ARTICLES: list[str] = [
    "BLDS_2015_D117",
    "BLDS_2015_D586",
    "BLDS_2015_D621",
    "LUAT_HNGD_2014_D8",
    "LUAT_HNGD_2014_D35",
]

CHECKPOINT_FILE = "generation_checkpoint.json"
PARTIAL_FILES: dict[str, str] = {
    "content": "content_qa.partial.jsonl",
    "scenario": "scenario_qa.partial.jsonl",
}

GENERATION_RESPONSE_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "answer": {"type": "string"},
                    "applicable_provisions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "candidate_id": {"type": "integer"},
                                "reason": {"type": "string"},
                            },
                            "required": ["candidate_id", "reason"],
                        },
                    },
                    "unresolved_facts": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "used_candidate_ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                    },
                },
                "required": [
                    "question",
                    "answer",
                    "applicable_provisions",
                    "unresolved_facts",
                    "used_candidate_ids",
                ],
            },
        }
    },
    "required": ["items"],
}


class SyntheticQAGenerationService:
    """Service sinh synthetic legal QA từ rules set."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm_client: Optional[BaseLLMClient] = None,
        judge: Optional[QAJudge] = None,
    ) -> None:
        """Khởi tạo service.

        Args:
            settings: Cấu hình hệ thống.
            llm_client: Client LLM. Nếu không truyền, tạo khi cần.
            judge: LLM judge. Nếu không truyền, tạo khi cần.
        """
        self.settings = settings or get_settings()
        self._llm_client = llm_client
        self._judge = judge
        self.logger = setup_logger(
            name="synthetic_qa_generation",
            filename="synthetic_qa_generation.log",
        )

    def run_pilot(
        self,
        article_ids: Optional[list[str]] = None,
        min_per_article: int = 5,
        max_per_article: int = 10,
        qa_types: Optional[list[str]] = None,
        output_dir: Optional[Path] = None,
        include_pending_review: bool = True,
        enable_judge: Optional[bool] = None,
    ) -> dict[str, object]:
        """Chạy sinh QA cho pilot.

        Args:
            article_ids: Danh sách Article ID. Nếu None dùng danh sách pilot mặc định.
            min_per_article: Số QA tối thiểu mỗi loại mỗi Article.
            max_per_article: Số QA tối đa mỗi loại mỗi Article.
            qa_types: Danh sách loại QA.
            output_dir: Thư mục output.
            include_pending_review: Có dùng rule PENDING_REVIEW hay không.
            enable_judge: Bật/tắt LLM judge. None nghĩa là dùng cấu hình.

        Returns:
            dict[str, object]: Thống kê kết quả sinh.
        """
        selected_article_ids = article_ids or DEFAULT_PILOT_ARTICLES
        return self.run_generation(
            article_ids=selected_article_ids,
            min_per_article=min_per_article,
            max_per_article=max_per_article,
            qa_types=qa_types,
            output_dir=output_dir,
            include_pending_review=include_pending_review,
            enable_judge=enable_judge,
        )

    def run_all(
        self,
        min_per_article: int = 5,
        max_per_article: int = 10,
        qa_types: Optional[list[str]] = None,
        output_dir: Optional[Path] = None,
        include_pending_review: bool = True,
        enable_judge: Optional[bool] = None,
    ) -> dict[str, object]:
        """Chạy sinh QA cho toàn bộ Article trong rules set.

        Args:
            min_per_article: Số QA tối thiểu mỗi loại mỗi Article.
            max_per_article: Số QA tối đa mỗi loại mỗi Article.
            qa_types: Danh sách loại QA.
            output_dir: Thư mục output.
            include_pending_review: Có dùng rule PENDING_REVIEW hay không.
            enable_judge: Bật/tắt LLM judge. None nghĩa là dùng cấu hình.

        Returns:
            dict[str, object]: Thống kê kết quả sinh.
        """
        return self.run_generation(
            article_ids=None,
            min_per_article=min_per_article,
            max_per_article=max_per_article,
            qa_types=qa_types,
            output_dir=output_dir,
            include_pending_review=include_pending_review,
            enable_judge=enable_judge,
        )

    def run_generation(
        self,
        article_ids: Optional[list[str]] = None,
        min_per_article: int = 5,
        max_per_article: int = 10,
        qa_types: Optional[list[str]] = None,
        output_dir: Optional[Path] = None,
        include_pending_review: bool = True,
        enable_judge: Optional[bool] = None,
    ) -> dict[str, object]:
        """Sinh QA cho danh sách Article.

        Args:
            article_ids: Danh sách Article ID cần sinh. None nghĩa là tất cả.
            min_per_article: Số QA tối thiểu mỗi loại mỗi Article.
            max_per_article: Số QA tối đa mỗi loại mỗi Article.
            qa_types: Danh sách loại QA.
            output_dir: Thư mục output.
            include_pending_review: Có dùng rule PENDING_REVIEW hay không.
            enable_judge: Bật/tắt LLM judge. None nghĩa là dùng cấu hình.

        Returns:
            dict[str, object]: Thống kê kết quả sinh.

        Raises:
            CustomException: Khi tham số không hợp lệ hoặc không có catalog.
        """
        self._validate_generation_params(
            min_per_article=min_per_article,
            max_per_article=max_per_article,
        )
        selected_qa_types = qa_types or ["content", "scenario"]
        self._validate_qa_types(qa_types=selected_qa_types)
        judge_enabled = (
            self.settings.llm_enable_judge if enable_judge is None else enable_judge
        )

        output_dir_path = output_dir or (
            FileUtil.get_data_dir() / "datasets" / "qa" / "generated"
        )
        output_dir_path.mkdir(parents=True, exist_ok=True)

        catalogs, nodes_index = self._load_catalog_data(
            include_pending_review=include_pending_review
        )
        selected_catalogs = self._select_catalogs(
            catalogs=catalogs,
            article_ids=article_ids,
        )
        if not selected_catalogs:
            raise CustomException(
                message="Không có Article catalog nào để sinh QA.",
                status_code=400,
                error_code="EMPTY_CATALOG",
            )

        examples_by_type = self._load_examples(selected_qa_types=selected_qa_types)
        rows_by_type: dict[str, list[QAItem]] = {"content": [], "scenario": []}
        raw_responses: list[dict[str, object]] = []
        counters: dict[str, int] = {"content": 0, "scenario": 0}
        generated_by_type: dict[str, int] = {"content": 0, "scenario": 0}
        stats: dict[str, int] = {
            "generated_rows": 0,
            "rejected_rows": 0,
            "retries": 0,
        }
        completed_tasks: set[str] = set()
        fingerprint = self._build_run_fingerprint(
            selected_catalogs=selected_catalogs,
            qa_types=selected_qa_types,
            min_per_article=min_per_article,
            max_per_article=max_per_article,
            include_pending_review=include_pending_review,
        )
        checkpoint = self._load_checkpoint(
            output_dir=output_dir_path,
            fingerprint=fingerprint,
        )
        if checkpoint is not None:
            (
                rows_by_type,
                counters,
                generated_by_type,
                stats,
                completed_tasks,
            ) = self._restore_checkpoint(
                checkpoint=checkpoint,
                qa_types=selected_qa_types,
            )
            raw_responses = self._load_raw_responses(output_dir=output_dir_path)
            self.logger.info(
                "Tiếp tục từ checkpoint: %s task đã xong, %s QA đã lưu.",
                len(completed_tasks),
                sum(len(rows) for rows in rows_by_type.values()),
            )

        total_tasks = len(selected_catalogs) * len(selected_qa_types)
        task_index = 0
        for article in selected_catalogs:
            article_id = str(article.get("article_id"))
            for qa_type in selected_qa_types:
                task_index += 1
                task_key = f"{article_id}|{qa_type}"
                if task_key in completed_tasks:
                    self.logger.info(
                        "[%s/%s] Bỏ qua %s | qa_type=%s | đã có trong checkpoint",
                        task_index,
                        total_tasks,
                        article_id,
                        qa_type,
                    )
                    continue
                self.logger.info(
                    "[%s/%s] Bắt đầu %s | qa_type=%s",
                    task_index,
                    total_tasks,
                    article_id,
                    qa_type,
                )
                started_at = time.monotonic()
                generated_rows, article_stats = self._generate_for_article(
                    article=article,
                    qa_type=qa_type,
                    min_per_article=min_per_article,
                    max_per_article=max_per_article,
                    examples=examples_by_type.get(qa_type, []),
                    start_index=counters[qa_type],
                    raw_responses=raw_responses,
                )
                elapsed = time.monotonic() - started_at
                rows_by_type[qa_type].extend(generated_rows)
                counters[qa_type] += len(generated_rows)
                generated_by_type[qa_type] += article_stats.get("generated_rows", 0)
                for key in ("generated_rows", "rejected_rows", "retries"):
                    stats[key] += article_stats.get(key, 0)
                completed_tasks.add(task_key)
                self._save_checkpoint(
                    output_dir=output_dir_path,
                    fingerprint=fingerprint,
                    rows_by_type=rows_by_type,
                    counters=counters,
                    generated_by_type=generated_by_type,
                    stats=stats,
                    completed_tasks=completed_tasks,
                )
                self._save_raw_responses(
                    raw_responses=raw_responses,
                    output_dir=output_dir_path,
                )
                self.logger.info(
                    "[%s/%s] Xong %s | qa_type=%s | %s QA | %s rejected | %s retries | %.1fs",
                    task_index,
                    total_tasks,
                    article_id,
                    qa_type,
                    len(generated_rows),
                    article_stats.get("rejected_rows", 0),
                    article_stats.get("retries", 0),
                    elapsed,
                )

        all_rows = rows_by_type["content"] + rows_by_type["scenario"]
        errors: dict[str, list[str]] = {}
        valid_rows = all_rows
        stats["rejected_rows"] += len(errors)

        judge_summary: dict[str, object] = {"enabled": judge_enabled}
        if judge_enabled and valid_rows:
            valid_rows, judge_summary = self._apply_judge(rows=valid_rows)
            stats["rejected_rows"] += int(judge_summary.get("failed_rows", 0))
            stats["rejected_rows"] += int(judge_summary.get("unknown_rows", 0))

        valid_rows_by_type: dict[str, list[QAItem]] = {"content": [], "scenario": []}
        for row in valid_rows:
            valid_rows_by_type[row.qa_type].append(row)

        coverage = self._build_coverage(rows=valid_rows, catalogs=selected_catalogs)
        shortfalls = self._build_shortfalls(
            rows=valid_rows,
            catalogs=selected_catalogs,
            qa_types=selected_qa_types,
            min_per_article=min_per_article,
        )
        distribution = self._build_article_distribution(rows=valid_rows)
        generated_at = datetime.now(timezone.utc).isoformat()
        article_ids = [str(item["article_id"]) for item in selected_catalogs]
        report = build_report(errors=errors, total_rows=len(all_rows))
        report.update(
            {
                "run_id": f"{generated_at}-{len(article_ids)}articles",
                "generated_at_utc": generated_at,
                "contract": "docs/contracts/FORMAT_GENARATED_QA.md",
                "source_version": "1.0",
                "generator": {
                    "provider": self.settings.llm_provider,
                    "model": self.settings.llm_model,
                    "temperature": self.settings.llm_temperature,
                    "prompt_version": PROMPT_VERSION,
                },
                "requested": {
                    "articles": article_ids,
                    "qa_types": selected_qa_types,
                    "per_article_min": min_per_article,
                    "per_article_max": max_per_article,
                },
                "counts": {
                    "generated": stats["generated_rows"],
                    "passed": len(valid_rows),
                    "repaired": 0,
                    "rejected": stats["rejected_rows"],
                    "content": len(valid_rows_by_type["content"]),
                    "scenario": len(valid_rows_by_type["scenario"]),
                    "total": len(valid_rows),
                },
                "generated_rows": stats["generated_rows"],
                "passed_rows": len(valid_rows),
                "repaired_rows": 0,
                "rejected_rows": stats["rejected_rows"],
                "retries": stats["retries"],
                "generated_by_qa_type": generated_by_type,
                "passed_by_qa_type": {
                    qa_type: len(valid_rows_by_type[qa_type])
                    for qa_type in ("content", "scenario")
                },
                "by_article": self._build_by_article_report(
                    article_ids=article_ids,
                    distribution=distribution,
                    shortfalls=shortfalls,
                    qa_types=selected_qa_types,
                ),
                "by_article_distribution": distribution,
                "provision_coverage": coverage,
                "coverage": coverage,
                "quota": {
                    "min_per_article": min_per_article,
                    "max_per_article": max_per_article,
                    "shortfalls": shortfalls,
                },
                "judge": judge_summary,
                "versions": {
                    "provider": self.settings.llm_provider,
                    "model": self.settings.llm_model,
                    "prompt_version": PROMPT_VERSION,
                    "source_version": "1.0",
                },
                "review": {
                    "pilot_full_review": False,
                    "human_reviewed": 0,
                    "pending": len(valid_rows),
                },
                "review_status": (
                    "auto_validated_judge_passed_needs_human_review"
                    if judge_enabled
                    else "auto_validated_needs_human_review"
                ),
                "rejected_items": self._build_rejected_items(
                    errors=errors,
                    rows=all_rows,
                ),
                "articles": article_ids,
            }
        )
        report["validation"] = {
            "deterministic_errors": errors,
            "judge": {
                "pass": int(judge_summary.get("pass", 0)),
                "fail": int(judge_summary.get("fail", 0)),
                "unknown": int(judge_summary.get("unknown", 0)),
            },
        }

        self._save_rows(rows_by_type=valid_rows_by_type, output_dir=output_dir_path)
        self._save_prompt_snapshot(output_dir=output_dir_path)
        split = assign_split(
            article_ids=[str(item["article_id"]) for item in selected_catalogs]
        )
        manifest = self._build_manifest(
            counts=ManifestCounts(
                content=len(valid_rows_by_type["content"]),
                scenario=len(valid_rows_by_type["scenario"]),
                total=len(valid_rows),
            ),
            split=split,
        )
        self._save_manifest(manifest=manifest, output_dir=output_dir_path)
        report_path = output_dir_path / "generation_report.json"
        write_report(report=report, output_path=report_path)
        self._clear_checkpoint(output_dir=output_dir_path)

        summary = {
            "output_dir": str(output_dir_path),
            "articles": [str(item["article_id"]) for item in selected_catalogs],
            "content_count": len(valid_rows_by_type["content"]),
            "scenario_count": len(valid_rows_by_type["scenario"]),
            "total": len(valid_rows),
            "generated_rows": stats["generated_rows"],
            "rejected_rows": stats["rejected_rows"],
            "invalid_rows": len(errors),
            "report_path": str(report_path),
        }
        self.logger.info("Hoàn tất sinh QA: %s", summary)
        return summary

    def validate_dataset(
        self,
        input_dir: Path,
        output_report: Optional[Path] = None,
        include_pending_review: bool = True,
        enable_judge: bool = False,
    ) -> dict[str, object]:
        """Validate dataset đã sinh.

        Args:
            input_dir: Thư mục chứa file QA.
            output_report: Đường dẫn file report.
            include_pending_review: Có dùng rule PENDING_REVIEW khi build allowed nodes hay không.
            enable_judge: Có chạy LLM judge hay không.

        Returns:
            dict[str, object]: Báo cáo validate.
        """
        rows: list[QAItem] = []
        for file_name in ("content_qa.jsonl", "scenario_qa.jsonl"):
            file_path = input_dir / file_name
            if file_path.exists():
                rows.extend(load_qa_rows(input_path=file_path))

        catalogs, nodes_index = self._load_catalog_data(
            include_pending_review=include_pending_review
        )
        allowed_node_ids = self._collect_allowed_node_ids(catalogs=catalogs)
        errors = validate_rows(
            rows=rows,
            allowed_node_ids=allowed_node_ids,
            nodes_index=nodes_index,
        )
        report = build_report(errors=errors, total_rows=len(rows))
        judge_summary: dict[str, object] = {"enabled": False}
        if enable_judge and rows:
            valid_rows = [row for row in rows if row.id not in errors]
            _, judge_summary = self._apply_judge(rows=valid_rows)
            report["judge"] = judge_summary
        report["validation"] = {
            "deterministic_errors": errors,
            "judge": {
                "pass": int(judge_summary.get("pass", 0)),
                "fail": int(judge_summary.get("fail", 0)),
                "unknown": int(judge_summary.get("unknown", 0)),
            },
        }
        report_path = output_report or (input_dir / "validation_report.json")
        write_report(report=report, output_path=report_path)
        report["report_path"] = str(report_path)
        return report

    def _build_article_distribution(
        self,
        rows: list[QAItem],
    ) -> dict[str, dict[str, int]]:
        """Tính phân bố QA đạt theo Article và qa_type.

        Args:
            rows: Danh sách QA row đạt.

        Returns:
            dict[str, dict[str, int]]: Mapping article_id -> thống kê qa_type.
        """
        distribution: dict[str, dict[str, int]] = {}
        for row in rows:
            article_id = _row_article_id(row=row)
            counts = distribution.setdefault(
                article_id,
                {"content": 0, "scenario": 0, "total": 0},
            )
            counts[row.qa_type] += 1
            counts["total"] += 1
        return distribution

    def _build_coverage(
        self,
        rows: list[QAItem],
        catalogs: list[dict[str, object]],
    ) -> dict[str, object]:
        """Tính coverage provision được cite trong dataset.

        Args:
            rows: Danh sách QA row đạt.
            catalogs: Danh sách article catalog.

        Returns:
            dict[str, object]: Thống kê coverage tổng và theo Article.
        """
        allowed_node_ids = self._collect_allowed_node_ids(catalogs=catalogs)
        cited_node_ids = {law.node_id for row in rows for law in row.relevant_laws}
        covered = allowed_node_ids & cited_node_ids
        by_article: dict[str, dict[str, object]] = {}
        for catalog in catalogs:
            article_id = str(catalog.get("article_id"))
            candidates = catalog.get("candidate_provisions", [])
            article_nodes = {
                candidate.get("node_id")
                for candidate in candidates
                if isinstance(candidate, dict)
                and isinstance(candidate.get("node_id"), str)
            }
            article_covered = article_nodes & cited_node_ids
            by_article[article_id] = {
                "candidate_nodes": len(article_nodes),
                "cited_nodes": len(article_covered),
                "uncovered_nodes": sorted(article_nodes - article_covered),
            }
        return {
            "candidate_nodes": len(allowed_node_ids),
            "cited_nodes": len(covered),
            "coverage_ratio": (
                round(len(covered) / len(allowed_node_ids), 4)
                if allowed_node_ids
                else 0.0
            ),
            "covered_node_ids": sorted(covered),
            "uncovered_nodes": sorted(allowed_node_ids - covered),
            "by_article": by_article,
        }

    def _build_by_article_report(
        self,
        article_ids: list[str],
        distribution: dict[str, dict[str, int]],
        shortfalls: list[dict[str, object]],
        qa_types: list[str],
    ) -> list[dict[str, object]]:
        """Tạo báo cáo phân bố theo Article.

        Args:
            article_ids: Danh sách Article ID.
            distribution: Phân bố QA đạt theo Article.
            shortfalls: Danh sách thiếu quota.
            qa_types: Danh sách loại QA.

        Returns:
            list[dict[str, object]]: Báo cáo theo Article.
        """
        shortfall_by_key = {
            (str(item.get("article_id")), str(item.get("qa_type"))): int(
                item.get("required", 0)
            )
            - int(item.get("actual", 0))
            for item in shortfalls
        }
        result: list[dict[str, object]] = []
        for article_id in article_ids:
            counts = distribution.get(
                article_id,
                {"content": 0, "scenario": 0, "total": 0},
            )
            shortfall_total = sum(
                shortfall_by_key.get((article_id, qa_type), 0) for qa_type in qa_types
            )
            result.append(
                {
                    "article_id": article_id,
                    "content": counts.get("content", 0),
                    "scenario": counts.get("scenario", 0),
                    "total": counts.get("total", 0),
                    "status": "PASS" if shortfall_total == 0 else "SHORTFALL",
                    "shortfall": shortfall_total,
                }
            )
        return result

    def _build_rejected_items(
        self,
        errors: dict[str, list[str]],
        rows: list[QAItem],
    ) -> list[dict[str, object]]:
        """Tạo danh sách mẫu bị loại kèm lý do.

        Args:
            errors: Mapping qa_id -> lỗi validator.
            rows: Danh sách QA row trước khi loại.

        Returns:
            list[dict[str, object]]: Danh sách mẫu bị loại.
        """
        row_map = {row.id: row for row in rows}
        rejected: list[dict[str, object]] = []
        for qa_id, reasons in errors.items():
            row = row_map.get(qa_id)
            rejected.append(
                {
                    "qa_id": qa_id,
                    "article_id": _row_article_id(row=row) if row else "unknown",
                    "qa_type": row.qa_type if row else "unknown",
                    "reason": "; ".join(reasons),
                }
            )
        return rejected

    def _build_shortfalls(
        self,
        rows: list[QAItem],
        catalogs: list[dict[str, object]],
        qa_types: list[str],
        min_per_article: int,
    ) -> list[dict[str, object]]:
        """Liệt kê các Article/qa_type chưa đạt quota tối thiểu.

        Args:
            rows: Danh sách QA row đạt.
            catalogs: Danh sách article catalog.
            qa_types: Danh sách loại QA.
            min_per_article: Số QA tối thiểu mỗi loại.

        Returns:
            list[dict[str, object]]: Danh sách thiếu quota.
        """
        counts: dict[tuple[str, str], int] = {}
        for row in rows:
            key = (_row_article_id(row=row), row.qa_type)
            counts[key] = counts.get(key, 0) + 1

        shortfalls: list[dict[str, object]] = []
        for catalog in catalogs:
            article_id = str(catalog.get("article_id"))
            for qa_type in qa_types:
                actual = counts.get((article_id, qa_type), 0)
                if actual >= min_per_article:
                    continue
                shortfalls.append(
                    {
                        "article_id": article_id,
                        "qa_type": qa_type,
                        "actual": actual,
                        "required": min_per_article,
                    }
                )
        return shortfalls

    def _generate_for_article(
        self,
        article: dict[str, object],
        qa_type: str,
        min_per_article: int,
        max_per_article: int,
        examples: list[dict[str, object]],
        start_index: int,
        raw_responses: list[dict[str, object]],
    ) -> tuple[list[QAItem], dict[str, int]]:
        """Sinh QA cho một Article và một loại QA.

        Args:
            article: Article catalog.
            qa_type: Loại QA.
            min_per_article: Số QA tối thiểu.
            max_per_article: Số QA tối đa.
            examples: Few-shot examples.
            start_index: Chỉ số bắt đầu để đánh số ID.
            raw_responses: Nơi lưu response gốc của từng lần gọi LLM.

        Returns:
            tuple[list[QAItem], dict[str, int]]: QA hợp lệ và thống kê.
        """
        candidates = self._catalog_candidates(article=article)
        system_prompt = build_system_prompt()
        rows: list[QAItem] = []
        seen_questions: set[str] = set()
        stats: dict[str, int] = {
            "generated_rows": 0,
            "rejected_rows": 0,
            "retries": 0,
        }
        max_attempts = 2

        for attempt in range(1, max_attempts + 1):
            prompt = build_user_prompt(
                qa_type=qa_type,
                candidates=candidates,
                examples=examples,
                min_per_article=min_per_article,
                max_per_article=max_per_article,
            )
            if attempt > 1:
                remaining = max(min_per_article - len(rows), 0)
                prompt += (
                    f"\n\nBổ sung tối thiểu {remaining} mẫu mới, không trùng câu hỏi "
                    "hoặc nội dung đã sinh."
                )
            self.logger.info(
                "Gọi LLM cho %s | qa_type=%s | lần %s/%s | candidates=%s",
                article.get("article_id"),
                qa_type,
                attempt,
                max_attempts,
                len(candidates),
            )
            call_started_at = time.monotonic()
            response = self._get_llm_client().generate_json(
                prompt=prompt,
                system_prompt=system_prompt,
                response_schema=GENERATION_RESPONSE_SCHEMA,
            )
            call_elapsed = time.monotonic() - call_started_at
            raw_responses.append(
                {
                    "article_id": article.get("article_id"),
                    "qa_type": qa_type,
                    "attempt": attempt,
                    "response": response,
                }
            )
            items = self._parse_items(response=response)
            stats["generated_rows"] += len(items)
            self.logger.info(
                "LLM trả về %s items cho %s | qa_type=%s | %.1fs",
                len(items),
                article.get("article_id"),
                qa_type,
                call_elapsed,
            )

            for item in items:
                qa_id = self._build_qa_id(
                    qa_type=qa_type,
                    index=start_index + len(rows) + 1,
                )
                try:
                    row = build_qa_row(
                        item=item,
                        candidates=candidates,
                        article=article,
                        qa_type=qa_type,
                        qa_id=qa_id,
                    )
                except CustomException as exc:
                    self.logger.warning(
                        "Bỏ qua QA lỗi cho %s: %s",
                        article.get("article_id"),
                        exc,
                    )
                    stats["rejected_rows"] += 1
                    continue
                normalized_question = _normalize_question(question=row.question)
                if normalized_question in seen_questions:
                    stats["rejected_rows"] += 1
                    continue
                seen_questions.add(normalized_question)
                rows.append(row)

            if len(rows) >= min_per_article or attempt == max_attempts:
                break
            stats["retries"] += 1

        if len(rows) < min_per_article:
            self.logger.warning(
                "Article %s qa_type=%s chỉ sinh được %s/%s QA.",
                article.get("article_id"),
                qa_type,
                len(rows),
                min_per_article,
            )
        return rows[:max_per_article], stats

    def _apply_judge(
        self,
        rows: list[QAItem],
    ) -> tuple[list[QAItem], dict[str, object]]:
        """Chạy LLM judge và loại các row bị FAIL.

        Args:
            rows: Danh sách QA row đã vượt validator tất định.

        Returns:
            tuple[list[QAItem], dict[str, object]]: Row đạt và thống kê judge.
        """
        judge = self._get_judge()
        passed_rows: list[QAItem] = []
        failed_ids: list[str] = []
        issues: dict[str, list[str]] = {}
        error_ids: list[str] = []

        for row in rows:
            try:
                result = judge.judge(row=row)
            except CustomException as exc:
                self.logger.warning("Judge lỗi cho %s: %s", row.id, exc)
                error_ids.append(row.id)
                continue
            if result.verdict == "PASS":
                passed_rows.append(row)
                continue
            failed_ids.append(row.id)
            issues[row.id] = _judge_issues(result=result)

        summary: dict[str, object] = {
            "enabled": True,
            "judged_rows": len(rows),
            "passed_rows": len(passed_rows),
            "failed_rows": len(failed_ids),
            "unknown_rows": len(error_ids),
            "pass": len(passed_rows),
            "fail": len(failed_ids),
            "unknown": len(error_ids),
            "failed_ids": failed_ids,
            "unknown_ids": error_ids,
            "issues": issues,
        }
        return passed_rows, summary

    def _parse_items(self, response: dict[str, object]) -> list[GeneratedQAItem]:
        """Parse danh sách item từ response LLM.

        Args:
            response: Response JSON từ LLM.

        Returns:
            list[GeneratedQAItem]: Danh sách item đã parse.

        Raises:
            CustomException: Khi response không có `items` hợp lệ.
        """
        raw_items = response.get("items")
        if not isinstance(raw_items, list):
            raise CustomException(
                message="Response LLM thiếu trường `items` dạng list.",
                status_code=502,
                error_code="INVALID_LLM_RESPONSE",
            )
        items: list[GeneratedQAItem] = []
        for raw_item in raw_items:
            if isinstance(raw_item, dict):
                items.append(GeneratedQAItem.model_validate(raw_item))
        return items

    def _load_catalog_data(
        self,
        include_pending_review: bool,
    ) -> tuple[list[dict[str, object]], dict[str, dict[str, object]]]:
        """Tải article catalogs và nodes index.

        Args:
            include_pending_review: Có dùng rule PENDING_REVIEW hay không.

        Returns:
            tuple[list[dict[str, object]], dict[str, dict[str, object]]]:
                Danh sách article catalog và index node.
        """
        rules_set = load_rules_set(config_path=self._rules_path())
        nodes_index = load_nodes_index(nodes_path=self._nodes_path())
        catalogs = build_article_catalog(
            rules_set=rules_set,
            nodes_index=nodes_index,
            include_pending_review=include_pending_review,
        )
        return catalogs, nodes_index

    def _load_examples(
        self,
        selected_qa_types: list[str],
    ) -> dict[str, list[dict[str, object]]]:
        """Tải few-shot examples cho từng loại QA.

        Args:
            selected_qa_types: Danh sách loại QA.

        Returns:
            dict[str, list[dict[str, object]]]: Mapping qa_type -> examples.
        """
        examples: dict[str, list[dict[str, object]]] = {}
        for qa_type in selected_qa_types:
            examples[qa_type] = load_few_shot_examples(
                path=self._few_shot_path(),
                qa_type=qa_type,
                limit=5,
            )
        return examples

    def _select_catalogs(
        self,
        catalogs: list[dict[str, object]],
        article_ids: Optional[list[str]],
    ) -> list[dict[str, object]]:
        """Lọc catalog theo danh sách Article ID.

        Args:
            catalogs: Danh sách catalog.
            article_ids: Danh sách Article ID cần chọn.

        Returns:
            list[dict[str, object]]: Catalog đã lọc.
        """
        if not article_ids:
            return catalogs
        selected = set(article_ids)
        return [
            catalog
            for catalog in catalogs
            if str(catalog.get("article_id")) in selected
        ]

    def _catalog_candidates(
        self,
        article: dict[str, object],
    ) -> list[CandidateProvision]:
        """Chuyển candidate dicts trong catalog thành model.

        Args:
            article: Article catalog.

        Returns:
            list[CandidateProvision]: Danh sách candidate provisions.

        Raises:
            CustomException: Khi catalog thiếu candidates.
        """
        raw_candidates = article.get("candidate_provisions")
        if not isinstance(raw_candidates, list) or not raw_candidates:
            raise CustomException(
                message=(
                    f"Article {article.get('article_id')} thiếu candidate_provisions."
                ),
                status_code=400,
                error_code="MISSING_CANDIDATES",
            )
        candidates: list[CandidateProvision] = []
        for raw_candidate in raw_candidates:
            if isinstance(raw_candidate, dict):
                candidates.append(CandidateProvision.model_validate(raw_candidate))
        return candidates

    def _collect_allowed_node_ids(
        self,
        catalogs: list[dict[str, object]],
    ) -> set[str]:
        """Thu thập node_id hợp lệ từ catalogs.

        Args:
            catalogs: Danh sách catalog.

        Returns:
            set[str]: Tập node_id hợp lệ.
        """
        allowed: set[str] = set()
        for catalog in catalogs:
            candidates = catalog.get("candidate_provisions", [])
            if not isinstance(candidates, list):
                continue
            for candidate in candidates:
                if not isinstance(candidate, dict):
                    continue
                node_id = candidate.get("node_id")
                if isinstance(node_id, str):
                    allowed.add(node_id)
        return allowed

    def _load_raw_responses(
        self,
        output_dir: Path,
    ) -> list[dict[str, object]]:
        """Đọc log response LLM đã lưu trong output dir.

        Args:
            output_dir: Thư mục output.

        Returns:
            list[dict[str, object]]: Danh sách response đã lưu.
        """
        raw_path = output_dir / "raw_responses.json"
        if not raw_path.exists():
            return []
        try:
            data = FileUtil.load_json_file(file_path=raw_path)
        except (OSError, ValueError):
            self.logger.warning("Không đọc được raw_responses.json: %s", raw_path)
            return []
        return [item for item in data if isinstance(item, dict)]

    def _save_raw_responses(
        self,
        raw_responses: list[dict[str, object]],
        output_dir: Path,
    ) -> None:
        """Ghi toàn bộ response LLM vào một file JSON.

        Args:
            raw_responses: Danh sách response của các lần gọi LLM.
            output_dir: Thư mục output.
        """
        if not raw_responses:
            return
        FileUtil.save_json_file(
            data=raw_responses,
            dir=output_dir,
            file_name="raw_responses.json",
        )

    def _save_rows(
        self,
        rows_by_type: dict[str, list[QAItem]],
        output_dir: Path,
    ) -> None:
        """Ghi dataset ra file JSONL theo loại QA.

        Args:
            rows_by_type: Mapping qa_type -> rows.
            output_dir: Thư mục output.
        """
        content_rows = [row.model_dump() for row in rows_by_type.get("content", [])]
        scenario_rows = [row.model_dump() for row in rows_by_type.get("scenario", [])]
        FileUtil.save_jsonl_file(
            data=content_rows,
            dir=output_dir,
            file_name="content_qa.jsonl",
        )
        FileUtil.save_jsonl_file(
            data=scenario_rows,
            dir=output_dir,
            file_name="scenario_qa.jsonl",
        )

    def _build_run_fingerprint(
        self,
        selected_catalogs: list[dict[str, object]],
        qa_types: list[str],
        min_per_article: int,
        max_per_article: int,
        include_pending_review: bool,
    ) -> dict[str, object]:
        """Tạo dấu vân tay cho một lần chạy để đối chiếu checkpoint.

        Args:
            selected_catalogs: Catalog Article được chọn.
            qa_types: Danh sách loại QA.
            min_per_article: Số QA tối thiểu.
            max_per_article: Số QA tối đa.
            include_pending_review: Có dùng rule PENDING_REVIEW hay không.

        Returns:
            dict[str, object]: Dấu vân tay của lần chạy.
        """
        return {
            "article_ids": [
                str(catalog.get("article_id")) for catalog in selected_catalogs
            ],
            "qa_types": list(qa_types),
            "min_per_article": min_per_article,
            "max_per_article": max_per_article,
            "include_pending_review": include_pending_review,
            "prompt_version": PROMPT_VERSION,
            "llm_provider": self.settings.llm_provider,
            "llm_model": self.settings.llm_model,
        }

    def _load_checkpoint(
        self,
        output_dir: Path,
        fingerprint: dict[str, object],
    ) -> Optional[dict[str, object]]:
        """Đọc checkpoint nếu tồn tại và khớp cấu hình lần chạy.

        Args:
            output_dir: Thư mục output.
            fingerprint: Dấu vân tay của lần chạy hiện tại.

        Returns:
            Optional[dict[str, object]]: Dữ liệu checkpoint hợp lệ hoặc None.
        """
        checkpoint_path = output_dir / CHECKPOINT_FILE
        if not checkpoint_path.exists():
            return None
        try:
            data = FileUtil.load_json_file(file_path=checkpoint_path)
        except (FileNotFoundError, json.JSONDecodeError) as exc:
            self.logger.warning(
                "Không đọc được checkpoint %s: %s", checkpoint_path, exc
            )
            return None
        if not isinstance(data, dict):
            self.logger.warning(
                "Checkpoint %s không phải JSON object.", checkpoint_path
            )
            return None
        if data.get("fingerprint") != fingerprint:
            self.logger.warning(
                "Bỏ qua checkpoint %s vì cấu hình chạy không khớp.",
                checkpoint_path,
            )
            return None
        return data

    def _restore_checkpoint(
        self,
        checkpoint: dict[str, object],
        qa_types: list[str],
    ) -> tuple[
        dict[str, list[QAItem]],
        dict[str, int],
        dict[str, int],
        dict[str, int],
        set[str],
    ]:
        """Khôi phục rows và thống kê từ checkpoint.

        Args:
            checkpoint: Dữ liệu checkpoint.
            qa_types: Danh sách loại QA của lần chạy hiện tại.

        Returns:
            tuple: Rows theo loại, counters, generated_by_type, stats và task đã xong.
        """
        rows_by_type: dict[str, list[QAItem]] = {"content": [], "scenario": []}
        raw_rows = checkpoint.get("rows_by_type", {})
        if isinstance(raw_rows, dict):
            for qa_type in qa_types:
                raw_items = raw_rows.get(qa_type, [])
                if not isinstance(raw_items, list):
                    continue
                for raw_item in raw_items:
                    if not isinstance(raw_item, dict):
                        continue
                    try:
                        rows_by_type[qa_type].append(QAItem.model_validate(raw_item))
                    except Exception as exc:
                        self.logger.warning(
                            "Bỏ qua row checkpoint không hợp lệ: %s", exc
                        )

        counters = {
            "content": len(rows_by_type["content"]),
            "scenario": len(rows_by_type["scenario"]),
        }
        raw_generated = checkpoint.get("generated_by_type", {})
        generated_by_type = {
            qa_type: (
                int(raw_generated.get(qa_type, 0))
                if isinstance(raw_generated, dict)
                else len(rows_by_type[qa_type])
            )
            for qa_type in ("content", "scenario")
        }
        raw_stats = checkpoint.get("stats", {})
        stats = {
            key: int(raw_stats.get(key, 0)) if isinstance(raw_stats, dict) else 0
            for key in ("generated_rows", "rejected_rows", "retries")
        }
        raw_completed = checkpoint.get("completed_tasks", [])
        completed_tasks = (
            {str(value) for value in raw_completed if isinstance(value, str)}
            if isinstance(raw_completed, list)
            else set()
        )
        return rows_by_type, counters, generated_by_type, stats, completed_tasks

    def _save_checkpoint(
        self,
        output_dir: Path,
        fingerprint: dict[str, object],
        rows_by_type: dict[str, list[QAItem]],
        counters: dict[str, int],
        generated_by_type: dict[str, int],
        stats: dict[str, int],
        completed_tasks: set[str],
    ) -> None:
        """Lưu checkpoint và file JSONL tạm sau mỗi task.

        Args:
            output_dir: Thư mục output.
            fingerprint: Dấu vân tay của lần chạy.
            rows_by_type: Rows đã sinh theo loại QA.
            counters: Bộ đếm ID theo loại QA.
            generated_by_type: Số row thô đã sinh theo loại QA.
            stats: Thống kê tổng hợp.
            completed_tasks: Tập task đã hoàn thành.
        """
        checkpoint = {
            "version": 1,
            "fingerprint": fingerprint,
            "completed_tasks": sorted(completed_tasks),
            "rows_by_type": {
                qa_type: [row.model_dump() for row in rows]
                for qa_type, rows in rows_by_type.items()
            },
            "counters": counters,
            "generated_by_type": generated_by_type,
            "stats": stats,
        }
        FileUtil.save_json_object(
            data=checkpoint,
            dir=output_dir,
            file_name=CHECKPOINT_FILE,
        )
        for qa_type, file_name in PARTIAL_FILES.items():
            FileUtil.save_jsonl_file(
                data=[row.model_dump() for row in rows_by_type.get(qa_type, [])],
                dir=output_dir,
                file_name=file_name,
            )
        self.logger.info(
            "Đã lưu checkpoint: %s task hoàn thành, %s QA tạm.",
            len(completed_tasks),
            sum(len(rows) for rows in rows_by_type.values()),
        )

    def _clear_checkpoint(self, output_dir: Path) -> None:
        """Xóa checkpoint và các file JSONL tạm sau khi hoàn tất.

        Args:
            output_dir: Thư mục output.
        """
        for file_name in (CHECKPOINT_FILE, *PARTIAL_FILES.values()):
            (output_dir / file_name).unlink(missing_ok=True)

    def _save_prompt_snapshot(self, output_dir: Path) -> None:
        """Ghi snapshot prompt dùng trong lần sinh.

        Args:
            output_dir: Thư mục output.
        """
        prompts_dir = output_dir / "prompts"
        for file_name, content in build_prompt_snapshot().items():
            FileUtil.save_text_file(
                content=content,
                dir=prompts_dir,
                file_name=file_name,
            )
        few_shot_path = self._few_shot_path()
        if few_shot_path.exists():
            FileUtil.save_text_file(
                content=few_shot_path.read_text(encoding="utf-8"),
                dir=prompts_dir,
                file_name="few_shot_examples.json",
            )

    def _save_manifest(self, manifest: DatasetManifest, output_dir: Path) -> None:
        """Ghi manifest ra file JSON.

        Args:
            manifest: Manifest dataset.
            output_dir: Thư mục output.
        """
        FileUtil.save_json_object(
            data=manifest.model_dump(),
            dir=output_dir,
            file_name="manifest.json",
        )

    def _build_manifest(
        self,
        counts: ManifestCounts,
        split: ManifestSplit,
    ) -> DatasetManifest:
        """Tạo manifest dataset.

        Args:
            counts: Thống kê số lượng.
            split: Thông tin split.

        Returns:
            DatasetManifest: Manifest dataset.
        """
        return DatasetManifest(
            source_rules=_relative_source_rules(),
            source_version="1.0",
            generator=ManifestGenerator(
                provider=self.settings.llm_provider,
                model=self.settings.llm_model,
                prompt_version=PROMPT_VERSION,
            ),
            counts=counts,
            split=split,
        )

    def _build_qa_id(self, qa_type: str, index: int) -> str:
        """Tạo ID QA.

        Args:
            qa_type: Loại QA.
            index: Số thứ tự.

        Returns:
            str: QA ID.
        """
        prefix = "CONTENT" if qa_type == "content" else "SCENARIO"
        return f"QA_{prefix}_{index:06d}"

    def _get_llm_client(self) -> BaseLLMClient:
        """Lấy hoặc khởi tạo LLM client.

        Returns:
            BaseLLMClient: LLM client theo provider trong cấu hình.
        """
        if self._llm_client is None:
            self._llm_client = create_llm_client(settings=self.settings)
        return self._llm_client

    def _get_judge(self) -> QAJudge:
        """Lấy hoặc khởi tạo LLM judge.

        Returns:
            QAJudge: LLM judge.
        """
        if self._judge is None:
            self._judge = QAJudge(
                settings=self.settings,
                llm_client=self._llm_client,
            )
        return self._judge

    def _rules_path(self) -> Path:
        """Lấy đường dẫn rules set.

        Returns:
            Path: Đường dẫn rules set.
        """
        return FileUtil.get_data_dir() / "processed" / "rule_graph_context_all.json"

    def _nodes_path(self) -> Path:
        """Lấy đường dẫn nodes.json.

        Returns:
            Path: Đường dẫn nodes.json.
        """
        return FileUtil.get_data_dir() / "processed" / "nodes.json"

    def _few_shot_path(self) -> Path:
        """Lấy đường dẫn few-shot examples đã curate.

        Returns:
            Path: Đường dẫn file few-shot.
        """
        return FileUtil.get_data_dir() / "datasets" / "qa" / "few_shot_examples.json"

    def _validate_generation_params(
        self,
        min_per_article: int,
        max_per_article: int,
    ) -> None:
        """Kiểm tra tham số sinh QA.

        Args:
            min_per_article: Số QA tối thiểu.
            max_per_article: Số QA tối đa.

        Raises:
            CustomException: Khi tham số không hợp lệ.
        """
        if min_per_article < 1:
            raise CustomException(
                message="min_per_article phải >= 1.",
                status_code=400,
                error_code="INVALID_MIN_PER_ARTICLE",
            )
        if max_per_article < min_per_article:
            raise CustomException(
                message="max_per_article phải >= min_per_article.",
                status_code=400,
                error_code="INVALID_MAX_PER_ARTICLE",
            )

    def _validate_qa_types(self, qa_types: list[str]) -> None:
        """Kiểm tra danh sách loại QA.

        Args:
            qa_types: Danh sách loại QA.

        Raises:
            CustomException: Khi có loại QA không hợp lệ.
        """
        allowed = {"content", "scenario"}
        invalid = [qa_type for qa_type in qa_types if qa_type not in allowed]
        if invalid:
            raise CustomException(
                message=f"qa_type không hợp lệ: {invalid}",
                status_code=400,
                error_code="INVALID_QA_TYPE",
            )


def assign_split(article_ids: list[str], seed: int = 42) -> ManifestSplit:
    """Chia Article IDs thành train/val/test.

    Args:
        article_ids: Danh sách Article ID.
        seed: Seed random để cố định kết quả.

    Returns:
        ManifestSplit: Thông tin split.
    """
    unique_ids = sorted(set(article_ids))
    rng = random.Random(seed)
    rng.shuffle(unique_ids)

    total = len(unique_ids)
    if total == 0:
        return ManifestSplit()
    if total <= 2:
        return ManifestSplit(
            train_articles=unique_ids,
            val_articles=[],
            test_articles=[],
        )

    train_count = max(1, int(round(total * 0.8)))
    val_count = max(1, int(round(total * 0.1)))
    if train_count + val_count >= total:
        val_count = 1
        train_count = total - 2
    test_count = total - train_count - val_count
    if test_count < 1:
        test_count = 1
        train_count = total - val_count - test_count

    train_articles = sorted(unique_ids[:train_count])
    val_articles = sorted(unique_ids[train_count : train_count + val_count])
    test_articles = sorted(unique_ids[train_count + val_count :])
    return ManifestSplit(
        train_articles=train_articles,
        val_articles=val_articles,
        test_articles=test_articles,
    )


def _normalize_question(question: str) -> str:
    """Chuẩn hóa câu hỏi để kiểm tra trùng.

    Args:
        question: Câu hỏi.

    Returns:
        str: Câu hỏi đã chuẩn hóa.
    """
    lowered = question.lower().strip()
    lowered = re.sub(r"\s+", " ", lowered)
    lowered = re.sub(r"[\W_]+", " ", lowered, flags=re.UNICODE)
    return lowered.strip()


def _row_article_id(row: QAItem) -> str:
    """Suy ra Article ID của một QA row từ relevant_laws.

    Args:
        row: QA row.

    Returns:
        str: Article ID hoặc ``unknown`` nếu không xác định được.
    """
    for law in row.relevant_laws:
        article_id = extract_article_id(node_id=law.node_id)
        if article_id:
            return article_id
    return "unknown"


def _relative_source_rules() -> str:
    """Trả về đường dẫn provenance tương đối của rules set.

    Returns:
        str: Đường dẫn rules set tính từ repo root.
    """
    return "backend/data/processed/rule_graph_context_all.json"


def _judge_issues(result: JudgeResult) -> list[str]:
    """Tổng hợp vấn đề từ kết quả judge.

    Args:
        result: Kết quả judge.

    Returns:
        list[str]: Danh sách vấn đề.
    """
    issues = list(result.issues)
    issues.extend(result.unsupported_legal_claims)
    issues.extend(result.unsupported_scenario_details)
    failed_checks = [
        name
        for name in (
            "qa_type_correct",
            "question_answerable",
            "answer_correct",
            "answer_complete",
            "legal_grounding",
            "citations_support_claims",
            "restates_legal_content",
            "exceptions_handled",
        )
        if not bool(getattr(result, name))
    ]
    issues.extend(f"check_failed:{name}" for name in failed_checks)
    return issues
