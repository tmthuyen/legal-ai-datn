"""
check_legal_qa_corpus.py
Test truy xuất luật từ qa data thu thập

Probe một số câu hỏi QA pháp lý để xem nội dung có liên quan corpus hiện có hay không.

Script là client mỏng: chỉ đọc dữ liệu, gọi service truy xuất có sẵn và ghi kết quả.
Không sửa logic trong src/.

Chạy (từ thư mục `backend/`):
    python scripts/check_legal_qa_corpus.py <so_dong> <top_k> <file_json_output>

Ví dụ:
    python scripts/check_legal_qa_corpus.py 20 5 data/qa_probe_result.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from src.common.setting_config import get_settings
from src.graph.embedder import NodeEmbedder
from src.graph.graph_repository import LegalGraphRepository
from src.graph.graph_service import LegalGraphService
from src.graph.neo4j_client import Neo4jClient
from src.retrieval.graph_traverse import GraphTraverse
from src.retrieval.hybrid import BM25Searcher, HybridSearcher
from src.retrieval.legal_query_extractor import LegalQueryExtractor
from src.retrieval.retrieval_service import RetrievalService
from src.retrieval.semantic import SemanticSearcher
from src.vector.qdrant_store import QdrantVectorStore

DEFAULT_INPUT_FILE = (
    BACKEND_DIR / "data/processed_legal_qa/final_filtered_legal_qa_V2.jsonl"
)
DOCUMENTS_CONFIG_FILE = BACKEND_DIR / "data/documents_config.json"


def parse_args() -> argparse.Namespace:
    """Parse 3 tham số CLI: số dòng, top_k, file JSON output."""
    parser = argparse.ArgumentParser(
        description="Probe câu hỏi QA pháp lý bằng Hybrid+Graph retrieval."
    )
    parser.add_argument(
        "num_lines",
        type=int,
        help="Số dòng/câu hỏi cần lấy từ file JSONL (lấy từ đầu file).",
    )
    parser.add_argument(
        "top_k",
        type=int,
        help="Số node seed tối đa cho mỗi lần truy xuất.",
    )
    parser.add_argument(
        "output_file",
        type=str,
        help="Đường dẫn file JSON để ghi kết quả.",
    )
    args = parser.parse_args()
    if args.num_lines <= 0:
        parser.error("num_lines phải > 0")
    if args.top_k <= 0:
        parser.error("top_k phải > 0")
    return args


def load_corpus_aliases(config_path: Path) -> list[dict[str, Any]]:
    """Đọc alias văn bản trong corpus từ documents_config.json."""
    if not config_path.exists():
        return []
    with config_path.open("r", encoding="utf-8") as file:
        configs = json.load(file)
    aliases: list[dict[str, Any]] = []
    for config in configs:
        document_id = config.get("document_id")
        for alias in config.get("aliases", []):
            if isinstance(alias, str) and alias.strip():
                aliases.append({"document_id": document_id, "alias": alias.strip()})
    return aliases


def read_jsonl_rows(input_file: Path, max_rows: int) -> list[dict[str, Any]]:
    """Đọc tối đa max_rows dòng JSON hợp lệ từ file JSONL."""
    rows: list[dict[str, Any]] = []
    with input_file.open("r", encoding="utf-8") as file:
        for line_number, raw_line in enumerate(file, start=1):
            if len(rows) >= max_rows:
                break
            line = raw_line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                rows.append(
                    {
                        "_line_number": line_number,
                        "_parse_error": "JSONDecodeError",
                        "_raw_line_preview": line[:200],
                    }
                )
                continue
            if isinstance(payload, dict):
                payload["_line_number"] = line_number
                rows.append(payload)
    return rows


def match_corpus_aliases(
    question: str, corpus_aliases: list[dict[str, Any]]
) -> list[str]:
    """Tìm alias corpus xuất hiện trong câu hỏi (so khớp không phân biệt hoa thường)."""
    question_lower = (question or "").lower()
    matches: list[str] = []
    seen: set[str] = set()
    for item in corpus_aliases:
        alias = item.get("alias", "")
        alias_lower = alias.lower()
        if alias_lower and alias_lower in question_lower and alias not in seen:
            seen.add(alias)
            matches.append(alias)
    return matches


def extract_document_ids(retrieval: dict[str, Any]) -> list[str]:
    """Lấy danh sách document_id duy nhất từ kết quả truy xuất."""
    document_ids: list[str] = []
    seen: set[str] = set()
    for key in ("relevant_documents", "relevant_laws"):
        for node in retrieval.get(key, []) or []:
            if not isinstance(node, dict):
                continue
            doc_id = node.get("document_id") or node.get("node_id")
            if key == "relevant_documents":
                doc_id = node.get("node_id") or node.get("document_id")
            if isinstance(doc_id, str) and doc_id and doc_id not in seen:
                seen.add(doc_id)
                document_ids.append(doc_id)
    return document_ids


def build_item(
    row: dict[str, Any],
    retrieval: dict[str, Any] | None,
    elapsed_ms: float,
    corpus_aliases: list[dict[str, Any]],
    error: str | None = None,
) -> dict[str, Any]:
    """Gắn nội dung câu hỏi QA với kết quả truy xuất luật/đồ thị."""
    question = str(row.get("question") or "")
    answer = str(row.get("answer") or "")
    retrieval_result = retrieval or {
        "input": question,
        "relevant_laws": [],
        "relevant_documents": [],
    }
    relevant_laws = retrieval_result.get("relevant_laws", []) or []
    relevant_documents = retrieval_result.get("relevant_documents", []) or []
    document_ids = extract_document_ids(retrieval_result)
    matched_aliases = match_corpus_aliases(question, corpus_aliases)

    return {
        "line_number": row.get("_line_number"),
        "qa": {
            "id": row.get("id"),
            "url": row.get("url"),
            "source": row.get("source"),
            "category": row.get("category"),
            "title": row.get("title"),
            "question": question,
            "answer_preview": answer[:300],
        },
        "elapsed_ms": round(elapsed_ms, 2),
        "retrieval": retrieval_result,
        "corpus_check": {
            "has_law_hits": len(relevant_laws) > 0,
            "has_document_hits": len(relevant_documents) > 0,
            "law_count": len(relevant_laws),
            "document_count": len(relevant_documents),
            "document_ids": document_ids,
            "matched_corpus_aliases_in_question": matched_aliases,
        },
        "error": error,
    }


def summarize(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Tổng hợp thống kê thời gian và số câu có hit trong corpus."""
    elapsed_values = [float(item.get("elapsed_ms", 0.0)) for item in items]
    processed = len(items)
    failed = sum(1 for item in items if item.get("error"))
    with_law_hits = sum(
        1 for item in items if item.get("corpus_check", {}).get("has_law_hits")
    )
    with_document_hits = sum(
        1 for item in items if item.get("corpus_check", {}).get("has_document_hits")
    )
    total_elapsed_ms = round(sum(elapsed_values), 2)
    mean_elapsed_ms = round(total_elapsed_ms / processed, 2) if processed else 0.0

    return {
        "processed": processed,
        "failed": failed,
        "with_law_hits": with_law_hits,
        "with_document_hits": with_document_hits,
        "without_law_hits": processed - with_law_hits,
        "total_elapsed_ms": total_elapsed_ms,
        "mean_elapsed_ms": mean_elapsed_ms,
        "min_elapsed_ms": round(min(elapsed_values), 2) if elapsed_values else 0.0,
        "max_elapsed_ms": round(max(elapsed_values), 2) if elapsed_values else 0.0,
    }


