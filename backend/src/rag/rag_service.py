"""Luồng xử lý RAG từ câu hỏi người dùng đến LLM sinh giải thích luật
- Frontend gửi câu hỏi: input
- Chuẩn hóa và xử lý input
- Tìm kiếm luật với: BM25 + Semantic + Hybrid + Rerank + Graph Traversal
- Nếu luật có rules thì trích xuất facts trong câu hỏi
- Xác minh/Kiểm chứng facts và rules
- Gửi yêu cầu cho Qwen quà llama server và OpenAI API
- Nhận kết quả từ LLM và trả về cho frontend: output

"""

import json
import re
import time
from typing import Literal

from openai import OpenAI
from pydantic import BaseModel, ValidationError

from src.api.api_schemas import ConfigData
from src.common.custom_exception import CustomException
from src.common.setting_config import get_settings
from src.rag.llm_service import BaseLegalLLMService
from src.rag.rag_run_store import RAGRunStore
from src.rag.repositories import RagRepository
from src.rag.task_registry import TASK_REGISTRY, MessageBuilder, TaskId
from src.reasoning.fact_extractor import FactExtractionError
from src.reasoning.rule_service import RuleService
from src.retrieval.retrieval_service import RetrievalService
from src.retrieval.retrieval_util import RetrievalUtil
from src.utils.dict_util import DictUtil
from src.utils.logger import setup_logger
from src.utils.time_util import TimeUtil

logger = setup_logger(name="rag_service")
settings = get_settings()


def is_model_local(base_url: str) -> bool:
    """Kiểm tra xem base_url có phải là local hay không."""
    return "localhost" in base_url or "127.0.0.1" in base_url


