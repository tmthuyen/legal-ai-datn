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
from src.rag.rag_run_store import RAGRunStore
from src.rag.task_registry import TASK_REGISTRY, MessageBuilder, TaskId
from src.reasoning.fact_extractor import FactExtractionError
from src.reasoning.rule_service import RuleService
from src.retrieval.retrieval_service import RetrievalService
from src.utils.dict_util import DictUtil
from src.utils.logger import setup_logger
from src.utils.time_util import TimeUtil

logger = setup_logger(name="rag_service")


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


settings = get_settings()


class LegalRAGService:
    def __init__(
        self,
        retrieval_service: RetrievalService,
        rule_service: RuleService,
        run_store: RAGRunStore | None = None,
    ):
        self.base_url = settings.legal_base_url
        self.model_name = settings.legal_model_name
        self.api_key = settings.legal_api_key
        self._retrieval_service = retrieval_service
        self._rule_service = rule_service
        self._run_store = run_store or RAGRunStore()
        self.client: OpenAI = self._create_client()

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
        start_time = TimeUtil.start_time("RAG pipeline")
        pipeline_start = time.perf_counter()
        run_id = self._run_store.create_run_id()

        input = normalize_text(input)
        yield {"event": "meta", "data": {"mode": mode}}

        if config_data.rerank_stage == "stage1":
            retrieval = self._retrieval_service.retrieve_hybrid_and_graph(
                query_text=input,
                top_k=config_data.retrieval_top_k,
                config_data=config_data,
            )
        else:
            retrieval = self._retrieval_service.retrieve_hybrid_graph_and_rerank(
                query_text=input,
                top_k=config_data.retrieval_top_k,
                config_data=config_data,
            )

        relevant_laws = retrieval.get("relevant_laws", [])
        reranked_laws = retrieval.get("reranked_laws", [])
        relevant_documents = retrieval.get("relevant_documents", [])

        legal_rules: list[dict] = []
        facts: dict = {}
        verification_results: list[dict] = []
        extraction_failed = False
        extraction_status = "skipped"
        extraction_error: str | None = None
        predicate_names: list[str] = []
        extraction_debug: dict = {}
        pending_rule_ids: list[str] = []

        rule_retrieval_stats: dict = {}
        if mode == "scenario":
            legal_rules, rule_retrieval_stats = (
                self._rule_service.retrieve_rules_with_stats(
                    relevant_laws=relevant_laws
                )
            )

        formatted_relevant_laws = (
            RAGUtil.format_relevant_laws(relevant_laws=relevant_laws)
            if config_data.rerank_stage == "stage1"
            else RAGUtil.format_reranked_laws(reranked_laws=reranked_laws)
        )
        formatted_relevant_documents = RAGUtil.format_relevant_documents(
            relevant_documents=relevant_documents
        )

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

        if mode == "scenario":
            pending_rule_ids = [
                rule.get("id")
                for rule in legal_rules
                if rule.get("meta", {}).get("status") == "PENDING_REVIEW"
            ]
            yield {
                "event": "step",
                "data": {
                    "step": "rule_retrieval",
                    "status": "completed",
                    "data": {
                        "relevant_law_count": rule_retrieval_stats.get(
                            "relevant_law_count", len(relevant_laws)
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

            if legal_rules:
                rule_ids = [rule.get("id") for rule in legal_rules]
                try:
                    predicates = self._rule_service.collect_predicates(legal_rules)
                    predicate_names = predicates
                except FactExtractionError as error:
                    logger.error(f"Predicate collection failed: {error}")
                    extraction_failed = True
                    extraction_status = "failed"
                    extraction_error = str(error)
                    yield {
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
                    predicates = []

                if predicates:
                    yield {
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
                    try:
                        facts = self._run_fact_extraction(
                            input=input,
                            legal_rules=legal_rules,
                            debug=extraction_debug,
                        )
                        extraction_status = "completed"
                        yield {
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
                    except Exception as error:
                        logger.exception("Fact extraction failed")
                        extraction_failed = True
                        extraction_status = "failed"
                        extraction_error = (
                            str(error)
                            if isinstance(error, FactExtractionError)
                            else "Không thể trích xuất dữ kiện do lỗi dịch vụ LLM."
                        )
                        yield {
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

                if not extraction_failed and (facts or not predicates):
                    yield {
                        "event": "step",
                        "data": {
                            "step": "verification",
                            "status": "running",
                            "data": {},
                        },
                    }
                    verification_results = self._run_verification(
                        facts=facts,
                        legal_rules=legal_rules,
                    )
                    yield {
                        "event": "step",
                        "data": {
                            "step": "verification",
                            "status": "completed",
                            "data": self._summarize_verification(
                                results=verification_results
                            ),
                        },
                    }

        verified_results = self._rule_service.select_answerable_results(
            results=verification_results
        )

        if verified_results:
            answer_result = self._run_question_answering_with_verification(
                input=input,
                relevant_laws=formatted_relevant_laws,
                verified_facts=facts,
                verification_results=verified_results,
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
                "usage": {},
            },
        }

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
        extraction_input = self._rule_service.build_extraction_input(
            input=input,
            rules=legal_rules,
        )

        prompt = extraction_input["prompt"]
        response_model = self._rule_service.build_extraction_model(rules=legal_rules)
        response_schema = response_model.model_json_schema()
        logger.debug(
            "Fact extraction prompt (rule_ids=%s, predicates=%s):\n%s",
            extraction_input["rule_ids"],
            extraction_input["predicate_names"],
            prompt,
        )
        logger.info(
            f"Fact extraction response_model: {response_model.__name__}, "
            f"predicate_count={len(extraction_input['predicate_names'])}"
        )

        messages = [
            {"role": "system", "content": task_cfg.system_prompt},
            {"role": "user", "content": prompt},
        ]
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
                completion = self._parse_chat_completion(
                    messages=messages,
                    response_model=response_model,
                    params={
                        "temperature": 0.0,
                        "max_tokens": task_cfg.max_new_tokens,
                    },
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
                            "Chỉ trả về đúng một JSON object với đúng 3 key "
                            "facts, missing_facts, evidence. "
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
    ) -> list[dict]:
        """Xác minh facts với legal rules.

        Args:
            facts: Kết quả fact extraction gồm ``facts``, ``missing_facts``,
                ``evidence``.
            legal_rules: Danh sách rules liên quan.

        Returns:
            list[dict]: Kết quả verification kèm rule_status.
        """
        facts_payload = facts if isinstance(facts, dict) else {}
        if isinstance(facts_payload.get("facts"), dict):
            facts_payload = facts_payload["facts"]

        results = self._rule_service.verify_rules(
            rules=legal_rules,
            facts=facts_payload,
        )
        logger.debug(
            "Verification result:\n%s",
            json.dumps(results, ensure_ascii=False, indent=2),
        )
        return results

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
    ):
        """Trả lời câu hỏi sau khi truy xuất thông tin liên quan.

        Args:
            input: Câu hỏi người dùng.
            relevant_laws: Ngữ cảnh pháp luật đã format kèm citation.
            answer_note: Ghi chú bổ sung về giới hạn kiểm chứng, nếu có.

        Returns:
            str | Iterator[str]: Câu trả lời hoặc iterator token.
        """
        start_time = TimeUtil.start_time("Question answering")

        if answer_note:
            input = f"{input}\n\nLưu ý: {answer_note}"

        legal_context = format_legal_context(relevant_laws=relevant_laws)

        logger.info(f"Length of legal_context: {len(legal_context.split())} words")

        task_cfg = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING]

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
            stream=task_cfg.stream,
            params=task_cfg.params,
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

        if not task_cfg.stream:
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
        verified_facts: dict,
        verification_results: list[dict],
    ):
        """Trả lời câu hỏi với facts và rule verification đã có.

        Args:
            input: Câu hỏi người dùng.
            relevant_laws: Ngữ cảnh pháp luật đã format kèm citation.
            verified_facts: Facts đã validate.
            verification_results: Kết quả verification của rule VERIFIED.

        Returns:
            str | Iterator[str]: Câu trả lời hoặc iterator token.
        """
        start_time = TimeUtil.start_time("Question answering with verification")

        legal_context = format_legal_context(relevant_laws=relevant_laws)
        task_cfg = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING_WITH_VERIFICATION]

        messages = MessageBuilder.create_messages_qa_with_verification(
            task_config=task_cfg,
            input=input,
            legal_context=legal_context,
            verified_facts=verified_facts,
            rule_verification=verification_results,
        )

        logger.info(
            "QA with verification: rules=%s, facts=%s, missing=%s",
            len(verification_results),
            len(verified_facts.get("facts", {})),
            len(verified_facts.get("missing_facts", [])),
        )
        logger.debug(
            "Messages for QA with verification:\n%s",
            json.dumps(messages, ensure_ascii=False, indent=2),
        )

        response = self._create_chat_completion(
            messages=messages,
            stream=task_cfg.stream,
            params=task_cfg.params,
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

        if not task_cfg.stream:
            full_answer = response.choices[0].message.content
            full_answer = full_answer.strip() if full_answer else ""
            logger.info(f"Length of full answer: {len(full_answer.split())} words")
            TimeUtil.end_time("Question answering with verification", start_time)
            return full_answer

        return iter_answer()


class RAGUtil:
    @staticmethod
    def format_relevant_laws(
        relevant_laws: list[dict],
        required_keys: list[str] = [
            "node_id",
            "citation",
            "full_text",
            "document_id",
            "rank",
        ],
    ) -> list[dict]:
        """Lọc và định dạng relevant_laws theo các key cần thiết
        full_text -> content

        Kiểm tra các relationship nếu là điều khoản điểm thì flat
        Nếu là tham chiếu, sửa đổi cũng phải flat
        """

        logger.info(f"Formatting relevant laws, total count: {len(relevant_laws)}")

        formatted_laws = []

        citation_id_counter = 1

        for law in relevant_laws:
            if not DictUtil.check_required_keys(data=law, required_keys=required_keys):
                raise CustomException(
                    message=f"Relevant law missing required keys: {law}",
                    status_code=502,
                    error_code="MISSING_REQUIRED_KEYS",
                )

            # Đổi tên key full_text thành content
            if "full_text" in law:
                law["content"] = law.pop("full_text")

            law_rank = law.get("rank")

            document_name = law.get("document_name", None)

            labels = law.get("labels")
            if isinstance(labels, str):
                labels = [labels]
            if not labels:
                label = law.get("label")
                labels = [label] if label else []

            formatted_laws.append(
                {
                    "citation_id": citation_id_counter,
                    "node_id": law.get("node_id"),
                    "title": law.get("title", None),
                    "citation": law.get("citation"),
                    "content": law.get("content"),
                    "document_id": law.get("document_id"),
                    "document_name": document_name,
                    "parent_id": law.get("parent_id", None),
                    "rank": law_rank,
                    "labels": labels,
                }
            )
            citation_id_counter += 1

            # flat các node con cháu, các node tham chiếu, sửa đổi ==> "direction": "INCOMING",
            # allowed_rel_types = {
            #     "CONTAINS", "REFERENCES", "IMPLEMENTS", "INTERPRETED_BY",
            #     "AMENDS", "REPEALS", "REPLACED_BY", "RELATED_TO"
            # }
            # Thống kế: số lượng node relationship, số con cháu "relation_type": "CONTAINS",
            relationships = law.get("relationships", [])

            logger.info(
                f"Length of relationships for law {law.get('node_id')}: {len(relationships)}"
            )

            descendants = []
            other_relationships = []
            for rel in relationships:
                related_node = rel.get("related_node", {})

                if not DictUtil.check_required_keys(
                    data=related_node,
                    required_keys=["node_id", "document_id", "citation", "labels"],
                ):
                    raise CustomException(
                        message=f"Related node missing required keys: {related_node}",
                        status_code=502,
                        error_code="MISSING_REQUIRED_KEYS",
                    )

                if (
                    rel.get("relation_type") == "CONTAINS"
                    and rel.get("direction") == "OUTGOING"
                ):
                    descendants.append(
                        {
                            "citation_id": citation_id_counter,
                            "node_id": related_node.get("node_id"),
                            "document_id": related_node.get("document_id"),
                            "document_name": document_name,
                            "parent_id": related_node.get("parent_id"),
                            "citation": related_node.get("citation"),
                            "content": related_node.get("text")
                            or related_node.get("full_text"),
                            "rank": law_rank,
                            "labels": related_node.get("labels"),
                        }
                    )
                    citation_id_counter += 1
                elif (
                    rel.get("relation_type") != "CONTAINS"
                    and rel.get("direction") == "OUTGOING"
                ):
                    other_relationships.append(
                        {
                            "citation_id": citation_id_counter,
                            "node_id": related_node.get("node_id"),
                            "document_id": related_node.get("document_id"),
                            "document_name": related_node.get(
                                "document_name", document_name
                            ),
                            "parent_id": related_node.get("node_id"),
                            "citation": related_node.get("citation"),
                            "content": related_node.get("text")
                            or related_node.get("full_text"),
                            "rank": law_rank,
                            "labels": related_node.get("labels"),
                        }
                    )
                    citation_id_counter += 1

            formatted_laws.extend(descendants)
            formatted_laws.extend(other_relationships)

        logger.info(
            f"Flattened and formatted relevant laws, total count: {len(formatted_laws)}"
        )

        # Extended laws with descendants and other relationships
        logger.info(
            f"Total count after adding descendants and other relationships: {len(formatted_laws)}"
        )
        return formatted_laws

    @staticmethod
    def format_reranked_laws(reranked_laws: list[dict]) -> list[dict]:
        """Gán citation_id tuần tự và chuẩn hóa key cho danh sách luật đã rerank sau flat."""
        formatted_laws: list[dict] = []
        for citation_id, law in enumerate(reranked_laws or [], 1):
            if not isinstance(law, dict):
                continue

            labels = law.get("labels")
            if isinstance(labels, str):
                labels = [labels]
            elif not labels:
                label = law.get("label")
                labels = [label] if label else []

            formatted_laws.append(
                {
                    "citation_id": citation_id,
                    "node_id": law.get("node_id"),
                    "title": law.get("title"),
                    "citation": law.get("citation"),
                    "content": law.get("content")
                    or law.get("full_text")
                    or law.get("text"),
                    "document_id": law.get("document_id"),
                    "document_name": law.get("document_name"),
                    "parent_id": law.get("parent_id"),
                    "rank": law.get("rank", citation_id),
                    "labels": labels,
                }
            )

        logger.info(f"Formatted {len(formatted_laws)} reranked laws for RAG.")
        return formatted_laws

    @staticmethod
    def format_relevant_documents(relevant_documents: list[dict]) -> list[dict]:
        logger.info(
            f"Formatting relevant documents, total count: {len(relevant_documents)}"
        )

        return [
            {
                "document_id": doc.get("document_id"),
                "node_id": doc.get("node_id"),
                "document_name": doc.get("document_name"),
                "number": doc.get("number"),
                "title": doc.get("title"),
                "citation": doc.get("citation"),
                "effective_from": doc.get("effective_from"),
                "status": doc.get("status"),
            }
            for doc in relevant_documents
        ]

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