def resolve_output_path(output_file: str) -> Path:
    """Chuẩn hóa đường dẫn output, relative từ backend nếu không phải absolute."""
    path = Path(output_file)
    if not path.is_absolute():
        path = BACKEND_DIR / path
    return path


def build_retrieval_service() -> (
    tuple[RetrievalService, Neo4jClient, QdrantVectorStore]
):
    """Khởi tạo RetrievalService trực tiếp với Qdrant và Neo4j.

    Qdrant cung cấp vector Article, Neo4j cung cấp nội dung node và đồ thị.
    Embedding model được nạp một lần và dùng chung cho semantic + BM25.

    Returns:
        Tuple (retrieval_service, neo4j_client, vector_store); caller phải đóng
        cả client và vector_store khi xong.
    """
    settings = get_settings()
    client = Neo4jClient(
        uri=settings.neo4j_uri,
        username=settings.neo4j_username,
        password=settings.neo4j_password,
        database=settings.neo4j_database,
    )
    vector_store = None

    try:
        graph_service = LegalGraphService(repository=LegalGraphRepository(db=client))
        embedder = NodeEmbedder(
            model_name=settings.embedding_model_name,
            batch_size=settings.embedding_batch_size,
        )
        embedder.load_model()

        vector_store = QdrantVectorStore(
            settings.qdrant_url or settings.qdrant_path,
            settings.qdrant_collection,
            embedder.model_name,
            embedder.dimension,
            create=False,
        )
        semantic_service = SemanticSearcher(
            embedder=embedder,
            neo4j_client=client,
            index_name=settings.vector_index_name,
            vector_store=vector_store,
        )
        bm25_service = BM25Searcher(neo4j_client=client)
        hybrid_service = HybridSearcher(
            semantic_searcher=semantic_service,
            bm25_searcher=bm25_service,
        )

        retrieval_service = RetrievalService(
            legal_query_extractor=LegalQueryExtractor(legal_model=None),
            legal_graph_service=graph_service,
            semantic_service=semantic_service,
            hybrid_service=hybrid_service,
            graph_traverse=GraphTraverse(graph_service=graph_service),
        )
    except Exception:
        if vector_store is not None:
            vector_store.close()
        client.close()
        raise

    return retrieval_service, client, vector_store


