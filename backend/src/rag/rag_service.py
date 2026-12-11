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
from typing import Literal

from openai import OpenAI

from src.common.custom_exception import CustomException
from src.common.setting_config import get_settings
from src.rag.task_registry import TASK_REGISTRY, MessageBuilder, TaskId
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
    def __init__(self, retrieval_service: RetrievalService):
        self.base_url = settings.legal_base_url
        self.model_name = settings.legal_model_name
        self.api_key = settings.legal_api_key
        self._retrieval_service = retrieval_service
        self.client: OpenAI = self._create_client()

        logger.info(f"LegalRAGService initialized with base_url: {self.base_url}")

    def run_pipeline(
        self,
        input: str,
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

        input = normalize_text(input)
        yield {"event": "meta", "data": {"mode": mode}}

        retrieval = self._retrieval_service.retrieve_hybrid_and_graph(
            query_text=input,
            top_k=1,
        )

        relevant_laws = retrieval.get("relevant_laws", [])
        relevant_documents = retrieval.get("relevant_documents", [])

        formatted_relevant_laws = RAGUtil.format_relevant_laws(
            relevant_laws=relevant_laws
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

        legal_rules = []
        facts = []
        verification_results = []

        if mode == "scenario":
            if legal_rules:
                yield {
                    "event": "step",
                    "data": {
                        "step": "fact_extraction",
                        "status": "running",
                        "data": {},
                    },
                }
                facts = self._run_fact_extraction(
                    input=input,
                    legal_rules=legal_rules,
                )
                yield {
                    "event": "step",
                    "data": {
                        "step": "fact_extraction",
                        "status": "completed",
                        "data": {"facts": facts},
                    },
                }

                yield {
                    "event": "step",
                    "data": {"step": "verification", "status": "running", "data": {}},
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
                        "data": {"verification": verification_results},
                    },
                }

        answer_result = self._run_question_answering(
            input=input,
            relevant_laws=formatted_relevant_laws,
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
            for law in relevant_laws
            if isinstance(law, dict) and law.get("citation_id") in citation_ids
        ]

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
    ):
        """
        Tạo một chat completion với các tin nhắn được cung cấp.
        """
        if params is None:
            params = {}

        logger.info(f"Creating chat completion: stream={stream} and params: {params}")
        return self.client.chat.completions.create(
            model=self.model_name,
            messages=messages,
            stream=stream,
            **params,
        )

    def _run_fact_extraction(
        self,
        input: str,
        legal_rules: list[dict],
    ):
        """Trích xuất facts từ câu hỏi và dựa trên legal rules"""
        start_time = TimeUtil.start_time("Fact extraction")

        TimeUtil.end_time("Fact extraction", start_time)

        return (
            []
        )  # Trả về danh sách facts trích xuất được, ví dụ: [{"fact": "fact1"}, {"fact": "fact2"}]

    def _run_verification(
        self,
        facts: list[dict],
        legal_rules: list[dict],
    ) -> list[dict]:
        """Xác minh facts với legal rules.

        Args:
            facts: Danh sách facts trích xuất.
            legal_rules: Danh sách rules liên quan.

        Returns:
            list[dict]: Kết quả verification.
        """
        return []

    def _run_question_answering(
        self,
        input: str,
        relevant_laws: list[dict],
    ):
        """Trả lời câu hỏi sau khi truy xuất thông tin liên quan"""
        start_time = TimeUtil.start_time("Question answering")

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
    ):
        """Suy luận và trả lời sau khi có thêm kết quả kiểm chứng facts và rules"""
        start_time = TimeUtil.start_time("Question answering with verification")

        TimeUtil.end_time("Question answering with verification", start_time)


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
            "label",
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

            # print("keys: ", law.keys())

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
                    "label": law.get("label"),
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
                    required_keys=["node_id", "document_id", "citation", "label"],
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
                            "parent_id": related_node.get("node_id"),
                            "citation": related_node.get("citation"),
                            "content": related_node.get("text")
                            or related_node.get("full_text"),
                            "rank": law_rank,
                            "label": related_node.get("label"),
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
