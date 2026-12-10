"""Luồng xử lý RAG từ câu hỏi người dùng đến LLM sinh giải thích luật
- Frontend gửi câu hỏi: input
- Chuẩn hóa và xử lý input
- Tìm kiếm luật với: BM25 + Semantic + Hybrid + Rerank + Graph Traversal
- Nếu luật có rules thì trích xuất facts trong câu hỏi
- Xác minh/Kiểm chứng facts và rules
- Gửi yêu cầu cho Qwen quà llama server và OpenAI API
- Nhận kết quả từ LLM và trả về cho frontend: output

"""

import re

from openai import OpenAI

from src.common.setting_config import get_settings
from src.rag.task_registry import TASK_REGISTRY, MessageBuilder, TaskId
from src.retrieval.retrieval_service import RetrievalService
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
        type: str = "qa",  # retrieval, chưa dùng đến
    ):
        """
        Chạy pipeline RAG từ câu hỏi đến trả lời.
        Xử lý input
        Truy xuất text và graph
        Nếu relevant_laws có rules thì trích xuất facts
        Nếu có facts thì xác minh facts và rules
        Gửi yêu cầu cho Qwen quà llama server và OpenAI API
        """

        start_time = TimeUtil.start_time("RAG pipeline")

        input = normalize_text(input)

        # retrieval
        retrieval = self._retrieval_service.retrieve_hybrid_and_graph(
            query_text=input,
            top_k=20,
        )

        relevant_laws = retrieval.get("relevant_laws", [])
        relevant_documents = retrieval.get("relevant_documents", [])

        # retrieval rules
        legal_rules = []
        if relevant_laws and len(relevant_laws) > 0:
            logger.info(f"Retrieving rules from relevant laws...")

        # fact extraction
        facts = []
        if legal_rules and len(legal_rules) > 0:
            logger.info(f"Extracting facts from input based on legal rules...")
            facts = self._run_fact_extraction(
                input=input,
                legal_rules=legal_rules,
            )

        # fact verification with rules
        verification_results = []
        if facts and len(facts) > 0 and legal_rules and len(legal_rules) > 0:
            logger.info(f"Verifying facts with legal rules...")

        # question answering without verification or with verification
        if verification_results and len(verification_results) > 0:
            logger.info(f"Running question answering with verification...")
            answer = self._run_question_answering_with_verification()

            TimeUtil.end_time("RAG pipeline", start_time)
            return answer
        else:
            logger.info(f"Running question answering without verification...")

            for chunk in self._run_question_answering(
                input=input,
                relevant_laws=relevant_laws,
            ):
                token = chunk.choices[0].delta.content
                if token:
                    yield {"event": "delta", "data": {"text": token}}

            TimeUtil.end_time(func_name="RAG pipeline", start_time=start_time)
            yield {"event": "done", "data": {}}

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

    def _run_question_answering(
        self,
        input: str,
        relevant_laws: list[dict],
    ):
        """Trả lời câu hỏi sau khi truy xuất thông tin liên quan"""
        start_time = TimeUtil.start_time("Question answering")

        legal_context = format_legal_context(relevant_laws=relevant_laws)

        task_cfg = TASK_REGISTRY[TaskId.LEGAL_QUESTION_ANSWERING]

        response = self._create_chat_completion(
            messages=MessageBuilder.create_messages_qa(
                task_config=task_cfg,
                input=input,
                legal_context=legal_context,
            ),
            stream=task_cfg.stream,
            params=task_cfg.params,
        )

        def iter_answer():
            for chunk in response:
                delta = chunk.choices[0].delta
                if delta.content:
                    yield delta.content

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


class RuleRetrievalService:
    def __init__(self):
        logger.info("RuleRetrievalService initialized")

    def retrieve(self, relevant_laws: list[dict], input: str):
        """
        Truy xuất các luật liên quan dựa trên câu hỏi và luật đã tìm thấy.
        """
        start_time = TimeUtil.start_time("Rule retrieval")

        TimeUtil.end_time("Rule retrieval", start_time)