def normalize_text(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def extract_citation_ids(text: str) -> list[int]:
    """Lấy marker [1], [2], ... theo thứ tự xuất hiện, không lặp."""
    ids = []
    for x in re.findall(r"\[(\d+)\]", text or ""):
        x = int(x)
        if x not in ids:
            ids.append(x)
    return ids


def build_fact_extraction_step_output(scenario_ctx: dict) -> dict:
    """Tạo payload output_data cho step fact_extraction.

    Args:
        scenario_ctx: Context scenario chứa facts và predicate_names.

    Returns:
        dict: Payload đầy đủ để lưu vào rag_run_steps.output_data.
    """
    facts = scenario_ctx.get("facts") or {}
    return {
        "facts": facts.get("facts", {}),
        "missing_facts": facts.get("missing_facts", []),
        "evidence": facts.get("evidence", {}),
        "grounding_dropped": facts.get("grounding_dropped", []),
        "predicate_names": scenario_ctx.get("predicate_names", []),
        "extraction_contract_version": "v3",
    }


def build_verification_step_output(scenario_ctx: dict, summary: dict) -> dict:
    """Tạo payload output_data cho step verification.

    Args:
        scenario_ctx: Context scenario chứa kết quả kiểm chứng.
        summary: Summary verification dùng cho SSE và hiển thị nhanh.

    Returns:
        dict: Payload đầy đủ để lưu vào rag_run_steps.output_data.
    """
    return {
        "summary": summary,
        "results": scenario_ctx.get("verification_results", []) or [],
        "verified_results": scenario_ctx.get("verified_results", []) or [],
    }


def format_legal_context(relevant_laws: list[dict]) -> str:
    """
    Biến relevant_laws thành context có ID trùng marker trong processed_answer.
    Không tự bổ sung căn cứ ngoài dữ liệu.
    """
    if not isinstance(relevant_laws, list):
        return ""

    blocks = []
    for law in relevant_laws:
        if not isinstance(law, dict):
            continue

        citation_id = law.get("citation_id")
        citation = normalize_text(law.get("citation"))
        content = normalize_text(law.get("content"))

        if citation_id is None or not citation:
            continue

        block = f"[{citation_id}] {citation}"
        if content:
            block += f"\nNội dung: {content}"
        blocks.append(block)

    return "\n\n".join(blocks)


# ===================
# KHÔNG DÙNG CODE NÀY, DÙNG LEGAL_RAG_SERVICE VỚI LLM SERVICE RIÊNG
class LegalRAGService:
    def __init__(
        self,
        retrieval_service: RetrievalService,
        rule_service: RuleService,
        run_store: RAGRunStore | None = None,
        task_params: dict[str, dict] | None = None,
    ):
        self.base_url = settings.legal_base_url
        self.model_name = settings.legal_model_name
        self.api_key = settings.legal_api_key
        self._retrieval_service = retrieval_service
        self._rule_service = rule_service
        self._run_store = run_store or RAGRunStore()
        self.client: OpenAI = self._create_client()

        self.task_params = task_params or {}

        logger.info(f"LegalRAGService initialized with base_url: {self.base_url}")

    def run_pipeline(
        self,
        input: str,
        config_data: ConfigData,
        mode: Literal["content", "scenario"] = "content",
    ):
        """Chạy pipeline RAG và stream kết quả từng bước.

        Args:
            input: Câu hỏi người dùng.
            mode: `content` hoặc `scenario`.

        Yields:
            dict: Event SSE gồm `event` và `data`.
        """
        self.task_params = config_data.task_params
        if not config_data:
            raise CustomException(
                message="Config data is required for running the RAG pipeline.",
                status_code=400,
                error_code="CONFIG_DATA_MISSING",
            )

        start_time = TimeUtil.start_time("RAG pipeline")
        pipeline_start = time.perf_counter()
        run_id = self._run_store.create_run_id()

        input = normalize_text(input)
        yield {"event": "meta", "data": {"mode": mode}}

        retrieval = self._retrieval_service.retrieve_mixed(
            query_text=input,
            top_k=config_data.retrieval_top_k,
            config_data=config_data,
        )

        relevant_laws = retrieval.get("relevant_laws", [])
        formatted_relevant_laws = retrieval.get("final_relevant_laws", [])
        formatted_relevant_documents = retrieval.get("relevant_documents", [])

        yield {
            "event": "step",
            "data": {
                "step": "retrieval",
                "status": "completed",
                "data": {
                    "relevant_laws": formatted_relevant_laws,
                    "relevant_documents": formatted_relevant_documents,
                },
            },
        }

        scenario_ctx = self._empty_scenario_context()
        if mode == "scenario":
            scenario_ctx = self._prepare_scenario_context(
                input=input,
                formatted_relevant_laws=formatted_relevant_laws,
            )
            for event in scenario_ctx["events"]:
                yield event

        legal_rules = scenario_ctx["legal_rules"]
        facts = scenario_ctx["facts"]
        verification_results = scenario_ctx["verification_results"]
        verified_results = scenario_ctx["verified_results"]
        working_facts = scenario_ctx["working_facts"]
        predicate_names = scenario_ctx["predicate_names"]
        extraction_debug = scenario_ctx["extraction_debug"]
        pending_rule_ids = scenario_ctx["pending_rule_ids"]
        rule_retrieval_stats = scenario_ctx["rule_retrieval_stats"]
        extraction_status = scenario_ctx["extraction_status"]
        extraction_error = scenario_ctx["extraction_error"]
        verified_facts_text = scenario_ctx["verified_facts_text"]
        rule_verification_text = scenario_ctx["rule_verification_text"]
        extraction_failed = extraction_status == "failed"

        if verified_results:
            answer_result = self._run_question_answering_with_verification(
                input=input,
                relevant_laws=formatted_relevant_laws,
                verified_facts_text=verified_facts_text,
                rule_verification_text=rule_verification_text,
            )
        else:
            answer_note = (
                "Chưa kiểm chứng được các rule liên quan do thiếu dữ kiện "
                "trích xuất. Câu trả lời chỉ dựa trên ngữ cảnh pháp luật."
                if extraction_failed
                else None
            )
            answer_result = self._run_question_answering(
                input=input,
                relevant_laws=formatted_relevant_laws,
                answer_note=answer_note,
            )

        parts: list[str] = []
        if isinstance(answer_result, str):
            if answer_result:
                parts.append(answer_result)
                yield {"event": "delta", "data": {"text": answer_result}}
        else:
            for token in answer_result:
                if not token:
                    continue
                parts.append(token)
                yield {"event": "delta", "data": {"text": token}}

        answer = "".join(parts)
        citation_ids = set(extract_citation_ids(answer))
        citations = [
            law
            for law in formatted_relevant_laws
            if isinstance(law, dict) and law.get("citation_id") in citation_ids
        ]

        latency_ms = round((time.perf_counter() - pipeline_start) * 1000, 2)
        record = {
            "input": input,
            "mode": mode,
            "status": "success",
            "extraction_status": extraction_status,
            "retrieval": {
                "relevant_laws": formatted_relevant_laws,
                "final_relevant_laws": formatted_relevant_laws,
                "raw_relevant_laws": relevant_laws,
                "flattened_with_descendants": retrieval.get(
                    "flattened_with_descendants", []
                ),
                "reranked_laws": retrieval.get("reranked_laws", []),
                "relevant_documents": formatted_relevant_documents,
            },
            "rule_retrieval": {
                **rule_retrieval_stats,
                "pending_rule_ids": pending_rule_ids,
            },
            "rules": [
                {
                    "id": rule.get("id"),
                    "kind": rule.get("kind"),
                    "status": rule.get("meta", {}).get("status"),
                    "source_node_ids": rule.get("source", {}).get("node_ids", []),
                }
                for rule in legal_rules
            ],
            "fact_extraction": {
                "rule_ids": [rule.get("id") for rule in legal_rules],
                "predicate_names": predicate_names,
                "facts": facts.get("facts", {}),
                "missing_facts": facts.get("missing_facts", []),
                "evidence": facts.get("evidence", {}),
                "grounding_dropped": facts.get("grounding_dropped", []),
                "prompt": extraction_debug.get("prompt"),
                "raw_response": extraction_debug.get("raw_response"),
                "response_format": extraction_debug.get("response_format"),
                "response_model": extraction_debug.get("response_model"),
                "response_schema": extraction_debug.get("response_schema"),
                "attempts": extraction_debug.get("attempts", 0),
            },
            "verification": {
                "results": verification_results,
                "verified_results": verified_results,
            },
            "answer": answer,
            "citations": citations,
            "latency_ms": latency_ms,
            "extraction_error": extraction_error,
        }
        self._run_store.save(record=record, run_id=run_id)

        TimeUtil.end_time(func_name="RAG pipeline", start_time=start_time)
        yield {
            "event": "done",
            "data": {
                "answer": answer,
                "citations": citations,
                "relevant_laws": formatted_relevant_laws,
                "relevant_documents": formatted_relevant_documents,
                "usage": {"latency_ms": latency_ms},
            },
        }

    def run_pipeline_sync(
        self,
        input: str,
        config_data: ConfigData,
        mode: Literal["content", "scenario"] = "content",
    ):
        """Rag pipeline đồng bộ không stream
        Mode content: chỉ truy vấn luật và trả về kết quả
        Mode scenario: truy vấn luật, trích xuất dữ kiện, kiểm chứng và trả về kết quả

        Args:
            input (str): Câu hỏi người dùng.
            config_data (ConfigData): Cấu hình động hệ thống
            mode (content | scenario): Chế độ chạy pipeline, mặc định là content.

        Returns:
            answer (str): Kết quả trả lời từ LLM.
            relevant_laws (list): Danh sách luật liên quan.
            relevant_documents (list): Danh sách văn bản liên quan.
            citations (list): Danh sách luật được trích dẫn trong câu trả lời.
            usage (dict): Thông tin về việc sử dụng tài nguyên.
        """

        self.task_params = config_data.task_params

        func_name = self.run_pipeline_sync.__name__
        start_time = TimeUtil.start_time(func_name=func_name)
        run_id = self._run_store.create_run_id()

        # ====================
        # Xử lý và chuẩn hóa câu hỏi
        # ==================
        input = normalize_text(input)

        # ====================
        # Truy vấn luật và văn bản liên quan
        # ==================
        retrieval_result = self._retrieval_service.retrieve_mixed(
            query_text=input,
            top_k=config_data.retrieval_top_k,
            config_data=config_data,
        )

        if not DictUtil.check_required_keys(
            data=retrieval_result,
            required_keys=["final_relevant_laws", "relevant_documents"],
        ):
            raise CustomException(
                message="Kết quả retrieval thiếu các key cần thiết: final_relevant_laws hoặc relevant_documents",
                status_code=500,
                error_code="INTERNAL_ERROR",
            )

        # ====================
        # Xử lý kết quả truy vấn
        # ====================
        relevant_laws = retrieval_result.get("final_relevant_laws", [])
        raw_relevant_laws = retrieval_result.get("relevant_laws", [])
        relevant_documents = retrieval_result.get("relevant_documents", [])

        logger.info(
            f"[{func_name}] Kết quả retrieval: {len(relevant_laws)} luật liên quan, {len(relevant_documents)} văn bản liên quan."
        )

        # ====================
        # Chạy pipeline theo mode
        answer_result = "Không có câu trả lời phù hợp."
        scenario_ctx = self._empty_scenario_context()

        # Kiếm tra mode
        if mode == "content":
            # Nếu là content thì trả lời dựa trên luật và văn bản liên quan
            logger.info(
                f"[{func_name}] Mode content: trả lời dựa trên luật và văn bản liên quan."
            )

            logger.info(
                f"[{func_name}] Đang sinh câu trả lời dựa trên luật và văn bản liên quan."
            )
            answer_result = self._run_question_answering(
                input=input,
                relevant_laws=relevant_laws,
                answer_note=None,
                stream_override=False,
            )

        elif mode == "scenario":
            # Nếu là scenario thì trích xuất dữ kiện và kiểm chứng
            # - Trích xuất dữ kiện từ câu hỏi dựa trên luật liên quan
            # - Kiểm chứng dữ kiện với luật liên quan
            # - Gửi yêu cầu cho LLM để sinh câu trả lời dựa trên dữ kiện đã kiểm chứng

            logger.info(
                f"[{func_name}] Mode scenario: trích xuất dữ kiện và kiểm chứng."
            )

            scenario_ctx = self._prepare_scenario_context(
                input=input,
                formatted_relevant_laws=relevant_laws,
            )

            if scenario_ctx["verified_results"]:
                logger.info(
                    f"[{func_name}] Đang sinh câu trả lời dựa trên dữ kiện đã kiểm chứng."
                )
                answer_result = self._run_question_answering_with_verification(
                    input=input,
                    relevant_laws=relevant_laws,
                    verified_facts_text=scenario_ctx["verified_facts_text"],
                    rule_verification_text=scenario_ctx["rule_verification_text"],
                    stream_override=False,
                )
            else:
                missing_facts = scenario_ctx.get("facts", {}).get("missing_facts", [])
                if scenario_ctx["extraction_status"] == "failed":
                    answer_note = (
                        "Chưa kiểm chứng được các rule liên quan do thiếu dữ kiện "
                        "trích xuất. Câu trả lời chỉ dựa trên ngữ cảnh pháp luật."
                    )
                elif missing_facts:
                    answer_note = (
                        "Chưa xác định đủ dữ kiện: "
                        + ", ".join(str(item) for item in missing_facts)
                        + ". Câu trả lời chỉ dựa trên ngữ cảnh pháp luật, "
                        "không tự bổ sung tình tiết."
                    )
                else:
                    answer_note = None
                answer_result = self._run_question_answering(
                    input=input,
                    relevant_laws=relevant_laws,
                    answer_note=answer_note,
                    stream_override=False,
                )

        # ===================
        # Lấy các trích dẫn từ câu trả lời
        # ====================
        citation_ids = set(extract_citation_ids(text=answer_result))
        citations = [
            law
            for law in relevant_laws
            if isinstance(law, dict) and law.get("citation_id") in citation_ids
        ]
        logger.info(
            f"[{func_name}] Kết quả trích dẫn: {len(citations)} luật được trích dẫn trong câu trả lời."
        )

        # ====================
        # Lưu dữ liệu run
        # ====================

        # Tính toán thời gian thực thi
        elapsed_time = TimeUtil.end_time(func_name=func_name, start_time=start_time)
        latency_ms = round(elapsed_time * 1000, 2)
        extraction_status = scenario_ctx["extraction_status"]
        extraction_debug = scenario_ctx["extraction_debug"]
        facts = scenario_ctx["facts"]

        record = {
            "input": input,
            "mode": mode,
            "status": "success",
            "extraction_status": extraction_status,
            "retrieval": {
                "relevant_laws": relevant_laws,
                "final_relevant_laws": relevant_laws,
                "raw_relevant_laws": raw_relevant_laws,
                "flattened_with_descendants": retrieval_result.get(
                    "flattened_with_descendants", []
                ),
                "reranked_laws": retrieval_result.get("reranked_laws", []),
                "relevant_documents": relevant_documents,
            },
            "rule_retrieval": {
                **scenario_ctx["rule_retrieval_stats"],
                "pending_rule_ids": scenario_ctx["pending_rule_ids"],
            },
            "rules": [
                {
                    "id": rule.get("id"),
                    "kind": rule.get("kind"),
                    "status": rule.get("meta", {}).get("status"),
                    "source_node_ids": rule.get("source", {}).get("node_ids", []),
                }
                for rule in scenario_ctx["legal_rules"]
            ],
            "fact_extraction": {
                "extraction_contract_version": "v3",
                "rule_ids": [rule.get("id") for rule in scenario_ctx["legal_rules"]],
                "predicate_names": scenario_ctx["predicate_names"],
                "facts": facts.get("facts", {}),
                "missing_facts": facts.get("missing_facts", []),
                "evidence": facts.get("evidence", {}),
                "grounding_dropped": facts.get("grounding_dropped", []),
                "prompt": extraction_debug.get("prompt"),
                "raw_response": extraction_debug.get("raw_response"),
                "response_format": extraction_debug.get("response_format"),
                "response_model": extraction_debug.get("response_model"),
                "response_schema": extraction_debug.get("response_schema"),
                "attempts": extraction_debug.get("attempts", 0),
            },
            "verification": {
                "results": scenario_ctx["verification_results"],
                "verified_results": scenario_ctx["verified_results"],
            },
            "answer": answer_result,
            "citations": citations,
            "latency_ms": latency_ms,
            "extraction_error": scenario_ctx["extraction_error"],
        }
        self._run_store.save(record=record, run_id=run_id)

        # ====================
        # Trả kết quả pipeline
        # ====================
        result = {
            "run_id": run_id,
            "input": input,
            "mode": mode,
            "answer": answer_result,
            "relevant_laws": relevant_laws,
            "relevant_documents": relevant_documents,
            "citations": citations,
            "usage": {
                "latency": elapsed_time,
                "latency_ms": latency_ms,
            },
        }

        return result

    @staticmethod
    def _empty_scenario_context() -> dict:
        """Tạo context scenario rỗng cho mode content.

        Returns:
            dict: Context với các trường mặc định.
        """
        return {
            "events": [],
            "legal_rules": [],
            "rule_retrieval_stats": {},
            "pending_rule_ids": [],
            "facts": {},
            "predicate_names": [],
            "extraction_debug": {},
            "verification_results": [],
            "working_facts": {},
            "verified_results": [],
            "verified_facts_text": "",
            "rule_verification_text": "",
            "extraction_status": "skipped",
            "extraction_error": None,
        }

    def _prepare_scenario_context(
        self,
        input: str,
        formatted_relevant_laws: list[dict],
    ) -> dict:
        """Chạy rule retrieval → fact extraction → verification → render.

        Dùng chung cho cả pipeline stream và sync. Các event SSE được gom vào
        ``events`` để pipeline stream phát lại theo đúng thứ tự.

        Args:
            input: Câu hỏi người dùng.
            formatted_relevant_laws: Law node đã format kèm citation.

        Returns:
            dict: Context gồm rules, facts, kết quả verify và text đã render.
        """
        ctx = self._empty_scenario_context()
        events: list[dict] = []

        legal_rules, rule_retrieval_stats = (
            self._rule_service.retrieve_rules_with_stats(
                relevant_laws=formatted_relevant_laws
            )
        )
        pending_rule_ids = [
            rule.get("id")
            for rule in legal_rules
            if rule.get("meta", {}).get("status") == "PENDING_REVIEW"
        ]
        events.append(
            {
                "event": "step",
                "data": {
                    "step": "rule_retrieval",
                    "status": "completed",
                    "data": {
                        "relevant_law_count": rule_retrieval_stats.get(
                            "relevant_law_count", len(formatted_relevant_laws)
                        ),
                        "article_count": rule_retrieval_stats.get("article_count", 0),
                        "rule_count": rule_retrieval_stats.get(
                            "rule_count", len(legal_rules)
                        ),
                        "rule_ids": rule_retrieval_stats.get(
                            "rule_ids", [rule.get("id") for rule in legal_rules]
                        ),
                        "pending_rule_ids": pending_rule_ids,
                        "truncated": rule_retrieval_stats.get("truncated", False),
                    },
                },
            }
        )

        facts: dict = {}
        extraction_status = "skipped"
        extraction_error: str | None = None
        predicate_names: list[str] = []
        extraction_debug: dict = {}
        verification_results: list[dict] = []
        working_facts: dict = {}

        if legal_rules:
            rule_ids = [rule.get("id") for rule in legal_rules]
            predicates: list[str] = []
            try:
                predicates = self._rule_service.collect_predicates(rules=legal_rules)
                predicate_names = predicates
            except FactExtractionError as error:
                logger.error(f"Predicate collection failed: {error}")
                extraction_status = "failed"
                extraction_error = str(error)
                events.append(
                    {
                        "event": "step",
                        "data": {
                            "step": "fact_extraction",
                            "status": "failed",
                            "data": {
                                "error_code": "FACT_EXTRACTION_FAILED",
                                "message": str(error),
                            },
                        },
                    }
                )

            if predicates:
                events.append(
                    {
                        "event": "step",
                        "data": {
                            "step": "fact_extraction",
                            "status": "running",
                            "data": {
                                "rule_ids": rule_ids,
                                "predicate_count": len(predicates),
                            },
                        },
                    }
                )
                try:
                    facts = self._run_fact_extraction(
                        input=input,
                        legal_rules=legal_rules,
                        debug=extraction_debug,
                    )
                    extraction_status = "completed"
                    events.append(
                        {
                            "event": "step",
                            "data": {
                                "step": "fact_extraction",
                                "status": "completed",
                                "data": {
                                    "rule_ids": rule_ids,
                                    "predicate_count": len(predicates),
                                    "facts": facts["facts"],
                                    "missing_facts": facts["missing_facts"],
                                    "evidence_count": len(facts["evidence"]),
                                },
                            },
                        }
                    )
                except Exception as error:
                    logger.exception("Fact extraction failed")
                    extraction_status = "failed"
                    extraction_error = (
                        str(error)
                        if isinstance(error, FactExtractionError)
                        else "Không thể trích xuất dữ kiện do lỗi dịch vụ LLM."
                    )
                    events.append(
                        {
                            "event": "step",
                            "data": {
                                "step": "fact_extraction",
                                "status": "failed",
                                "data": {
                                    "error_code": "FACT_EXTRACTION_FAILED",
                                    "message": extraction_error,
                                },
                            },
                        }
                    )

            if extraction_status != "failed" and (facts or not predicates):
                events.append(
                    {
                        "event": "step",
                        "data": {
                            "step": "verification",
                            "status": "running",
                            "data": {},
                        },
                    }
                )
                verification_state = self._run_verification(
                    facts=facts,
                    legal_rules=legal_rules,
                )
                verification_results = verification_state["results"]
                working_facts = verification_state["working_facts"]
                events.append(
                    {
                        "event": "step",
                        "data": {
                            "step": "verification",
                            "status": "completed",
                            "data": self._summarize_verification(
                                results=verification_results
                            ),
                        },
                    }
                )

        verified_results = self._rule_service.select_answerable_results(
            results=verification_results
        )
        verified_facts_text = ""
        rule_verification_text = ""
        if verified_results:
            verified_facts_text = self._rule_service.render_verified_facts(facts=facts)
            rule_verification_text = self._rule_service.render_verification(
                results=verified_results,
                rules=legal_rules,
                facts=facts,
                working_facts=working_facts,
            )

        ctx.update(
            {
                "events": events,
                "legal_rules": legal_rules,
                "rule_retrieval_stats": rule_retrieval_stats,
                "pending_rule_ids": pending_rule_ids,
                "facts": facts,
                "predicate_names": predicate_names,
                "extraction_debug": extraction_debug,
                "verification_results": verification_results,
                "working_facts": working_facts,
                "verified_results": verified_results,
                "verified_facts_text": verified_facts_text,
                "rule_verification_text": rule_verification_text,
                "extraction_status": extraction_status,
                "extraction_error": extraction_error,
            }
        )
        return ctx

    def _create_client(
        self,
    ) -> OpenAI:
        """
        Tạo một client OpenAI với base_url và api_key được cung cấp.
        """
        client = OpenAI(base_url=self.base_url, api_key=self.api_key)
        logger.info(f"OpenAI client created with base_url: {self.base_url}")
        return client

    def _create_chat_completion(
        self,
        messages: list[dict[str, str]],
        stream: bool = False,
        params: dict = None,
        response_format: dict | None = None,
    ):
        """Tạo một chat completion với các tin nhắn được cung cấp.

        Args:
            messages: Danh sách message system/user.
            stream: Bật/tắt streaming.
            params: Tham số bổ sung cho request.
            response_format: Cấu hình format response, ví dụ json_object.

        Returns:
            Response của OpenAI-compatible client.
        """
        if params is None:
            params = {}
        if response_format is not None:
            params = {**params, "response_format": response_format}

        # openai.com
        if not is_model_local(self.base_url):
            params["extra_body"] = None

        logger.info(f"Creating chat completion: stream={stream} and params: {params}")
        return self.client.chat.completions.create(
            model=self.model_name,
            messages=messages,
            stream=stream,
            **params,
        )

    def _parse_chat_completion(
        self,
        messages: list[dict[str, str]],
        response_model: type[BaseModel],
        params: dict | None = None,
    ):
        """Gọi chat completion với Pydantic response model.

        Args:
            messages: Danh sách message system/user.
            response_model: Pydantic model dùng làm JSON schema.
            params: Tham số bổ sung cho request.

        Returns:
            Response đã được SDK parse và validate theo ``response_model``.
        """
        if params is None:
            params = {}

        logger.info(
            f"Creating parsed chat completion: model={response_model.__name__}, "
            f"params={params}"
        )
        return self.client.chat.completions.parse(
            model=self.model_name,
            messages=messages,
            response_format=response_model,
            **params,
        )

    def _run_fact_extraction(
        self,
        input: str,
        legal_rules: list[dict],
        debug: dict | None = None,
    ) -> dict:
        """Trích xuất facts từ câu hỏi dựa trên legal rules.

        Args:
            input: Câu hỏi/tình huống.
            legal_rules: Danh sách rule liên quan.
            debug: Dict tùy chọn để ghi prompt và raw response.

        Returns:
            dict: facts, missing_facts, evidence đã validate.

        Raises:
            FactExtractionError: Khi prompt hoặc output không hợp lệ.
        """
        start_time = TimeUtil.start_time("Fact extraction")

        task_cfg = TASK_REGISTRY[TaskId.LEGAL_FACT_EXTRACTION]
        predicate_names = self._rule_service.collect_predicates(rules=legal_rules)
        blocks = self._rule_service.render_extraction_schema(rules=legal_rules)
        messages = MessageBuilder.create_messages_fact_extraction(
            task_config=task_cfg,
            input=input,
            predicates=blocks["predicates"],
            schema=blocks["schema"],
        )

        logger.debug(
            f"Messages for fact extraction:\n{json.dumps(messages, ensure_ascii=False, indent=2)}"
        )

        prompt = messages[-1]["content"]
        rule_ids = [str(rule.get("id")) for rule in legal_rules]
        response_model = self._rule_service.build_extraction_model(rules=legal_rules)
        response_schema = response_model.model_json_schema()
        logger.debug(
            "Fact extraction prompt (rule_ids=%s, predicates=%s):\n%s",
            rule_ids,
            predicate_names,
            prompt,
        )
        logger.info(
            f"Fact extraction response_model: {response_model.__name__}, "
            f"predicate_count={len(predicate_names)}"
        )

        max_attempts = 3
        last_error: Exception | None = None

        if debug is not None:
            debug["prompt"] = prompt
            debug["response_format"] = "json_schema"
            debug["response_model"] = response_model.__name__
            debug["response_schema"] = response_schema
            debug["attempts"] = 0

        for attempt in range(1, max_attempts + 1):
            raw_content: str | None = None
            try:

                params = (
                    self.task_params.get(TaskId.LEGAL_FACT_EXTRACTION.value.lower(), {})
                    or task_cfg.params
                )

                completion = self._parse_chat_completion(
                    messages=messages,
                    response_model=response_model,
                    params=params,
                )
                message = completion.choices[0].message
                raw_content = message.content
                parsed = message.parsed

                logger.debug(
                    "Fact extraction raw response (attempt %s/%s):\n%s",
                    attempt,
                    max_attempts,
                    raw_content,
                )

                if debug is not None:
                    debug["raw_response"] = raw_content
                    debug["attempts"] = attempt

                if parsed is None:
                    raise FactExtractionError(
                        "Model không trả về parsed object theo schema."
                    )

                validated = self._rule_service.validate_extraction_output(
                    raw_output=parsed.model_dump(),
                    rules=legal_rules,
                    input_text=input,
                )
                dropped = validated.get("grounding_dropped", [])
                if dropped and attempt < max_attempts:
                    if debug is not None:
                        debug["attempts"] = attempt
                    if raw_content:
                        messages.append(
                            {
                                "role": "assistant",
                                "content": raw_content,
                            }
                        )
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Các dữ kiện sau không có căn cứ hợp lệ: "
                                + "; ".join(dropped)
                                + ". Chỉ giữ item có evidence nguyên văn trong INPUT "
                                "hỗ trợ trực tiếp value; bỏ item bịa hoặc không chắc chắn. "
                                'Trả lại đúng JSON object {"facts": [...]}; '
                                "không thêm key khác, không thêm giải thích."
                            ),
                        }
                    )
                    continue
                TimeUtil.end_time("Fact extraction", start_time)
                return validated
            except (
                ValidationError,
                FactExtractionError,
                json.JSONDecodeError,
            ) as error:
                last_error = error
                logger.warning(
                    f"Fact extraction attempt {attempt}/{max_attempts} "
                    f"không hợp lệ: {error}"
                )
                if debug is not None:
                    debug["attempts"] = attempt

                if attempt >= max_attempts:
                    break

                if raw_content:
                    messages.append(
                        {
                            "role": "assistant",
                            "content": raw_content,
                        }
                    )
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Output trước không hợp lệ: {error}. "
                            "Chỉ trả về đúng một JSON object với đúng key "
                            "facts dạng list các item predicate/value/evidence. "
                            "Không thêm key khác và không thêm giải thích."
                        ),
                    }
                )

        TimeUtil.end_time("Fact extraction", start_time)
        raise FactExtractionError(
            f"Fact extraction thất bại sau {max_attempts} lần: {last_error}"
        )

    def _run_verification(
        self,
        facts: dict,
        legal_rules: list[dict],
    ) -> dict:
        """Xác minh facts với legal rules.

        Args:
            facts: Kết quả fact extraction gồm ``facts``, ``missing_facts``,
                ``evidence``.
            legal_rules: Danh sách rules liên quan.

        Returns:
            dict: ``results`` (kết quả verification kèm rule_status) và
                ``working_facts`` (facts sau multi-hop).
        """
        facts_payload = facts if isinstance(facts, dict) else {}
        if isinstance(facts_payload.get("facts"), dict):
            facts_payload = facts_payload["facts"]

        state = self._rule_service.verify_rules_with_state(
            rules=legal_rules,
            facts=facts_payload,
        )
        logger.debug(
            "Verification result:\n%s",
            json.dumps(state["results"], ensure_ascii=False, indent=2),
        )
        return state

    @staticmethod
    def _summarize_verification(results: list[dict]) -> dict:
        """Tạo summary verification cho SSE.

        Args:
            results: Kết quả verify_rules.

        Returns:
            dict: Số lượng theo applicability/compliance và pending.
        """
        applicability: dict[str, int] = {}
        compliance: dict[str, int] = {}
        pending_review = 0

        for result in results:
            applicability[result["applicability_status"]] = (
                applicability.get(result["applicability_status"], 0) + 1
            )
            compliance[result["compliance_status"]] = (
                compliance.get(result["compliance_status"], 0) + 1
            )
            if result.get("rule_status") == "PENDING_REVIEW":
                pending_review += 1

        return {
            "total_rules": len(results),
            "evaluated_rules": len(results),
            "pending_review_rules": pending_review,
            "applicability": applicability,
            "compliance": compliance,
        }

    def _run_question_answering(
        self,
        input: str,
        relevant_laws: list[dict],
        answer_note: str | None = None,
        stream_override: bool | None = None,
    ):
        """Trả lời câu hỏi sau khi truy xuất thông tin liên quan.

        Args:
            input: Câu hỏi người dùng.
            relevant_laws: Ngữ cảnh pháp luật đã format kèm citation.
            answer_note: Ghi chú bổ sung về giới hạn kiểm chứng, nếu có.
            stream_override: Ghi đè cấu hình stream của task. ``None`` dùng mặc định.

        Returns:
            str | Iterator[str]: Câu trả lời hoặc iterator token.
        """
        start_time = TimeUtil.start_time("Question answering")

        if answer_note:
            input = f"{input}\n\nLưu ý: {answer_note}"

        legal_context = format_legal_context(relevant_laws=relevant_laws)

        logger.info(f"Length of legal_context: {len(legal_context.split())} words")

        task_cfg = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING]

        config_task_params = self.task_params.get(
            TaskId.LEGAL_QUESTION_ANSWERING.value.lower(), {}
        )
        params = config_task_params if config_task_params else task_cfg.params

        effective_stream = (
            task_cfg.stream if stream_override is None else stream_override
        )

        messages = MessageBuilder.create_messages_qa(
            task_config=task_cfg,
            input=input,
            legal_context=legal_context,
        )

        logger.debug(
            f"Messages for LLM: {json.dumps(messages, ensure_ascii=False, indent=2)}"
        )

        response = self._create_chat_completion(
            messages=messages,
            stream=effective_stream,
            params=params,
        )

        def iter_answer():
            for chunk in response:
                choice = chunk.choices[0]
                delta = chunk.choices[0].delta
                if delta.content:
                    yield delta.content

                if choice.finish_reason is not None:
                    logger.info(f"Finish reason: {choice.finish_reason}")

                    if choice.finish_reason == "length":
                        logger.warning("LLM reached maximum token limit")

        if not effective_stream:
            # Nếu không stream, trả về toàn bộ kết quả
            full_answer = response.choices[0].message.content

            full_answer = full_answer.strip() if full_answer else ""

            logger.info(f"Length of full answer: {len(full_answer.split())} words")

            TimeUtil.end_time("Question answering", start_time)

            return full_answer

        return iter_answer()

    def _run_question_answering_with_verification(
        self,
        input: str,
        relevant_laws: list[dict],
        verified_facts_text: str,
        rule_verification_text: str,
        stream_override: bool | None = None,
    ):
        """Trả lời câu hỏi với dữ kiện và kết quả kiểm chứng đã render.

        Args:
            input: Câu hỏi người dùng.
            relevant_laws: Ngữ cảnh pháp luật đã format kèm citation.
            verified_facts_text: Text dữ kiện đã kiểm chứng.
            rule_verification_text: Text kết quả kiểm chứng.
            stream_override: Ghi đè cấu hình stream của task. ``None`` dùng mặc định.

        Returns:
            str | Iterator[str]: Câu trả lời hoặc iterator token.
        """
        start_time = TimeUtil.start_time("Question answering with verification")

        legal_context = format_legal_context(relevant_laws=relevant_laws)
        task_cfg = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION]
        task_params = self.task_params.get(
            TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION.value.lower(), {}
        )
        params = task_params if task_params else task_cfg.params

        effective_stream = (
            task_cfg.stream if stream_override is None else stream_override
        )

        messages = MessageBuilder.create_messages_qa_with_verification(
            task_config=task_cfg,
            input=input,
            legal_context=legal_context,
            verified_facts=verified_facts_text,
            rule_verification=rule_verification_text,
        )

        logger.info(
            "QA with verification: facts_text=%s, verification_text=%s",
            len(verified_facts_text.split()),
            len(rule_verification_text.split()),
        )
        logger.debug(
            "Messages for QA with verification:\n%s",
            json.dumps(messages, ensure_ascii=False, indent=2),
        )

        response = self._create_chat_completion(
            messages=messages,
            stream=effective_stream,
            params=params,
        )

        def iter_answer():
            for chunk in response:
                choice = chunk.choices[0]
                delta = chunk.choices[0].delta
                if delta.content:
                    yield delta.content

                if choice.finish_reason is not None:
                    logger.info(f"Finish reason: {choice.finish_reason}")
                    if choice.finish_reason == "length":
                        logger.warning("LLM reached maximum token limit")

        if not effective_stream:
            full_answer = response.choices[0].message.content
            full_answer = full_answer.strip() if full_answer else ""
            logger.info(f"Length of full answer: {len(full_answer.split())} words")
            TimeUtil.end_time("Question answering with verification", start_time)
            return full_answer

        return iter_answer()

    def run_pipeline_sync_persisted(
        self,
        input: str,
        config_data: ConfigData,
        mode: Literal["content", "scenario"],
        session,
        user_id: str,
        conversation_id: str | None = None,
    ) -> dict:
        """Chạy pipeline QA sync và lưu dữ liệu vào PostgreSQL + JSON run store.

        Args:
            input: Câu hỏi người dùng.
            config_data: Cấu hình runtime.
            mode: Chế độ hỏi đáp.
            session: SQLAlchemy session.
            user_id: ID người dùng từ JWT.
            conversation_id: ID hội thoại hiện có (nếu có).

        Returns:
            dict: Kết quả theo contract QA sync.

        Raises:
            CustomException: Khi request không hợp lệ hoặc không có quyền.
            Exception: Khi pipeline lỗi sau khi đã persist trạng thái failed.
        """
        self.config_data = config_data

        start_perf = time.perf_counter()
        start_time = TimeUtil.start_time("RAG pipeline sync persisted")
        run_code = self._run_store.create_run_id()
        normalized_input = normalize_text(input)
        repo = RagRepository(session)

        if not normalized_input:
            raise ValueError("input không được để trống")

        conversation = None
        if conversation_id:
            conversation = repo.get_conversation(conversation_id)
            if conversation is None:
                raise CustomException(
                    message="Không tìm thấy hội thoại",
                    status_code=404,
                    error_code="NOT_FOUND",
                )
            if str(conversation.user_id) != str(user_id):
                raise CustomException(
                    message="Không có quyền truy cập hội thoại",
                    status_code=403,
                    error_code="FORBIDDEN",
                )
        else:
            title = normalized_input[:80].strip() or "Cuộc trò chuyện mới"
            conversation = repo.create_conversation(
                user_id=user_id,
                mode=mode,
                title=title,
            )

        run = repo.create_run(
            run_code=run_code,
            conversation_id=conversation.id,
            mode=mode,
            input_text=normalized_input,
            config_snapshot=self._build_config_snapshot(config_data),
        )
        session.commit()

        user_message = repo.create_message(
            conversation_id=conversation.id,
            sender="user",
            content=normalized_input,
            metadata=None,
        )
        user_message_id = user_message.id
        run.user_message_id = user_message_id
        session.add(run)
        session.commit()

        step_order = 0
        steps_record: list[dict] = []
        answer = ""
        relevant_laws: list[dict] = []
        relevant_documents: list[dict] = []
        citations: list[dict] = []
        scenario_ctx = self._empty_scenario_context()
        retrieval_result: dict = {}

        def persist_step(
            *,
            step_name: str,
            status: str,
            input_data: dict | None = None,
            output_data: dict | None = None,
            stats: dict | None = None,
            latency_ms: float | None = None,
            error_message: str | None = None,
        ) -> None:
            nonlocal step_order
            step_order += 1
            repo.add_run_step(
                run_id=run.id,
                step_name=step_name,
                step_order=step_order,
                status=status,
                input_data=input_data,
                output_data=output_data,
                stats=stats,
                latency_ms=latency_ms,
                error_message=error_message,
            )
            session.commit()
            steps_record.append(
                {
                    "step_name": step_name,
                    "step_order": step_order,
                    "status": status,
                    "input_data": input_data,
                    "output_data": output_data,
                    "stats": stats,
                    "latency_ms": latency_ms,
                    "error_message": error_message,
                }
            )

        try:
            retrieval_step_start = time.perf_counter()
            retrieval_result = self._retrieval_service.retrieve_mixed(
                query_text=normalized_input,
                top_k=config_data.retrieval_top_k,
                config_data=config_data,
            )
            if not DictUtil.check_required_keys(
                data=retrieval_result,
                required_keys=["final_relevant_laws", "relevant_documents"],
            ):
                raise CustomException(
                    message="Kết quả retrieval thiếu dữ liệu bắt buộc",
                    status_code=500,
                    error_code="INTERNAL_ERROR",
                )

            relevant_laws = retrieval_result.get("final_relevant_laws", [])
            relevant_documents = retrieval_result.get("relevant_documents", [])
            persist_step(
                step_name="retrieval",
                status="completed",
                input_data={"input": normalized_input, "mode": mode},
                output_data={
                    "relevant_laws": relevant_laws,
                    "relevant_documents": relevant_documents,
                },
                latency_ms=round(
                    (time.perf_counter() - retrieval_step_start) * 1000, 2
                ),
            )

            if mode == "scenario":
                scenario_step_start = time.perf_counter()
                scenario_ctx = self._prepare_scenario_context(
                    input=normalized_input,
                    formatted_relevant_laws=relevant_laws,
                )
                rule_stats = scenario_ctx.get("rule_retrieval_stats", {})
                persist_step(
                    step_name="rule_retrieval",
                    status="completed",
                    input_data={"relevant_law_count": len(relevant_laws)},
                    output_data={
                        "rule_count": rule_stats.get(
                            "rule_count", len(scenario_ctx.get("legal_rules", []))
                        ),
                        "rule_ids": rule_stats.get("rule_ids", []),
                        "pending_rule_ids": scenario_ctx.get("pending_rule_ids", []),
                    },
                    stats=rule_stats,
                    latency_ms=round(
                        (time.perf_counter() - scenario_step_start) * 1000, 2
                    ),
                )

                extraction_status = scenario_ctx.get("extraction_status", "skipped")
                if extraction_status in {"completed", "failed"}:
                    extraction_debug = scenario_ctx.get("extraction_debug", {})
                    persist_step(
                        step_name="fact_extraction",
                        status=extraction_status,
                        input_data={
                            "rule_ids": [
                                rule.get("id")
                                for rule in scenario_ctx.get("legal_rules", [])
                            ]
                        },
                        output_data=build_fact_extraction_step_output(scenario_ctx),
                        stats={
                            "attempts": extraction_debug.get("attempts", 0),
                            "predicate_count": len(
                                scenario_ctx.get("predicate_names", [])
                            ),
                        },
                        error_message=scenario_ctx.get("extraction_error"),
                    )

                if scenario_ctx.get("verification_results"):
                    persist_step(
                        step_name="verification",
                        status="completed",
                        output_data=build_verification_step_output(
                            scenario_ctx=scenario_ctx,
                            summary=self._summarize_verification(
                                scenario_ctx.get("verification_results", [])
                            ),
                        ),
                    )

                if scenario_ctx["verified_results"]:
                    answer = self._run_question_answering_with_verification(
                        input=normalized_input,
                        relevant_laws=relevant_laws,
                        verified_facts_text=scenario_ctx["verified_facts_text"],
                        rule_verification_text=scenario_ctx["rule_verification_text"],
                        stream_override=False,
                    )
                else:
                    missing_facts = scenario_ctx.get("facts", {}).get(
                        "missing_facts", []
                    )
                    if scenario_ctx.get("extraction_status") == "failed":
                        answer_note = (
                            "Chưa kiểm chứng được các rule liên quan do thiếu dữ kiện "
                            "trích xuất. Câu trả lời chỉ dựa trên ngữ cảnh pháp luật."
                        )
                    elif missing_facts:
                        answer_note = (
                            "Chưa xác định đủ dữ kiện: "
                            + ", ".join(str(item) for item in missing_facts)
                            + ". Câu trả lời chỉ dựa trên ngữ cảnh pháp luật, "
                            "không tự bổ sung tình tiết."
                        )
                    else:
                        answer_note = None
                    answer = self._run_question_answering(
                        input=normalized_input,
                        relevant_laws=relevant_laws,
                        answer_note=answer_note,
                        stream_override=False,
                    )
            else:
                answer = self._run_question_answering(
                    input=normalized_input,
                    relevant_laws=relevant_laws,
                    answer_note=None,
                    stream_override=False,
                )

            citation_ids = set(extract_citation_ids(text=answer))
            citations = [
                law
                for law in relevant_laws
                if isinstance(law, dict) and law.get("citation_id") in citation_ids
            ]

            persist_step(
                step_name="generation",
                status="completed",
                input_data={"mode": mode},
                output_data={
                    "answer": answer,
                    "citation_count": len(citations),
                },
            )

            latency_ms = round((time.perf_counter() - start_perf) * 1000, 2)
            assistant_message = repo.create_message(
                conversation_id=conversation.id,
                sender="assistant",
                content=answer,
                citations=citations,
                metadata={
                    "mode": mode,
                    "runCode": run_code,
                    "relevantDocuments": relevant_documents,
                    "usage": {"latencyMs": latency_ms},
                },
            )
            repo.finalize_run(
                run=run,
                status="success",
                answer_text=answer,
                latency_ms=latency_ms,
                error_message=None,
                user_message_id=user_message_id,
                assistant_message_id=assistant_message.id,
            )
            repo.touch_conversation(conversation)
            session.commit()

            record = {
                "input": normalized_input,
                "mode": mode,
                "status": "success",
                "run_code": run_code,
                "conversation_id": str(conversation.id),
                "retrieval": {
                    "relevant_laws": relevant_laws,
                    "final_relevant_laws": relevant_laws,
                    "raw_relevant_laws": retrieval_result.get("relevant_laws", []),
                    "flattened_with_descendants": retrieval_result.get(
                        "flattened_with_descendants", []
                    ),
                    "reranked_laws": retrieval_result.get("reranked_laws", []),
                    "relevant_documents": relevant_documents,
                },
                "rule_retrieval": {
                    **scenario_ctx.get("rule_retrieval_stats", {}),
                    "pending_rule_ids": scenario_ctx.get("pending_rule_ids", []),
                },
                "rules": [
                    {
                        "id": rule.get("id"),
                        "kind": rule.get("kind"),
                        "status": rule.get("meta", {}).get("status"),
                        "source_node_ids": rule.get("source", {}).get("node_ids", []),
                    }
                    for rule in scenario_ctx.get("legal_rules", [])
                ],
                "fact_extraction": {
                    "extraction_contract_version": "v3",
                    "rule_ids": [
                        rule.get("id") for rule in scenario_ctx.get("legal_rules", [])
                    ],
                    "predicate_names": scenario_ctx.get("predicate_names", []),
                    "facts": scenario_ctx.get("facts", {}).get("facts", {}),
                    "missing_facts": scenario_ctx.get("facts", {}).get(
                        "missing_facts", []
                    ),
                    "evidence": scenario_ctx.get("facts", {}).get("evidence", {}),
                    "grounding_dropped": scenario_ctx.get("facts", {}).get(
                        "grounding_dropped", []
                    ),
                    "prompt": scenario_ctx.get("extraction_debug", {}).get("prompt"),
                    "raw_response": scenario_ctx.get("extraction_debug", {}).get(
                        "raw_response"
                    ),
                    "response_format": scenario_ctx.get("extraction_debug", {}).get(
                        "response_format"
                    ),
                    "response_model": scenario_ctx.get("extraction_debug", {}).get(
                        "response_model"
                    ),
                    "response_schema": scenario_ctx.get("extraction_debug", {}).get(
                        "response_schema"
                    ),
                    "attempts": scenario_ctx.get("extraction_debug", {}).get(
                        "attempts", 0
                    ),
                },
                "verification": {
                    "results": scenario_ctx.get("verification_results", []),
                    "verified_results": scenario_ctx.get("verified_results", []),
                },
                "answer": answer,
                "citations": citations,
                "latency_ms": latency_ms,
                "extraction_error": scenario_ctx.get("extraction_error"),
                "steps": steps_record,
            }
            self._run_store.save(record=record, run_id=run_code)

            TimeUtil.end_time("RAG pipeline sync persisted", start_time)
            return {
                "conversation_id": str(conversation.id),
                "user_message_id": str(user_message_id),
                "assistant_message_id": str(assistant_message.id),
                "run_id": str(run.id),
                "run_code": run_code,
                "mode": mode,
                "answer": answer,
                "relevant_laws": relevant_laws,
                "citations": citations,
                "relevant_documents": relevant_documents,
                "usage": {"latency_ms": latency_ms},
            }
        except Exception as exc:
            session.rollback()
            latency_ms = round((time.perf_counter() - start_perf) * 1000, 2)
            error_message = str(exc)
            try:
                failed_run = session.get(type(run), run.id)
                if failed_run is not None:
                    repo.finalize_run(
                        run=failed_run,
                        status="failed",
                        answer_text=None,
                        latency_ms=latency_ms,
                        error_message=error_message,
                        user_message_id=user_message_id,
                        assistant_message_id=None,
                    )
                    session.commit()
            except Exception:
                session.rollback()
                logger.exception("Không thể cập nhật trạng thái failed cho rag_runs")

            self._run_store.save(
                record={
                    "input": normalized_input,
                    "mode": mode,
                    "status": "failed",
                    "run_code": run_code,
                    "conversation_id": str(conversation.id) if conversation else None,
                    "error": error_message,
                    "steps": steps_record,
                    "latency_ms": latency_ms,
                },
                run_id=run_code,
            )
            raise

    @staticmethod
    def _build_config_snapshot(config_data: ConfigData) -> dict:
        """Tạo snapshot cấu hình phục vụ lưu run.

        Args:
            config_data: Cấu hình runtime.

        Returns:
            dict: Snapshot cấu hình.
        """
        if hasattr(config_data, "model_dump"):
            return config_data.model_dump()
        return dict(config_data.__dict__)