def main() -> None:
    """Đọc QA JSONL, chạy Hybrid+Graph retrieval và ghi JSON kết quả."""
    load_dotenv(BACKEND_DIR / ".env")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = parse_args()
    input_file = DEFAULT_INPUT_FILE
    output_path = resolve_output_path(args.output_file)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if not input_file.exists():
        raise FileNotFoundError(f"Không tìm thấy file input: {input_file}")

    corpus_aliases = load_corpus_aliases(DOCUMENTS_CONFIG_FILE)
    rows = read_jsonl_rows(input_file, args.num_lines)
    print(f"Input : {input_file}")
    print(f"Rows  : {len(rows)} | top_k={args.top_k}")
    print(f"Output: {output_path}")

    retrieval_service, client, vector_store = build_retrieval_service()
    items: list[dict[str, Any]] = []
    total_t0 = perf_counter()
    try:
        for index, row in enumerate(rows, start=1):
            question = str(row.get("question") or "").strip()
            line_number = row.get("_line_number")

            if row.get("_parse_error"):
                items.append(
                    build_item(
                        row=row,
                        retrieval=None,
                        elapsed_ms=0.0,
                        corpus_aliases=corpus_aliases,
                        error=str(row.get("_parse_error")),
                    )
                )
                print(f"[{index}/{len(rows)}] line={line_number} parse_error")
                continue

            if not question:
                items.append(
                    build_item(
                        row=row,
                        retrieval=None,
                        elapsed_ms=0.0,
                        corpus_aliases=corpus_aliases,
                        error="Missing question",
                    )
                )
                print(f"[{index}/{len(rows)}] line={line_number} missing_question")
                continue

            t0 = perf_counter()
            error = None
            retrieval: dict[str, Any] | None = None
            try:
                retrieval = retrieval_service.retrieve_hybrid_and_graph(
                    query_text=question,
                    top_k=args.top_k,
                )
            except Exception as exc:  # noqa: BLE001
                error = f"{type(exc).__name__}: {exc}"
            elapsed_ms = (perf_counter() - t0) * 1000

            item = build_item(
                row=row,
                retrieval=retrieval,
                elapsed_ms=elapsed_ms,
                corpus_aliases=corpus_aliases,
                error=error,
            )
            items.append(item)
            check = item["corpus_check"]
            status = "ERR" if error else "OK"
            print(
                f"[{index}/{len(rows)}] line={line_number} {status} "
                f"{elapsed_ms:.1f}ms laws={check['law_count']} docs={check['document_count']}"
            )
    finally:
        vector_store.close()
        client.close()

    total_elapsed_ms = (perf_counter() - total_t0) * 1000
    result = {
        "config": {
            "input_file": str(input_file.relative_to(BACKEND_DIR)).replace("\\", "/"),
            "output_file": (
                str(output_path.relative_to(BACKEND_DIR)).replace("\\", "/")
                if output_path.is_relative_to(BACKEND_DIR)
                else str(output_path)
            ),
            "requested_lines": args.num_lines,
            "top_k": args.top_k,
            "retrieval_method": "retrieve_hybrid_and_graph",
            "started_at": datetime.now(timezone.utc).isoformat(),
            "total_wall_time_ms": round(total_elapsed_ms, 2),
        },
        "summary": summarize(items),
        "items": items,
    }

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2, default=str)

    summary = result["summary"]
    print("-" * 60)
    print(f"Processed       : {summary['processed']}")
    print(f"Failed          : {summary['failed']}")
    print(f"With law hits   : {summary['with_law_hits']}")
    print(f"Without law hits: {summary['without_law_hits']}")
    print(f"Mean elapsed ms : {summary['mean_elapsed_ms']}")
    print(f"Saved           : {output_path}")


if __name__ == "__main__":
    main()