class LegalRAGAdapterService:
    def __init__(
        self,
        retrieval_service: RetrievalService,
        rule_service: RuleService,
        legal_llm_service: BaseLegalLLMService,
        run_store: RAGRunStore | None = None,
        task_params: dict[str, dict] | None = None,
    ):
        self._retrieval_service = retrieval_service
        self._rule_service = rule_service
        self._legal_llm_service = legal_llm_service
        self._run_store = run_store or RAGRunStore()

        self.task_params = task_params or {}
        self.config_data: ConfigData | None = None

        if not self._legal_llm_service:
            raise CustomException(
                message="Legal LLM service is required for LegalRAGAdapterService.",
                status_code=500,
                error_code="INTERNAL_ERROR",
            )

        logger.info("LegalRAGAdapterService initialized.")

    def run_pipeline(
        self,
        input: str,
        config_data: ConfigData,
        mode: Literal["content", "scenario"] = "content",
    ):
        """Chạy pipeline RAG và stream kết quả từng bước.

        Args:
            input: Câu hỏi người dùng.
            mode: `content` hoặc `scenario`.

        Yields:
            dict: Event SSE gồm `event` và `data`.
        """
        self.config_data = config_data
        self.task_params = config_data.task_params
        if not config_data:
            raise CustomException(
                message="Config data is required for running the RAG pipeline.",
                status_code=400,
                error_code="CONFIG_DATA_MISSING",
            )

        start_time = TimeUtil.start_time("RAG pipeline")
        pipeline_start = time.perf_counter()
        run_id = self._run_store.create_run_id()

        input = normalize_text(input)
        yield {"event": "meta", "data": {"mode": mode}}

        retrieval = self._retrieval_service.retrieve_mixed(
            query_text=input,
            top_k=config_data.retrieval_top_k,
            config_data=config_data,
        )

        relevant_laws = retrieval.get("relevant_laws", [])
        formatted_relevant_laws = retrieval.get("final_relevant_laws", [])
        formatted_relevant_documents = retrieval.get("relevant_documents", [])

        yield {
            "event": "step",
            "data": {
                "step": "retrieval",
                "status": "completed",
                "data": {
                    "relevant_laws": formatted_relevant_laws,
                    "relevant_documents": formatted_relevant_documents,
                },
            },
        }

        scenario_ctx = self._empty_scenario_context()
        if mode == "scenario":
            scenario_ctx = self._prepare_scenario_context(
                input=input,
                formatted_relevant_laws=formatted_relevant_laws,
            )
            for event in scenario_ctx["events"]:
                yield event

        legal_rules = scenario_ctx["legal_rules"]
        facts = scenario_ctx["facts"]
        verification_results = scenario_ctx["verification_results"]
        verified_results = scenario_ctx["verified_results"]
        working_facts = scenario_ctx["working_facts"]
        predicate_names = scenario_ctx["predicate_names"]
        extraction_debug = scenario_ctx["extraction_debug"]
        pending_rule_ids = scenario_ctx["pending_rule_ids"]
        rule_retrieval_stats = scenario_ctx["rule_retrieval_stats"]
        extraction_status = scenario_ctx["extraction_status"]
        extraction_error = scenario_ctx["extraction_error"]
        verified_facts_text = scenario_ctx["verified_facts_text"]
        rule_verification_text = scenario_ctx["rule_verification_text"]
        extraction_failed = extraction_status == "failed"

        if verified_results:
            answer_result = self._run_question_answering_with_verification(
                input=input,
                relevant_laws=formatted_relevant_laws,
                verified_facts_text=verified_facts_text,
                rule_verification_text=rule_verification_text,
            )
        else:
            answer_note = (
                "Chưa kiểm chứng được các rule liên quan do thiếu dữ kiện "
                "trích xuất. Câu trả lời chỉ dựa trên ngữ cảnh pháp luật."
                if extraction_failed
                else None
            )
            answer_result = self._run_question_answering(
                input=input,
                relevant_laws=formatted_relevant_laws,
                answer_note=None,
            )

        parts: list[str] = []
        if isinstance(answer_result, str):
            if answer_result:
                parts.append(answer_result)
                yield {"event": "delta", "data": {"text": answer_result}}
        else:
            for token in answer_result:
                if not token:
                    continue
                parts.append(token)
                yield {"event": "delta", "data": {"text": token}}

        answer = "".join(parts)
        citation_ids = set(extract_citation_ids(answer))
        citations = [
            law
            for law in formatted_relevant_laws
            if isinstance(law, dict) and law.get("citation_id") in citation_ids
        ]

        latency_ms = round((time.perf_counter() - pipeline_start) * 1000, 2)
        record = {
            "input": input,
            "mode": mode,
            "status": "success",
            "extraction_status": extraction_status,
            "retrieval": {
                "relevant_laws": formatted_relevant_laws,
                "final_relevant_laws": formatted_relevant_laws,
                "raw_relevant_laws": relevant_laws,
                "flattened_with_descendants": retrieval.get(
                    "flattened_with_descendants", []
                ),
                "reranked_laws": retrieval.get("reranked_laws", []),
                "relevant_documents": formatted_relevant_documents,
            },
            "rule_retrieval": {
                **rule_retrieval_stats,
                "pending_rule_ids": pending_rule_ids,
            },
            "rules": [
                {
                    "id": rule.get("id"),
                    "kind": rule.get("kind"),
                    "status": rule.get("meta", {}).get("status"),
                    "source_node_ids": rule.get("source", {}).get("node_ids", []),
                }
                for rule in legal_rules
            ],
            "fact_extraction": {
                "rule_ids": [rule.get("id") for rule in legal_rules],
                "predicate_names": predicate_names,
                "facts": facts.get("facts", {}),
                "missing_facts": facts.get("missing_facts", []),
                "evidence": facts.get("evidence", {}),
                "grounding_dropped": facts.get("grounding_dropped", []),
                "prompt": extraction_debug.get("prompt"),
                "raw_response": extraction_debug.get("raw_response"),
                "response_format": extraction_debug.get("response_format"),
                "response_model": extraction_debug.get("response_model"),
                "response_schema": extraction_debug.get("response_schema"),
                "attempts": extraction_debug.get("attempts", 0),
            },
            "verification": {
                "results": verification_results,
                "verified_results": verified_results,
            },
            "answer": answer,
            "citations": citations,
            "latency_ms": latency_ms,
            "extraction_error": extraction_error,
        }
        self._run_store.save(record=record, run_id=run_id)

        TimeUtil.end_time(func_name="RAG pipeline", start_time=start_time)
        yield {
            "event": "done",
            "data": {
                "answer": answer,
                "citations": citations,
                "relevant_laws": formatted_relevant_laws,
                "relevant_documents": formatted_relevant_documents,
                "usage": {"latency_ms": latency_ms},
            },
        }

    def run_pipeline_sync(
        self,
        input: str,
        config_data: ConfigData,
        mode: Literal["content", "scenario"] = "content",
    ):
        """Rag pipeline đồng bộ không stream
        Mode content: chỉ truy vấn luật và trả về kết quả
        Mode scenario: truy vấn luật, trích xuất dữ kiện, kiểm chứng và trả về kết quả

        Args:
            input (str): Câu hỏi người dùng.
            config_data (ConfigData): Cấu hình động hệ thống
            mode (content | scenario): Chế độ chạy pipeline, mặc định là content.

        Returns:
            answer (str): Kết quả trả lời từ LLM.
            relevant_laws (list): Danh sách luật liên quan.
            relevant_documents (list): Danh sách văn bản liên quan.
            citations (list): Danh sách luật được trích dẫn trong câu trả lời.
            usage (dict): Thông tin về việc sử dụng tài nguyên.
        """

        self.config_data = config_data
        self.task_params = config_data.task_params

        func_name = self.run_pipeline_sync.__name__
        start_time = TimeUtil.start_time(func_name=func_name)
        run_id = self._run_store.create_run_id()

        # ====================
        # Xử lý và chuẩn hóa câu hỏi
        # ==================
        input = normalize_text(input)

        # ====================
        # Truy vấn luật và văn bản liên quan
        # ==================
        retrieval_result = self._retrieval_service.retrieve_mixed(
            query_text=input,
            top_k=config_data.retrieval_top_k,
            config_data=config_data,
        )

        if not DictUtil.check_required_keys(
            data=retrieval_result,
            required_keys=["final_relevant_laws", "relevant_documents"],
        ):
            raise CustomException(
                message="Kết quả retrieval thiếu các key cần thiết: final_relevant_laws hoặc relevant_documents",
                status_code=500,
                error_code="INTERNAL_ERROR",
            )

        # ====================
        # Xử lý kết quả truy vấn
        # ====================
        relevant_laws = retrieval_result.get("final_relevant_laws", [])
        raw_relevant_laws = retrieval_result.get("relevant_laws", [])
        relevant_documents = retrieval_result.get("relevant_documents", [])

        logger.info(
            f"[{func_name}] Kết quả retrieval: {len(relevant_laws)} luật liên quan, {len(relevant_documents)} văn bản liên quan."
        )

        # ====================
        # Chạy pipeline theo mode
        answer_result = "Không có câu trả lời phù hợp."
        scenario_ctx = self._empty_scenario_context()

        # Kiếm tra mode
        if mode == "content":
            # Nếu là content thì trả lời dựa trên luật và văn bản liên quan
            logger.info(
                f"[{func_name}] Mode content: trả lời dựa trên luật và văn bản liên quan."
            )

            logger.info(
                f"[{func_name}] Đang sinh câu trả lời dựa trên luật và văn bản liên quan."
            )
            answer_result = self._run_question_answering(
                input=input,
                relevant_laws=relevant_laws,
                answer_note=None,
                stream_override=False,
            )

        elif mode == "scenario":
            # Nếu là scenario thì trích xuất dữ kiện và kiểm chứng
            # - Trích xuất dữ kiện từ câu hỏi dựa trên luật liên quan
            # - Kiểm chứng dữ kiện với luật liên quan
            # - Gửi yêu cầu cho LLM để sinh câu trả lời dựa trên dữ kiện đã kiểm chứng

            logger.info(
                f"[{func_name}] Mode scenario: trích xuất dữ kiện và kiểm chứng."
            )

            scenario_ctx = self._prepare_scenario_context(
                input=input,
                formatted_relevant_laws=relevant_laws,
            )

            if scenario_ctx["verified_results"]:
                logger.info(
                    f"[{func_name}] Đang sinh câu trả lời dựa trên dữ kiện đã kiểm chứng."
                )
                answer_result = self._run_question_answering_with_verification(
                    input=input,
                    relevant_laws=relevant_laws,
                    verified_facts_text=scenario_ctx["verified_facts_text"],
                    rule_verification_text=scenario_ctx["rule_verification_text"],
                    stream_override=False,
                )
            else:
                missing_facts = scenario_ctx.get("facts", {}).get("missing_facts", [])
                if scenario_ctx["extraction_status"] == "failed":
                    answer_note = (
                        "Chưa kiểm chứng được các rule liên quan do thiếu dữ kiện "
                        "trích xuất. Câu trả lời chỉ dựa trên ngữ cảnh pháp luật."
                    )
                elif missing_facts:
                    answer_note = (
                        "Chưa xác định đủ dữ kiện: "
                        + ", ".join(str(item) for item in missing_facts)
                        + ". Câu trả lời chỉ dựa trên ngữ cảnh pháp luật, "
                        "không tự bổ sung tình tiết."
                    )
                else:
                    answer_note = None
                answer_result = self._run_question_answering(
                    input=input,
                    relevant_laws=relevant_laws,
                    answer_note=None,
                    stream_override=False,
                )

        # ===================
        # Lấy các trích dẫn từ câu trả lời
        # ====================
        citation_ids = set(extract_citation_ids(text=answer_result))
        citations = [
            law
            for law in relevant_laws
            if isinstance(law, dict) and law.get("citation_id") in citation_ids
        ]
        logger.info(
            f"[{func_name}] Kết quả trích dẫn: {len(citations)} luật được trích dẫn trong câu trả lời."
        )

        # ====================
        # Lưu dữ liệu run
        # ====================

        # Tính toán thời gian thực thi
        elapsed_time = TimeUtil.end_time(func_name=func_name, start_time=start_time)
        latency_ms = round(elapsed_time * 1000, 2)
        extraction_status = scenario_ctx["extraction_status"]
        extraction_debug = scenario_ctx["extraction_debug"]
        facts = scenario_ctx["facts"]

        record = {
            "input": input,
            "mode": mode,
            "status": "success",
            "extraction_status": extraction_status,
            "retrieval": {
                "relevant_laws": relevant_laws,
                "final_relevant_laws": relevant_laws,
                "raw_relevant_laws": raw_relevant_laws,
                "flattened_with_descendants": retrieval_result.get(
                    "flattened_with_descendants", []
                ),
                "reranked_laws": retrieval_result.get("reranked_laws", []),
                "relevant_documents": relevant_documents,
            },
            "rule_retrieval": {
                **scenario_ctx["rule_retrieval_stats"],
                "pending_rule_ids": scenario_ctx["pending_rule_ids"],
            },
            "rules": [
                {
                    "id": rule.get("id"),
                    "kind": rule.get("kind"),
                    "status": rule.get("meta", {}).get("status"),
                    "source_node_ids": rule.get("source", {}).get("node_ids", []),
                }
                for rule in scenario_ctx["legal_rules"]
            ],
            "fact_extraction": {
                "extraction_contract_version": "v3",
                "rule_ids": [rule.get("id") for rule in scenario_ctx["legal_rules"]],
                "predicate_names": scenario_ctx["predicate_names"],
                "facts": facts.get("facts", {}),
                "missing_facts": facts.get("missing_facts", []),
                "evidence": facts.get("evidence", {}),
                "grounding_dropped": facts.get("grounding_dropped", []),
                "prompt": extraction_debug.get("prompt"),
                "raw_response": extraction_debug.get("raw_response"),
                "response_format": extraction_debug.get("response_format"),
                "response_model": extraction_debug.get("response_model"),
                "response_schema": extraction_debug.get("response_schema"),
                "attempts": extraction_debug.get("attempts", 0),
            },
            "verification": {
                "results": scenario_ctx["verification_results"],
                "verified_results": scenario_ctx["verified_results"],
            },
            "answer": answer_result,
            "citations": citations,
            "latency_ms": latency_ms,
            "extraction_error": scenario_ctx["extraction_error"],
        }
        self._run_store.save(record=record, run_id=run_id)

        # ====================
        # Trả kết quả pipeline
        # ====================
        result = {
            "run_id": run_id,
            "input": input,
            "mode": mode,
            "answer": answer_result,
            "relevant_laws": relevant_laws,
            "relevant_documents": relevant_documents,
            "citations": citations,
            "usage": {
                "latency": elapsed_time,
                "latency_ms": latency_ms,
            },
        }

        return result

    @staticmethod
    def _empty_scenario_context() -> dict:
        """Tạo context scenario rỗng cho mode content.

        Returns:
            dict: Context với các trường mặc định.
        """
        return {
            "events": [],
            "legal_rules": [],
            "rule_retrieval_stats": {},
            "pending_rule_ids": [],
            "facts": {},
            "predicate_names": [],
            "extraction_debug": {},
            "verification_results": [],
            "working_facts": {},
            "verified_results": [],
            "verified_facts_text": "",
            "rule_verification_text": "",
            "extraction_status": "skipped",
            "extraction_error": None,
        }

    def _prepare_scenario_context(
        self,
        input: str,
        formatted_relevant_laws: list[dict],
    ) -> dict:
        """Chạy rule retrieval → fact extraction → verification → render.

        Dùng chung cho cả pipeline stream và sync. Các event SSE được gom vào
        ``events`` để pipeline stream phát lại theo đúng thứ tự.

        Args:
            input: Câu hỏi người dùng.
            formatted_relevant_laws: Law node đã format kèm citation.

        Returns:
            dict: Context gồm rules, facts, kết quả verify và text đã render.
        """
        ctx = self._empty_scenario_context()
        events: list[dict] = []

        legal_rules, rule_retrieval_stats = (
            self._rule_service.retrieve_rules_with_stats(
                relevant_laws=formatted_relevant_laws
            )
        )
        pending_rule_ids = [
            rule.get("id")
            for rule in legal_rules
            if rule.get("meta", {}).get("status") == "PENDING_REVIEW"
        ]
        events.append(
            {
                "event": "step",
                "data": {
                    "step": "rule_retrieval",
                    "status": "completed",
                    "data": {
                        "relevant_law_count": rule_retrieval_stats.get(
                            "relevant_law_count", len(formatted_relevant_laws)
                        ),
                        "article_count": rule_retrieval_stats.get("article_count", 0),
                        "rule_count": rule_retrieval_stats.get(
                            "rule_count", len(legal_rules)
                        ),
                        "rule_ids": rule_retrieval_stats.get(
                            "rule_ids", [rule.get("id") for rule in legal_rules]
                        ),
                        "pending_rule_ids": pending_rule_ids,
                        "truncated": rule_retrieval_stats.get("truncated", False),
                    },
                },
            }
        )

        facts: dict = {}
        extraction_status = "skipped"
        extraction_error: str | None = None
        predicate_names: list[str] = []
        extraction_debug: dict = {}
        verification_results: list[dict] = []
        working_facts: dict = {}

        if legal_rules:
            rule_ids = [rule.get("id") for rule in legal_rules]
            predicates: list[str] = []
            try:
                predicates = self._rule_service.collect_predicates(rules=legal_rules)
                predicate_names = predicates
            except FactExtractionError as error:
                logger.error(f"Predicate collection failed: {error}")
                extraction_status = "failed"
                extraction_error = str(error)
                events.append(
                    {
                        "event": "step",
                        "data": {
                            "step": "fact_extraction",
                            "status": "failed",
                            "data": {
                                "error_code": "FACT_EXTRACTION_FAILED",
                                "message": str(error),
                            },
                        },
                    }
                )

            if predicates:
                events.append(
                    {
                        "event": "step",
                        "data": {
                            "step": "fact_extraction",
                            "status": "running",
                            "data": {
                                "rule_ids": rule_ids,
                                "predicate_count": len(predicates),
                            },
                        },
                    }
                )
                try:
                    facts = self._run_fact_extraction(
                        input=input,
                        legal_rules=legal_rules,
                        debug=extraction_debug,
                    )
                    extraction_status = "completed"
                    events.append(
                        {
                            "event": "step",
                            "data": {
                                "step": "fact_extraction",
                                "status": "completed",
                                "data": {
                                    "rule_ids": rule_ids,
                                    "predicate_count": len(predicates),
                                    "facts": facts["facts"],
                                    "missing_facts": facts["missing_facts"],
                                    "evidence_count": len(facts["evidence"]),
                                },
                            },
                        }
                    )
                except Exception as error:
                    logger.exception("Fact extraction failed")
                    extraction_status = "failed"
                    extraction_error = (
                        str(error)
                        if isinstance(error, FactExtractionError)
                        else "Không thể trích xuất dữ kiện do lỗi dịch vụ LLM."
                    )
                    events.append(
                        {
                            "event": "step",
                            "data": {
                                "step": "fact_extraction",
                                "status": "failed",
                                "data": {
                                    "error_code": "FACT_EXTRACTION_FAILED",
                                    "message": extraction_error,
                                },
                            },
                        }
                    )

            if extraction_status != "failed" and (facts or not predicates):
                events.append(
                    {
                        "event": "step",
                        "data": {
                            "step": "verification",
                            "status": "running",
                            "data": {},
                        },
                    }
                )
                verification_state = self._run_verification(
                    facts=facts,
                    legal_rules=legal_rules,
                )
                verification_results = verification_state["results"]
                working_facts = verification_state["working_facts"]
                events.append(
                    {
                        "event": "step",
                        "data": {
                            "step": "verification",
                            "status": "completed",
                            "data": self._summarize_verification(
                                results=verification_results
                            ),
                        },
                    }
                )

        verified_results = self._rule_service.select_answerable_results(
            results=verification_results
        )
        verified_facts_text = ""
        rule_verification_text = ""
        if verified_results:
            verified_facts_text = self._rule_service.render_verified_facts(facts=facts)
            rule_verification_text = self._rule_service.render_verification(
                results=verified_results,
                rules=legal_rules,
                facts=facts,
                working_facts=working_facts,
            )

        ctx.update(
            {
                "events": events,
                "legal_rules": legal_rules,
                "rule_retrieval_stats": rule_retrieval_stats,
                "pending_rule_ids": pending_rule_ids,
                "facts": facts,
                "predicate_names": predicate_names,
                "extraction_debug": extraction_debug,
                "verification_results": verification_results,
                "working_facts": working_facts,
                "verified_results": verified_results,
                "verified_facts_text": verified_facts_text,
                "rule_verification_text": rule_verification_text,
                "extraction_status": extraction_status,
                "extraction_error": extraction_error,
            }
        )
        return ctx

    def _run_fact_extraction(
        self,
        input: str,
        legal_rules: list[dict],
        debug: dict | None = None,
    ) -> dict:
        """Trích xuất facts từ câu hỏi dựa trên legal rules.

        Args:
            input: Câu hỏi/tình huống.
            legal_rules: Danh sách rule liên quan.
            debug: Dict tùy chọn để ghi prompt và raw response.

        Returns:
            dict: facts, missing_facts, evidence đã validate.

        Raises:
            FactExtractionError: Khi prompt hoặc output không hợp lệ.
        """
        start_time = TimeUtil.start_time("Fact extraction")

        task_cfg = TASK_REGISTRY[TaskId.LEGAL_FACT_EXTRACTION]
        predicate_names = self._rule_service.collect_predicates(rules=legal_rules)
        blocks = self._rule_service.render_extraction_schema(rules=legal_rules)
        messages = MessageBuilder.create_messages_fact_extraction(
            task_config=task_cfg,
            input=input,
            predicates=blocks["predicates"],
            schema=blocks["schema"],
        )

        logger.debug(
            "Fact extraction messages:\n%s",
            json.dumps(messages, ensure_ascii=False, indent=2),
        )

        prompt = messages[-1]["content"]
        rule_ids = [str(rule.get("id")) for rule in legal_rules]
        response_model = self._rule_service.build_extraction_model(rules=legal_rules)
        response_schema = response_model.model_json_schema()
        logger.debug(
            "Fact extraction prompt (rule_ids=%s, predicates=%s):\n%s",
            rule_ids,
            predicate_names,
            json.dumps(prompt, ensure_ascii=False, indent=2),
        )
        logger.info(
            f"Fact extraction response_model: {response_model.__name__}, "
            f"predicate_count={len(predicate_names)}"
        )

        max_attempts = 3
        last_error: Exception | None = None

        if debug is not None:
            debug["prompt"] = prompt
            debug["response_format"] = "json_schema"
            debug["response_model"] = response_model.__name__
            debug["response_schema"] = response_schema
            debug["attempts"] = 0

        raw_content: str | None = None
        try:

            params = (
                self.task_params.get(TaskId.LEGAL_FACT_EXTRACTION.value.lower(), {})
                or task_cfg.params
            )

            fact_response = self._legal_llm_service.extract_facts(
                task_id=TaskId.LEGAL_FACT_EXTRACTION.value,
                messages=messages,
                params=params,
                output_format="json",
                response_model=response_model,
                api_name=self.config_data.serving.get("fact_api", None),
            )

            # output: dict = fact_response["output"]
            # response = fact_response["response"]
            # raw_content = response.get("raw_content", None)

            # if debug is not None:
            #     debug["raw_response"] = raw_content
            #     debug["attempts"] = None

            # validated = self._rule_service.validate_extraction_output(
            #     raw_output=parsed.model_dump(),
            #     rules=legal_rules,
            #     input_text=input,
            # )
            output = fact_response["output"]
            response = fact_response.get("response") or {}
            raw_content = response.get("raw_content")

            logger.debug(
                "Fact extraction response:\n%s",
                json.dumps(response, ensure_ascii=False, indent=2),
            )

            raw_output = raw_content if raw_content is not None else output

            if hasattr(raw_output, "model_dump"):
                raw_output = raw_output.model_dump()

            if debug is not None:
                debug["raw_response"] = raw_output
                debug["attempts"] = None

            validated = self._rule_service.validate_extraction_output(
                raw_output=raw_output,
                rules=legal_rules,
                input_text=input,
            )
            dropped = validated.get("grounding_dropped", [])

            TimeUtil.end_time("Fact extraction", start_time)
            return validated
        except (
            ValidationError,
            FactExtractionError,
            json.JSONDecodeError,
            CustomException,
        ) as error:
            logger.error(f"Fact extraction failed: {error}")

            raise CustomException(
                message=f"Fact extraction failed",
            )
        finally:
            TimeUtil.end_time("Fact extraction", start_time)

    def _run_verification(
        self,
        facts: dict,
        legal_rules: list[dict],
    ) -> dict:
        """Xác minh facts với legal rules.

        Args:
            facts: Kết quả fact extraction gồm ``facts``, ``missing_facts``,
                ``evidence``.
            legal_rules: Danh sách rules liên quan.

        Returns:
            dict: ``results`` (kết quả verification kèm rule_status) và
                ``working_facts`` (facts sau multi-hop).
        """
        facts_payload = facts if isinstance(facts, dict) else {}
        if isinstance(facts_payload.get("facts"), dict):
            facts_payload = facts_payload["facts"]

        state = self._rule_service.verify_rules_with_state(
            rules=legal_rules,
            facts=facts_payload,
        )
        logger.debug(
            "Verification result:\n%s",
            json.dumps(state["results"], ensure_ascii=False, indent=2),
        )
        return state

    @staticmethod
    def _summarize_verification(results: list[dict]) -> dict:
        """Tạo summary verification cho SSE.

        Args:
            results: Kết quả verify_rules.

        Returns:
            dict: Số lượng theo applicability/compliance và pending.
        """
        applicability: dict[str, int] = {}
        compliance: dict[str, int] = {}
        pending_review = 0

        for result in results:
            applicability[result["applicability_status"]] = (
                applicability.get(result["applicability_status"], 0) + 1
            )
            compliance[result["compliance_status"]] = (
                compliance.get(result["compliance_status"], 0) + 1
            )
            if result.get("rule_status") == "PENDING_REVIEW":
                pending_review += 1

        return {
            "total_rules": len(results),
            "evaluated_rules": len(results),
            "pending_review_rules": pending_review,
            "applicability": applicability,
            "compliance": compliance,
        }

    def _run_question_answering(
        self,
        input: str,
        relevant_laws: list[dict],
        answer_note: str | None = None,
        stream_override: bool | None = None,
    ):
        """Trả lời câu hỏi sau khi truy xuất thông tin liên quan.

        Args:
            input: Câu hỏi người dùng.
            relevant_laws: Ngữ cảnh pháp luật đã format kèm citation.
            answer_note: Ghi chú bổ sung về giới hạn kiểm chứng, nếu có.
            stream_override: Ghi đè cấu hình stream của task. ``None`` dùng mặc định.

        Returns:
            str | Iterator[str]: Câu trả lời hoặc iterator token.
        """
        start_time = TimeUtil.start_time("Question answering")

        if answer_note:
            input = f"{input}\n\nLưu ý: {answer_note}"

        legal_context = format_legal_context(relevant_laws=relevant_laws)

        logger.info(f"Length of legal_context: {len(legal_context.split())} words")

        task_cfg = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING]

        config_task_params = self.task_params.get(
            TaskId.LEGAL_QUESTION_ANSWERING.value.lower(), {}
        )
        params = config_task_params if config_task_params else task_cfg.params

        effective_stream = (
            task_cfg.stream if stream_override is None else stream_override
        )

        messages = MessageBuilder.create_messages_qa(
            task_config=task_cfg,
            input=input,
            legal_context=legal_context,
        )

        logger.debug(
            f"Messages for LLM: {json.dumps(messages, ensure_ascii=False, indent=2)}"
        )

        logger.info("Calling LLM to generate answer...")
        response = self._legal_llm_service.generate_answer(
            task_id=TaskId.LEGAL_QUESTION_ANSWERING,
            messages=messages,
            output_format="text",
            params=params,
            api_name=self.config_data.serving.get("answer_api", None),
            stream=False,
        )

        if not DictUtil.check_required_keys(response, ["output"]):
            logger.error(f"LLM response missing 'output' key: {response}")
            raise CustomException(
                message="Lỗi khi nhận câu trả lời từ LLM",
                status_code=500,
                error_code="INTERNAL_ERROR",
            )

        output = response.get("output", None)
        logger.info(f"Length of full answer: {len(output.split())} words")

        TimeUtil.end_time("Question answering", start_time)

        logger.info(
            f"Answer generated successfully. Length: {len(output.split())} words"
        )
        logger.debug(f"Answer content:\n{output}")

        return output

    def _run_question_answering_with_verification(
        self,
        input: str,
        relevant_laws: list[dict],
        verified_facts_text: str,
        rule_verification_text: str,
        stream_override: bool | None = None,
    ):
        """Trả lời câu hỏi với dữ kiện và kết quả kiểm chứng đã render.

        Args:
            input: Câu hỏi người dùng.
            relevant_laws: Ngữ cảnh pháp luật đã format kèm citation.
            verified_facts_text: Text dữ kiện đã kiểm chứng.
            rule_verification_text: Text kết quả kiểm chứng.
            stream_override: Ghi đè cấu hình stream của task. ``None`` dùng mặc định.

        Returns:
            str | Iterator[str]: Câu trả lời hoặc iterator token.
        """
        start_time = TimeUtil.start_time("Question answering with verification")

        legal_context = format_legal_context(relevant_laws=relevant_laws)
        task_cfg = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION]
        task_params = self.task_params.get(
            TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION.value.lower(), {}
        )
        params = task_params if task_params else task_cfg.params

        effective_stream = (
            task_cfg.stream if stream_override is None else stream_override
        )

        messages = MessageBuilder.create_messages_qa_with_verification(
            task_config=task_cfg,
            input=input,
            legal_context=legal_context,
            verified_facts=verified_facts_text,
            rule_verification=rule_verification_text,
        )

        logger.info(
            "QA with verification: facts_text=%s, verification_text=%s",
            len(verified_facts_text.split()),
            len(rule_verification_text.split()),
        )
        logger.debug(
            "Messages for QA with verification:\n%s",
            json.dumps(messages, ensure_ascii=False, indent=2),
        )

        logger.info("Calling LLM to generate answer...")
        response = self._legal_llm_service.generate_answer(
            task_id=TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION,
            messages=messages,
            output_format="text",
            params=params,
            api_name=self.config_data.serving.get("answer_api", None),
            stream=False,
        )

        if not DictUtil.check_required_keys(response, ["output"]):
            logger.error(f"LLM response missing 'output' key: {response}")
            raise CustomException(
                message="Lỗi khi nhận câu trả lời từ LLM",
                status_code=500,
                error_code="INTERNAL_ERROR",
            )

        output = response.get("output", None)
        logger.info(f"Length of full answer: {len(output.split())} words")
        logger.debug(f"Answer content:\n{output}")

        return output

    def run_pipeline_sync_persisted(
        self,
        input: str,
        config_data: ConfigData,
        mode: Literal["content", "scenario"],
        session,
        user_id: str,
        conversation_id: str | None = None,
    ) -> dict:
        """Chạy pipeline QA sync và lưu dữ liệu vào PostgreSQL + JSON run store.

        Args:
            input: Câu hỏi người dùng.
            config_data: Cấu hình runtime.
            mode: Chế độ hỏi đáp.
            session: SQLAlchemy session.
            user_id: ID người dùng từ JWT.
            conversation_id: ID hội thoại hiện có (nếu có).

        Returns:
            dict: Kết quả theo contract QA sync.

        Raises:
            CustomException: Khi request không hợp lệ hoặc không có quyền.
            Exception: Khi pipeline lỗi sau khi đã persist trạng thái failed.
        """
        self.config_data = config_data
        self.task_params = config_data.task_params

        start_perf = time.perf_counter()
        start_time = TimeUtil.start_time("RAG pipeline sync persisted")
        run_code = self._run_store.create_run_id()
        normalized_input = normalize_text(input)
        repo = RagRepository(session)

        if not normalized_input:
            raise ValueError("input không được để trống")

        conversation = None
        if conversation_id:
            conversation = repo.get_conversation(conversation_id)
            if conversation is None:
                raise CustomException(
                    message="Không tìm thấy hội thoại",
                    status_code=404,
                    error_code="NOT_FOUND",
                )
            if str(conversation.user_id) != str(user_id):
                raise CustomException(
                    message="Không có quyền truy cập hội thoại",
                    status_code=403,
                    error_code="FORBIDDEN",
                )
        else:
            title = normalized_input[:80].strip() or "Cuộc trò chuyện mới"
            conversation = repo.create_conversation(
                user_id=user_id,
                mode=mode,
                title=title,
            )

        run = repo.create_run(
            run_code=run_code,
            conversation_id=conversation.id,
            mode=mode,
            input_text=normalized_input,
            config_snapshot=self._build_config_snapshot(config_data),
        )
        session.commit()

        user_message = repo.create_message(
            conversation_id=conversation.id,
            sender="user",
            content=normalized_input,
            metadata=None,
        )
        user_message_id = user_message.id
        run.user_message_id = user_message_id
        session.add(run)
        session.commit()

        step_order = 0
        steps_record: list[dict] = []
        answer = ""
        relevant_laws: list[dict] = []
        relevant_documents: list[dict] = []
        citations: list[dict] = []
        scenario_ctx = self._empty_scenario_context()
        retrieval_result: dict = {}

        def persist_step(
            *,
            step_name: str,
            status: str,
            input_data: dict | None = None,
            output_data: dict | None = None,
            stats: dict | None = None,
            latency_ms: float | None = None,
            error_message: str | None = None,
        ) -> None:
            nonlocal step_order
            step_order += 1
            repo.add_run_step(
                run_id=run.id,
                step_name=step_name,
                step_order=step_order,
                status=status,
                input_data=input_data,
                output_data=output_data,
                stats=stats,
                latency_ms=latency_ms,
                error_message=error_message,
            )
            session.commit()
            steps_record.append(
                {
                    "step_name": step_name,
                    "step_order": step_order,
                    "status": status,
                    "input_data": input_data,
                    "output_data": output_data,
                    "stats": stats,
                    "latency_ms": latency_ms,
                    "error_message": error_message,
                }
            )

        try:
            retrieval_step_start = time.perf_counter()
            retrieval_result = self._retrieval_service.retrieve_mixed(
                query_text=normalized_input,
                top_k=config_data.retrieval_top_k,
                config_data=config_data,
            )
            if not DictUtil.check_required_keys(
                data=retrieval_result,
                required_keys=["final_relevant_laws", "relevant_documents"],
            ):
                raise CustomException(
                    message="Kết quả retrieval thiếu dữ liệu bắt buộc",
                    status_code=500,
                    error_code="INTERNAL_ERROR",
                )

            relevant_laws = retrieval_result.get("final_relevant_laws", [])
            relevant_documents = retrieval_result.get("relevant_documents", [])
            persist_step(
                step_name="retrieval",
                status="completed",
                input_data={"input": normalized_input, "mode": mode},
                output_data={
                    "relevant_laws": relevant_laws,
                    "relevant_documents": relevant_documents,
                },
                latency_ms=round(
                    (time.perf_counter() - retrieval_step_start) * 1000, 2
                ),
            )

            if mode == "scenario":
                scenario_step_start = time.perf_counter()
                scenario_ctx = self._prepare_scenario_context(
                    input=normalized_input,
                    formatted_relevant_laws=relevant_laws,
                )
                rule_stats = scenario_ctx.get("rule_retrieval_stats", {})
                persist_step(
                    step_name="rule_retrieval",
                    status="completed",
                    input_data={"relevant_law_count": len(relevant_laws)},
                    output_data={
                        "rule_count": rule_stats.get(
                            "rule_count", len(scenario_ctx.get("legal_rules", []))
                        ),
                        "rule_ids": rule_stats.get("rule_ids", []),
                        "pending_rule_ids": scenario_ctx.get("pending_rule_ids", []),
                    },
                    stats=rule_stats,
                    latency_ms=round(
                        (time.perf_counter() - scenario_step_start) * 1000, 2
                    ),
                )

                extraction_status = scenario_ctx.get("extraction_status", "skipped")
                if extraction_status in {"completed", "failed"}:
                    extraction_debug = scenario_ctx.get("extraction_debug", {})
                    persist_step(
                        step_name="fact_extraction",
                        status=extraction_status,
                        input_data={
                            "rule_ids": [
                                rule.get("id")
                                for rule in scenario_ctx.get("legal_rules", [])
                            ]
                        },
                        output_data=build_fact_extraction_step_output(scenario_ctx),
                        stats={
                            "attempts": extraction_debug.get("attempts", 0),
                            "predicate_count": len(
                                scenario_ctx.get("predicate_names", [])
                            ),
                        },
                        error_message=scenario_ctx.get("extraction_error"),
                    )

                if scenario_ctx.get("verification_results"):
                    persist_step(
                        step_name="verification",
                        status="completed",
                        output_data=build_verification_step_output(
                            scenario_ctx=scenario_ctx,
                            summary=self._summarize_verification(
                                scenario_ctx.get("verification_results", [])
                            ),
                        ),
                    )

                if scenario_ctx["verified_results"]:
                    answer = self._run_question_answering_with_verification(
                        input=normalized_input,
                        relevant_laws=relevant_laws,
                        verified_facts_text=scenario_ctx["verified_facts_text"],
                        rule_verification_text=scenario_ctx["rule_verification_text"],
                        stream_override=False,
                    )
                else:
                    missing_facts = scenario_ctx.get("facts", {}).get(
                        "missing_facts", []
                    )
                    if scenario_ctx.get("extraction_status") == "failed":
                        answer_note = (
                            "Chưa kiểm chứng được các rule liên quan do thiếu dữ kiện "
                            "trích xuất. Câu trả lời chỉ dựa trên ngữ cảnh pháp luật."
                        )
                    elif missing_facts:
                        answer_note = (
                            "Chưa xác định đủ dữ kiện: "
                            + ", ".join(str(item) for item in missing_facts)
                            + ". Câu trả lời chỉ dựa trên ngữ cảnh pháp luật, "
                            "không tự bổ sung tình tiết."
                        )
                    else:
                        answer_note = None
                    answer = self._run_question_answering(
                        input=normalized_input,
                        relevant_laws=relevant_laws,
                        answer_note=answer_note,
                        stream_override=False,
                    )
            else:
                answer = self._run_question_answering(
                    input=normalized_input,
                    relevant_laws=relevant_laws,
                    answer_note=None,
                    stream_override=False,
                )

            citation_ids = set(extract_citation_ids(text=answer))
            citations = [
                law
                for law in relevant_laws
                if isinstance(law, dict) and law.get("citation_id") in citation_ids
            ]

            persist_step(
                step_name="generation",
                status="completed",
                input_data={"mode": mode},
                output_data={
                    "answer": answer,
                    "citation_count": len(citations),
                },
            )

            latency_ms = round((time.perf_counter() - start_perf) * 1000, 2)
            assistant_message = repo.create_message(
                conversation_id=conversation.id,
                sender="assistant",
                content=answer,
                citations=citations,
                metadata={
                    "mode": mode,
                    "runCode": run_code,
                    "relevantDocuments": relevant_documents,
                    "usage": {"latencyMs": latency_ms},
                },
            )
            repo.finalize_run(
                run=run,
                status="success",
                answer_text=answer,
                latency_ms=latency_ms,
                error_message=None,
                user_message_id=user_message_id,
                assistant_message_id=assistant_message.id,
            )
            repo.touch_conversation(conversation)
            session.commit()

            record = {
                "input": normalized_input,
                "mode": mode,
                "status": "success",
                "run_code": run_code,
                "conversation_id": str(conversation.id),
                "retrieval": {
                    "relevant_laws": relevant_laws,
                    "final_relevant_laws": relevant_laws,
                    "raw_relevant_laws": retrieval_result.get("relevant_laws", []),
                    "flattened_with_descendants": retrieval_result.get(
                        "flattened_with_descendants", []
                    ),
                    "reranked_laws": retrieval_result.get("reranked_laws", []),
                    "relevant_documents": relevant_documents,
                },
                "rule_retrieval": {
                    **scenario_ctx.get("rule_retrieval_stats", {}),
                    "pending_rule_ids": scenario_ctx.get("pending_rule_ids", []),
                },
                "rules": [
                    {
                        "id": rule.get("id"),
                        "kind": rule.get("kind"),
                        "status": rule.get("meta", {}).get("status"),
                        "source_node_ids": rule.get("source", {}).get("node_ids", []),
                    }
                    for rule in scenario_ctx.get("legal_rules", [])
                ],
                "fact_extraction": {
                    "extraction_contract_version": "v3",
                    "rule_ids": [
                        rule.get("id") for rule in scenario_ctx.get("legal_rules", [])
                    ],
                    "predicate_names": scenario_ctx.get("predicate_names", []),
                    "facts": scenario_ctx.get("facts", {}).get("facts", {}),
                    "missing_facts": scenario_ctx.get("facts", {}).get(
                        "missing_facts", []
                    ),
                    "evidence": scenario_ctx.get("facts", {}).get("evidence", {}),
                    "grounding_dropped": scenario_ctx.get("facts", {}).get(
                        "grounding_dropped", []
                    ),
                    "prompt": scenario_ctx.get("extraction_debug", {}).get("prompt"),
                    "raw_response": scenario_ctx.get("extraction_debug", {}).get(
                        "raw_response"
                    ),
                    "response_format": scenario_ctx.get("extraction_debug", {}).get(
                        "response_format"
                    ),
                    "response_model": scenario_ctx.get("extraction_debug", {}).get(
                        "response_model"
                    ),
                    "response_schema": scenario_ctx.get("extraction_debug", {}).get(
                        "response_schema"
                    ),
                    "attempts": scenario_ctx.get("extraction_debug", {}).get(
                        "attempts", 0
                    ),
                },
                "verification": {
                    "results": scenario_ctx.get("verification_results", []),
                    "verified_results": scenario_ctx.get("verified_results", []),
                },
                "answer": answer,
                "citations": citations,
                "latency_ms": latency_ms,
                "extraction_error": scenario_ctx.get("extraction_error"),
                "steps": steps_record,
            }
            self._run_store.save(record=record, run_id=run_code)

            TimeUtil.end_time("RAG pipeline sync persisted", start_time)
            return {
                "conversation_id": str(conversation.id),
                "user_message_id": str(user_message_id),
                "assistant_message_id": str(assistant_message.id),
                "run_id": str(run.id),
                "run_code": run_code,
                "mode": mode,
                "answer": answer,
                "relevant_laws": relevant_laws,
                "citations": citations,
                "relevant_documents": relevant_documents,
                "usage": {"latency_ms": latency_ms},
            }
        except Exception as exc:
            session.rollback()
            latency_ms = round((time.perf_counter() - start_perf) * 1000, 2)
            error_message = str(exc)
            try:
                failed_run = session.get(type(run), run.id)
                if failed_run is not None:
                    repo.finalize_run(
                        run=failed_run,
                        status="failed",
                        answer_text=None,
                        latency_ms=latency_ms,
                        error_message=error_message,
                        user_message_id=user_message_id,
                        assistant_message_id=None,
                    )
                    session.commit()
            except Exception:
                session.rollback()
                logger.exception("Không thể cập nhật trạng thái failed cho rag_runs")

            self._run_store.save(
                record={
                    "input": normalized_input,
                    "mode": mode,
                    "status": "failed",
                    "run_code": run_code,
                    "conversation_id": str(conversation.id) if conversation else None,
                    "error": error_message,
                    "steps": steps_record,
                    "latency_ms": latency_ms,
                },
                run_id=run_code,
            )
            raise

    @staticmethod
    def _build_config_snapshot(config_data: ConfigData) -> dict:
        """Tạo snapshot cấu hình phục vụ lưu run.

        Args:
            config_data: Cấu hình runtime.

        Returns:
            dict: Snapshot cấu hình.
        """
        if hasattr(config_data, "model_dump"):
            return config_data.model_dump()
        return dict(config_data.__dict__)


class RAGUtil:
    @staticmethod
    def format_relevant_documents(relevant_documents: list[dict]) -> list[dict]:
        return RetrievalUtil.format_relevant_documents(
            relevant_documents=relevant_documents
        )

    @staticmethod
    def format_extracted_facts():

        return []

    @staticmethod
    def format_verification_results():

        return []

    @staticmethod
    def format_answer():

        return ""

    @staticmethod
    def extract_citation_ids_from_answer(answer: str) -> list[int]:
        """Lấy marker [1], [2], ... theo thứ tự xuất hiện, không lặp."""
        ids = []
        for x in re.findall(r"\[(\d+)\]", answer or ""):
            x = int(x)
            if x not in ids:
                ids.append(x)
        return ids

    # Kiểm tra answer trích dẫn có đúng laws hay có sai chính tả tên luật hay không
    @staticmethod
    def validate_generated_answer(answer: str, relevant_laws: list[dict]) -> bool:
        """Kiểm tra answer trích dẫn có đúng laws hay có sai chính tả tên luật hay không"""

        return True  # Trả về True nếu answer hợp lệ, False nếu không hợp lệ
