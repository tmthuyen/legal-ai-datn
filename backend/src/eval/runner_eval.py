"""
runner_eval.py
Runner thực thi đánh giá so sánh đối đầu (Ablation Study) giữa ba phương pháp truy xuất:
1. Lexical Retrieval (BM25)
2. Dense Semantic Retrieval (Embedding darklethelong/vnlegal-lal)
3. Hybrid Retrieval (BM25 + Semantic kết hợp qua Reciprocal Rank Fusion - RRF)

Nhiệm vụ:
- Đảm bảo tính công bằng: chạy trên cùng tập dữ liệu, cùng top_k.
- Đánh giá trước Graph Traversal (không gọi LLM, không duyệt sâu).
- Phân biệt lỗi kết nối/hệ thống (ERROR) với trường hợp tìm kiếm không ra kết quả (NO_RESULTS).
- Xuất báo cáo chi tiết CSV, JSON tổng hợp và bảng so sánh Markdown.
"""

import argparse
import csv
import datetime
import gc
import hashlib
import json
import logging
import math
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
import torch

# Thiết lập encoding UTF-8 cho Windows console
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

from src.common.setting_config import get_settings
from src.eval.dataset_eval import EvalQuery, EvaluationDatasetLoader
from src.eval.metrics_eval import compute_evaluation_report, evaluate_single_query
from src.graph.embedder import NodeEmbedder
from src.graph.neo4j_client import Neo4jClient
from src.retrieval.hybrid import BM25Searcher, HybridSearcher
from src.retrieval.reranker import (
    CrossEncoderReranker,
    _format_candidate_passage,
    fuse_stage1_and_rerank_scores,
)
from src.retrieval.semantic import SemanticSearcher
from src.utils.logger import setup_logger
from src.vector.chroma_store import ChromaVectorStore

logger = setup_logger("eval_runner", "eval_runner.log")


class StandaloneGraphHydrator:
    """Client dự phòng đọc từ nodes.json khi Neo4j server offline."""

    def __init__(self, node_map: Dict[str, Dict[str, Any]]):
        self.node_map = node_map

    def execute_read(
        self, query: str, params: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        return self.execute_query(query, params)

    def execute_query(
        self, query: str, params: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        if not params or "hits" not in params:
            return []
        hits = params["hits"]
        doc_filter = params.get("document_filter")
        rows = []
        for h in hits:
            nid = h.get("node_id")
            n = self.node_map.get(nid, {})
            if doc_filter and n.get("document_id") != doc_filter:
                continue
            rows.append(
                {
                    "node_id": nid,
                    "label": n.get("label") or n.get("type") or "Article",
                    "number": n.get("number"),
                    "title": n.get("title") or "",
                    "full_text": n.get("full_text") or n.get("text") or "",
                    "document_id": n.get("document_id"),
                    "parent_id": n.get("parent_id"),
                    "score": h.get("score", 0.0),
                    "doc_node_id": n.get("document_id"),
                    "doc_label": "Document",
                    "doc_title": "",
                    "doc_full_text": "",
                    "doc_document_id": n.get("document_id"),
                    "doc_parent_id": None,
                }
            )
        return rows


class NpzVectorStore:
    """Vector store dự phòng chạy trực tiếp trên ma trận vector nén .npz."""

    def __init__(self, npz_path: Path, node_map: Dict[str, Dict[str, Any]]):
        with np.load(npz_path, allow_pickle=True) as data:
            self.node_ids = [str(x) for x in data["node_ids"]]
            self.vectors = np.array(data["vectors"], dtype=np.float32)
        if len(self.node_ids) != len(self.vectors) or self.vectors.ndim != 2:
            raise ValueError("NPZ sai cấu trúc: node_ids và vectors không khớp")
        self.node_map = node_map
        # Chuẩn hóa L2 norm
        norms = np.linalg.norm(self.vectors, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        self.vectors = self.vectors / norms

    def query(
        self, vector: List[float], top_k: int = 5, document_filter: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        q_vec = np.array(vector, dtype=np.float32)
        q_norm = np.linalg.norm(q_vec)
        if q_norm > 0:
            q_vec = q_vec / q_norm
        if self.vectors.shape[1] != q_vec.shape[0]:
            raise ValueError("Embedding dimension không trùng với NPZ")
        sims = np.dot(self.vectors, q_vec)
        if document_filter:
            mask = np.array(
                [
                    self.node_map.get(nid, {}).get("document_id") == document_filter
                    for nid in self.node_ids
                ]
            )
            sims[~mask] = -1e9
        valid_indices = np.where(sims > -1e8)[0]
        top_indices = valid_indices[np.argsort(sims[valid_indices])[::-1][:top_k]]
        hits = []
        for idx in top_indices:
            nid = self.node_ids[idx]
            sim = float(sims[idx])
            score = max(0.0, min(1.0, (1.0 + sim) / 2.0))
            hits.append(
                {"node_id": nid, "score": score, "metadata": self.node_map.get(nid, {})}
            )
        return hits


class RetrievalEvaluator:
    """Điều phối và thực thi đánh giá Retrieval độc lập cho 3 phương pháp."""

    def __init__(
        self,
        backend_dir: Optional[Path] = None,
        chroma_path: Optional[Path] = None,
        embedding_model: str = "darklethelong/vnlegal-lal",
        rrf_k: int = 60,
        reranker_models: Optional[List[str]] = None,
        weight_semantic: float = 1.0,
        weight_bm25: float = 1.0,
    ):
        if backend_dir is None:
            backend_dir = Path(__file__).resolve().parents[2]
        self.backend_dir = Path(backend_dir)
        self.chroma_path = Path(chroma_path or (self.backend_dir / "data" / "chroma"))
        self.npz_path = (
            self.backend_dir
            / "data"
            / "embeddings"
            / "article_embeddings_darklethelong_vnlegal-lal_enriched.npz"
        )
        self.embedding_model = embedding_model
        self.rrf_k = rrf_k
        self.weight_semantic = float(weight_semantic)
        self.weight_bm25 = float(weight_bm25)
        self.reranker_models = reranker_models or []
        self.backend_info = {}

        # Nạp node_map từ file dự phòng nodes.json
        self.nodes_file = self.backend_dir / "data" / "processed" / "nodes.json"
        self.node_map = {}
        if self.nodes_file.exists():
            with open(self.nodes_file, "r", encoding="utf-8") as f:
                nodes_list = json.load(f)
            self.node_map = {n["node_id"]: n for n in nodes_list}

        # Khởi tạo các searchers
        self.neo4j_client = self._init_neo4j_client()
        self.embedder = self._init_embedder()
        self.vector_store = self._init_vector_store()

        self.bm25_searcher = self._init_bm25()
        self.semantic_searcher = self._init_semantic()
        self.hybrid_searcher = self._init_hybrid()

    def _init_neo4j_client(self) -> Any:
        try:
            client = Neo4jClient()
            # Constructor có thể không kiểm tra kết nối ngay, cần chạy query thực sự.
            client.execute_read("RETURN 1 AS ok")
            self.backend_info["graph"] = "neo4j"
            logger.info("Đã kết nối Neo4j thành công cho Evaluation.")
            return client
        except Exception as e:
            logger.warning(
                "Không thể kết nối Neo4j: %s. Chuyển sang chế độ Standalone (đọc dữ liệu từ nodes.json).",
                e,
            )
            self.backend_info["graph"] = "nodes_json_fallback"
            return StandaloneGraphHydrator(self.node_map)

    def _init_embedder(self) -> NodeEmbedder:
        logger.info("Nạp NodeEmbedder: %s", self.embedding_model)
        embedder = NodeEmbedder(model_name=self.embedding_model)
        embedder.load_model()
        return embedder

    def _init_vector_store(self) -> Any:
        # Thử mở QdrantVectorStore
        qdrant_path = self.backend_dir / "data" / "qdrant"
        settings = get_settings()
        if settings.vector_backend == "qdrant" or (
            qdrant_path.exists() and any(qdrant_path.iterdir())
        ):
            try:
                from src.vector.qdrant_store import QdrantVectorStore

                location = settings.qdrant_url or qdrant_path
                meta_file = qdrant_path / "legal_articles_meta.json"
                store = QdrantVectorStore(
                    location=location,
                    collection_name="legal_articles",
                    model_name=self.embedding_model,
                    dimension=1024,
                    create=False,
                    meta_path=meta_file,
                )
                if store.count() > 0:
                    self.backend_info["vector"] = "qdrant"
                    logger.info(
                        "Đã mở QdrantVectorStore: %d Article vectors.", store.count()
                    )
                    return store
                store.close()
            except Exception as e:
                logger.warning(
                    "Không thể mở QdrantVectorStore (%s). Thử các nguồn khác...", e
                )

        # Thử mở ChromaVectorStore
        if self.chroma_path.exists():
            try:
                store = ChromaVectorStore(
                    path=self.chroma_path,
                    collection_name="legal_articles",
                    model_name=self.embedding_model,
                    dimension=1024,
                    create=False,
                )
                if store.count() <= 0:
                    raise ValueError("Chroma collection rỗng")
                self.backend_info["vector"] = "chroma"
                logger.info(
                    "Đã mở ChromaVectorStore: %d Article vectors.", store.count()
                )
                return store
            except Exception as e:
                logger.warning(
                    "Không thể mở ChromaVectorStore (%s). Thử nạp từ NPZ cache...", e
                )

        # Fallback nạp ma trận vector .npz
        if self.npz_path.exists():
            try:
                npz_store = NpzVectorStore(self.npz_path, self.node_map)
                self.backend_info["vector"] = "npz_fallback"
                logger.info(
                    "Đã nạp NpzVectorStore: %d Article vectors.",
                    len(npz_store.node_ids),
                )
                return npz_store
            except Exception as e:
                logger.error("Lỗi khi nạp NPZ vector cache: %s", e)

        self.backend_info["vector"] = "none"
        logger.error("Không tìm thấy cả Chroma lẫn NPZ vector store!")
        return None

    def _init_bm25(self) -> BM25Searcher:
        logger.info("Khởi tạo BM25Searcher...")
        client = (
            self.neo4j_client if isinstance(self.neo4j_client, Neo4jClient) else None
        )
        searcher = BM25Searcher(
            neo4j_client=client,
            corpus_path=self.nodes_file,
            vector_store=self.vector_store,
        )
        self.backend_info["bm25_corpus_size"] = len(searcher.articles)
        self.backend_info["bm25_corpus_ids"] = [
            str(a.get("node_id")) for a in searcher.articles if a.get("node_id")
        ]
        return searcher

    def _init_semantic(self) -> SemanticSearcher:
        logger.info("Khởi tạo SemanticSearcher...")
        return SemanticSearcher(
            embedder=self.embedder,
            neo4j_client=self.neo4j_client,
            vector_store=self.vector_store,
        )

    def _init_hybrid(self) -> HybridSearcher:
        logger.info("Khởi tạo HybridSearcher (RRF k=%d)...", self.rrf_k)
        return HybridSearcher(
            semantic_searcher=self.semantic_searcher,
            bm25_searcher=self.bm25_searcher,
            default_rrf_k=self.rrf_k,
        )

    def evaluate_query(
        self,
        searcher_instance: Any,
        query: EvalQuery,
        top_k: int = 10,
    ) -> Dict[str, Any]:
        """Thực thi một câu hỏi trên một retriever và ghi nhận metrics."""
        t_start = time.perf_counter()
        status = "SUCCESS"
        error_msg = None
        retrieved_ids: List[str] = []
        scores: List[float] = []

        try:
            res = searcher_instance.search(query=query.question, top_k=top_k)
            if not isinstance(res, dict):
                raise TypeError("Searcher trả về kết quả không phải dict")
            nodes = res.get("related_nodes", [])
            if not nodes:
                status = "NO_RESULTS"
            else:
                for n in nodes:
                    nid = n.get("node_id")
                    if nid:
                        retrieved_ids.append(nid)
                        scores.append(n.get("score", 0.0))
        except Exception as e:
            status = "ERROR"
            error_msg = f"{type(e).__name__}: {str(e)}"
            logger.error("Lỗi khi tìm kiếm query %s: %s", query.query_id, error_msg)

        latency_ms = (time.perf_counter() - t_start) * 1000

        record = evaluate_single_query(
            query_id=query.query_id,
            question=query.question,
            hop_type=query.hop_type,
            retrieved_ids=retrieved_ids,
            ground_truth_ids=query.ground_truth_node_ids,
            latency_ms=latency_ms,
            status=status,
            error_message=error_msg,
            scores=scores,
        )
        return record

    def _compute_pool_hash(
        self, pool_entries: Dict[str, Dict[str, Any]], candidate_depth: int
    ) -> str:
        """Tính mã băm SHA-256 cố định trên toàn bộ query và danh sách ứng viên + văn bản passage."""
        canonical = []
        for qid in sorted(pool_entries.keys()):
            entry = pool_entries[qid]
            cands_repr = [
                {
                    "node_id": c.get("node_id"),
                    "rank": c.get("rank"),
                    "passage": _format_candidate_passage(c),
                }
                for c in entry.get("candidates", [])
            ]
            canonical.append(
                {
                    "query_id": qid,
                    "question": entry.get("question"),
                    "candidate_depth": candidate_depth,
                    "candidates": cands_repr,
                }
            )
        payload = json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode(
            "utf-8"
        )
        return hashlib.sha256(payload).hexdigest()[:16]

    @staticmethod
    def _compute_dataset_hash(queries: List[EvalQuery]) -> str:
        """Tạo fingerprint ổn định từ câu hỏi và nhãn của bộ đánh giá."""
        canonical = [
            {
                "query_id": query.query_id,
                "question": query.question,
                "ground_truth_node_ids": sorted(query.ground_truth_node_ids),
                "hop_type": query.hop_type,
            }
            for query in sorted(queries, key=lambda item: item.query_id)
        ]
        payload = json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode(
            "utf-8"
        )
        return hashlib.sha256(payload).hexdigest()[:16]

    @staticmethod
    def _format_pool_source_spec(
        pool_source: str, weight_semantic: float = 1.0, weight_bm25: float = 1.0
    ) -> str:
        src = pool_source.strip().lower()
        if src not in ("hybrid", "semantic", "weighted_rrf"):
            raise ValueError(
                f"pool_source không hợp lệ: {pool_source!r} (chỉ hỗ trợ 'hybrid', 'semantic', 'weighted_rrf')."
            )
        if src == "weighted_rrf":
            return (
                f"weighted_rrf[{float(weight_semantic):.4f},{float(weight_bm25):.4f}]"
            )
        return src

    def _run_stage1_pool_query(
        self,
        query_text: str,
        top_k: int,
        pool_source: str,
        weight_semantic: float,
        weight_bm25: float,
    ) -> Dict[str, Any]:
        src = pool_source.strip().lower()
        if src == "semantic":
            return self.semantic_searcher.search(query=query_text, top_k=top_k)
        if src == "weighted_rrf":
            weighted_searcher = HybridSearcher(
                semantic_searcher=self.semantic_searcher,
                bm25_searcher=self.bm25_searcher,
                default_rrf_k=getattr(self, "rrf_k", 60),
                weight_semantic=weight_semantic,
                weight_bm25=weight_bm25,
            )
            return weighted_searcher.search(
                query=query_text, top_k=top_k, use_reranker=False
            )
        return self.hybrid_searcher.search(
            query=query_text, top_k=top_k, use_reranker=False
        )

    def build_or_load_candidate_pool(
        self,
        queries: List[EvalQuery],
        pool_file: Path,
        candidate_depth: int = 30,
        warmup_steps: int = 2,
        pool_source: str = "hybrid",
        weight_semantic: float = 1.0,
        weight_bm25: float = 1.0,
    ) -> Dict[str, Any]:
        """Nạp candidate pool đã khóa từ đĩa hoặc tạo mới một lần duy nhất từ Stage 1."""
        pool_source_norm = pool_source.strip().lower()
        pool_source_spec = self._format_pool_source_spec(
            pool_source_norm, weight_semantic, weight_bm25
        )
        dataset_hash = self._compute_dataset_hash(queries)
        if pool_file.exists():
            with open(pool_file, "r", encoding="utf-8") as f:
                saved = json.load(f)
            entries = saved.get("entries", {})
            saved_depth = int(saved.get("candidate_depth", candidate_depth))
            saved_source_spec = saved.get("pool_source_spec", "hybrid")
            missing_qids = [q.query_id for q in queries if q.query_id not in entries]
            dataset_matches = saved.get("dataset_hash") == dataset_hash
            source_matches = saved_source_spec == pool_source_spec
            if (
                saved_depth == candidate_depth
                and not missing_qids
                and dataset_matches
                and source_matches
            ):
                subset_entries = {q.query_id: entries[q.query_id] for q in queries}
                computed_hash = self._compute_pool_hash(subset_entries, saved_depth)
                if saved.get("pool_hash") == computed_hash:
                    print(
                        f">> [LOCKED POOL] Đã nạp candidate pool cố định từ {pool_file} "
                        f"(source={pool_source_spec}, queries={len(subset_entries)}, depth={saved_depth}, pool_hash={computed_hash})"
                    )
                    return {
                        "candidate_depth": saved_depth,
                        "pool_source": pool_source_norm,
                        "pool_source_spec": pool_source_spec,
                        "dataset_hash": dataset_hash,
                        "pool_hash": computed_hash,
                        "pool_file": str(pool_file),
                        "entries": subset_entries,
                    }
            logger.warning(
                "Candidate pool tại %s không khớp hash/dataset/depth/source hiện tại (saved_depth=%s, saved_source=%s, expected_source=%s, missing=%d), sẽ tạo lại.",
                pool_file,
                saved_depth,
                saved_source_spec,
                pool_source_spec,
                len(missing_qids),
            )

        print(
            f">> [LOCKED POOL] Đang khởi tạo candidate pool cố định (source={pool_source_spec}, depth={candidate_depth}) cho {len(queries)} câu..."
        )
        for wq in queries[: max(warmup_steps, 1)]:
            self._run_stage1_pool_query(
                query_text=wq.question,
                top_k=candidate_depth,
                pool_source=pool_source_norm,
                weight_semantic=weight_semantic,
                weight_bm25=weight_bm25,
            )

        entries: Dict[str, Dict[str, Any]] = {}
        for i, q in enumerate(queries, start=1):
            t0 = time.perf_counter()
            res = self._run_stage1_pool_query(
                query_text=q.question,
                top_k=candidate_depth,
                pool_source=pool_source_norm,
                weight_semantic=weight_semantic,
                weight_bm25=weight_bm25,
            )
            stage1_ms = (time.perf_counter() - t0) * 1000.0
            raw_nodes = res.get("related_nodes", []) if isinstance(res, dict) else []
            cands = []
            for rank_idx, node in enumerate(raw_nodes[:candidate_depth], start=1):
                cands.append(
                    {
                        "node_id": node.get("node_id"),
                        "document_id": node.get("document_id"),
                        "title": node.get("title") or "",
                        "text": node.get("text") or "",
                        "full_text": node.get("full_text") or node.get("text") or "",
                        "score": float(node.get("score", 0.0)),
                        "rank": rank_idx,
                        "retrieval_source": node.get(
                            "retrieval_source", pool_source_norm
                        ),
                    }
                )
            entries[q.query_id] = {
                "query_id": q.query_id,
                "question": q.question,
                "hop_type": q.hop_type,
                "ground_truth_ids": list(q.ground_truth_node_ids),
                "stage1_latency_ms": round(stage1_ms, 2),
                "candidates": cands,
            }
            if i % 20 == 0 or i == len(queries):
                print(f"   [Pool] Đã trích xuất {i}/{len(queries)} câu...")

        pool_hash = self._compute_pool_hash(entries, candidate_depth)
        pool_data = {
            "created_at": datetime.datetime.now().isoformat(),
            "candidate_depth": candidate_depth,
            "pool_source": pool_source_norm,
            "pool_source_spec": pool_source_spec,
            "weight_semantic": float(weight_semantic),
            "weight_bm25": float(weight_bm25),
            "dataset_hash": dataset_hash,
            "total_queries": len(entries),
            "pool_hash": pool_hash,
            "entries": entries,
        }
        pool_file.parent.mkdir(parents=True, exist_ok=True)
        with open(pool_file, "w", encoding="utf-8") as f:
            json.dump(pool_data, f, ensure_ascii=False, indent=2)
        print(
            f">> [LOCKED POOL] Đã lưu candidate pool cố định tại {pool_file} (source={pool_source_spec}, pool_hash={pool_hash})"
        )
        return {
            "candidate_depth": candidate_depth,
            "pool_source": pool_source_norm,
            "pool_source_spec": pool_source_spec,
            "dataset_hash": dataset_hash,
            "pool_hash": pool_hash,
            "pool_file": str(pool_file),
            "entries": entries,
        }

    @staticmethod
    def _summarize_latencies(vals: List[float]) -> Dict[str, float]:
        if not vals:
            return {"avg_ms": 0.0, "median_ms": 0.0, "p95_ms": 0.0}
        s = sorted(vals)
        pos = 0.95 * (len(s) - 1)
        lo, hi = int(math.floor(pos)), int(math.ceil(pos))
        p95 = s[lo] + (pos - lo) * (s[hi] - s[lo])
        return {
            "avg_ms": round(sum(s) / len(s), 2),
            "median_ms": round(statistics.median(s), 2),
            "p95_ms": round(p95, 2),
        }

    def run_benchmark(
        self,
        queries: List[EvalQuery],
        methods: Optional[List[str]] = None,
        top_k: int = 10,
        candidate_pool: Optional[Dict[str, Any]] = None,
        warmup_steps: int = 3,
        reranker_max_length: Optional[int] = None,
        reranker_query_char_limit: Optional[int] = None,
        reranker_passage_char_limit: Optional[int] = None,
        rerank_fusion_mode: str = "none",
        rerank_fusion_alpha: float = 0.0,
        save_pool_logits_file: Optional[Path] = None,
    ) -> Dict[str, Dict[str, Any]]:
        """Chạy kiểm thử toàn bộ dataset trên các phương pháp được chỉ định."""
        results: Dict[str, Dict[str, Any]] = {}
        methods = methods or ["bm25", "semantic", "hybrid"]

        w_sem = getattr(self, "weight_semantic", 1.0)
        w_bm = getattr(self, "weight_bm25", 1.0)
        weighted_searcher = (
            HybridSearcher(
                semantic_searcher=self.semantic_searcher,
                bm25_searcher=self.bm25_searcher,
                default_rrf_k=getattr(self, "rrf_k", 60),
                weight_semantic=w_sem,
                weight_bm25=w_bm,
            )
            if self.semantic_searcher is not None and self.bm25_searcher is not None
            else None
        )

        base_searchers = {
            "bm25": ("BM25 (Lexical)", self.bm25_searcher),
            "semantic": ("Semantic (Dense Vector)", self.semantic_searcher),
            "hybrid": ("Hybrid (BM25 + Semantic RRF)", self.hybrid_searcher),
        }
        if weighted_searcher is not None:
            base_searchers["weighted_rrf"] = (
                f"Weighted RRF ({w_sem:.2f}/{w_bm:.2f})",
                weighted_searcher,
            )

        for method_key in methods:
            if method_key in ("hybrid_pool", "stage1_pool"):
                if not candidate_pool:
                    logger.warning(
                        "Phương pháp '%s' yêu cầu --candidate_pool_file; bỏ qua.",
                        method_key,
                    )
                    continue
                depth = candidate_pool["candidate_depth"]
                pool_hash = candidate_pool["pool_hash"]
                pool_src = candidate_pool.get("pool_source_spec", "hybrid")
                entries = candidate_pool["entries"]
                print(f"\n{'='*75}")
                print(
                    f">> Đang đánh giá: Stage-1 Locked Pool [{pool_src}] (depth={depth} -> Top-{top_k}, hash={pool_hash})..."
                )
                print(f"{'='*75}")
                query_records = []
                pool_hits_at_depth = 0
                for q in queries:
                    entry = entries[q.query_id]
                    cands = entry.get("candidates", [])
                    all_cand_ids = [c["node_id"] for c in cands if c.get("node_id")]
                    if any(nid in set(q.ground_truth_node_ids) for nid in all_cand_ids):
                        pool_hits_at_depth += 1
                    top_cands = cands[:top_k]
                    pred_ids = [c["node_id"] for c in top_cands if c.get("node_id")]
                    pred_scores = [float(c.get("score", 0.0)) for c in top_cands]
                    rec = evaluate_single_query(
                        query_id=q.query_id,
                        question=q.question,
                        hop_type=q.hop_type,
                        retrieved_ids=pred_ids,
                        ground_truth_ids=q.ground_truth_node_ids,
                        latency_ms=float(entry.get("stage1_latency_ms", 0.0)),
                        status="SUCCESS" if pred_ids else "NO_RESULTS",
                        scores=pred_scores,
                    )
                    rec["method"] = method_key
                    rec["candidate_ids"] = all_cand_ids
                    rec["rerank_latency_ms"] = 0.0
                    query_records.append(rec)

                rep = compute_evaluation_report(query_records)
                rep["run_metadata"] = {
                    "candidate_pool_hash": pool_hash,
                    "pool_source_spec": pool_src,
                    "dataset_hash": candidate_pool["dataset_hash"],
                    "candidate_depth": depth,
                    "pool_ceiling_hit_pct": round(
                        pool_hits_at_depth / max(len(queries), 1) * 100.0, 2
                    ),
                }
                results[method_key] = rep
                continue

            if method_key in ("hybrid_rerank", "rerank"):
                target_models = self.reranker_models or [
                    get_settings().reranker_model_name
                ]
                for rr_model in target_models:
                    short_name = rr_model.split("/")[-1]
                    eval_key = (
                        "hybrid_rerank"
                        if len(target_models) == 1
                        else f"hybrid_rerank[{short_name}]"
                    )
                    display_name = f"Stage1 + Rerank ({short_name})"
                    print(f"\n{'='*75}")
                    print(
                        f">> Đang nạp & đánh giá: {display_name} (Top-K = {top_k})..."
                    )
                    print(f"{'='*75}")

                    rr_kwargs: Dict[str, Any] = {}
                    if reranker_max_length is not None:
                        rr_kwargs["max_length"] = reranker_max_length
                    if reranker_query_char_limit is not None:
                        rr_kwargs["query_char_limit"] = reranker_query_char_limit
                    if reranker_passage_char_limit is not None:
                        rr_kwargs["passage_char_limit"] = reranker_passage_char_limit
                    reranker = (
                        CrossEncoderReranker(model_name=rr_model, **rr_kwargs)
                        if rr_kwargs
                        else CrossEncoderReranker(model_name=rr_model)
                    )
                    reranker.load_model()
                    runtime_meta = reranker.get_runtime_metadata()

                    query_records = []
                    rerank_only_latencies: List[float] = []

                    if candidate_pool is not None:
                        entries = candidate_pool["entries"]
                        pool_hash = candidate_pool["pool_hash"]
                        depth = candidate_pool["candidate_depth"]
                        query_cand_pairs = [
                            (q.question, entries[q.query_id].get("candidates", []))
                            for q in queries
                        ]
                        trunc_stats = reranker.measure_truncation_stats(
                            query_cand_pairs
                        )
                        print(
                            f"   [Audit] effective_max_length={runtime_meta['effective_max_length']} "
                            f"(configured={runtime_meta['configured_max_length']}) | "
                            f"truncated_pairs={trunc_stats['truncated_pairs']}/{trunc_stats['total_pairs']} "
                            f"({trunc_stats['truncated_pairs_pct']}%) | p95_tokens={trunc_stats['p95_tokens']} "
                            f"| max_tokens={trunc_stats['max_tokens']}"
                        )
                        if trunc_stats["truncated_pairs"]:
                            raise ValueError(
                                f"Controlled benchmark requires zero tokenizer truncation; "
                                f"{rr_model} would truncate {trunc_stats['truncated_pairs']}/"
                                f"{trunc_stats['total_pairs']} candidate pairs. Reduce the "
                                "shared character limits or use a shorter common input."
                            )
                        # Warm-up trên batch thật đầu tiên trước khi bấm giờ
                        first_cands = entries[queries[0].query_id].get("candidates", [])
                        warm_pairs = [
                            (queries[0].question, _format_candidate_passage(c))
                            for c in first_cands
                        ]
                        reranker.warmup(
                            sample_pairs=warm_pairs or None, steps=warmup_steps
                        )

                        use_cuda = (
                            str(reranker.device).startswith("cuda")
                            and torch.cuda.is_available()
                        )
                        logits_entries: Dict[str, Any] = {}
                        save_logits_active = (
                            save_pool_logits_file is not None
                            and len(target_models) == 1
                        )
                        for i, q in enumerate(queries, start=1):
                            entry = entries[q.query_id]
                            cands = entry.get("candidates", [])
                            all_cand_ids = [
                                c["node_id"] for c in cands if c.get("node_id")
                            ]
                            status = "SUCCESS"
                            err_msg = None
                            pred_ids: List[str] = []
                            pred_scores: List[float] = []

                            if use_cuda:
                                torch.cuda.synchronize()
                            t_rr = time.perf_counter()
                            try:
                                rerank_kwargs: Dict[str, Any] = {
                                    "query": q.question,
                                    "candidates": cands,
                                    "top_k": (
                                        len(cands) if save_logits_active else top_k
                                    ),
                                }
                                if (
                                    rerank_fusion_mode != "none"
                                    or float(rerank_fusion_alpha) != 0.0
                                ):
                                    rerank_kwargs["fusion_mode"] = rerank_fusion_mode
                                    rerank_kwargs["fusion_alpha"] = rerank_fusion_alpha
                                reranked_all = reranker.rerank(**rerank_kwargs)
                                if use_cuda:
                                    torch.cuda.synchronize()
                                rr_ms = (time.perf_counter() - t_rr) * 1000.0
                                reranked = reranked_all[:top_k]
                                if not reranked:
                                    status = "NO_RESULTS"
                                else:
                                    for n in reranked:
                                        if n.get("node_id"):
                                            pred_ids.append(n["node_id"])
                                            pred_scores.append(
                                                float(
                                                    n.get(
                                                        "fused_score",
                                                        n.get(
                                                            "rerank_logit",
                                                            n.get("score", 0.0),
                                                        ),
                                                    )
                                                )
                                            )
                                if save_logits_active:
                                    logit_by_rank = {}
                                    logit_by_id = {}
                                    for item in reranked_all:
                                        lg = float(
                                            item.get(
                                                "rerank_logit",
                                                item.get("score", 0.0),
                                            )
                                        )
                                        if item.get("pre_rerank_rank") is not None:
                                            logit_by_rank[
                                                int(item["pre_rerank_rank"])
                                            ] = lg
                                        if item.get("node_id"):
                                            logit_by_id[item["node_id"]] = lg
                                    logits_entries[q.query_id] = {
                                        "query_id": q.query_id,
                                        "stage1_latency_ms": float(
                                            entry.get("stage1_latency_ms", 0.0)
                                        ),
                                        "rerank_latency_ms": round(rr_ms, 2),
                                        "candidates": [
                                            {
                                                "node_id": c.get("node_id"),
                                                "score": float(c.get("score") or 0.0),
                                                "rank": int(c.get("rank") or idx),
                                                "rerank_logit": logit_by_rank.get(
                                                    int(c.get("rank") or idx),
                                                    logit_by_id.get(
                                                        c.get("node_id"), 0.0
                                                    ),
                                                ),
                                            }
                                            for idx, c in enumerate(cands, start=1)
                                        ],
                                    }
                            except Exception as e:
                                if use_cuda:
                                    torch.cuda.synchronize()
                                rr_ms = (time.perf_counter() - t_rr) * 1000.0
                                status = "ERROR"
                                err_msg = f"{type(e).__name__}: {str(e)}"
                                logger.error(
                                    "Lỗi rerank query %s: %s", q.query_id, err_msg
                                )

                            total_ms = (
                                float(entry.get("stage1_latency_ms", 0.0)) + rr_ms
                            )
                            if status != "ERROR":
                                rerank_only_latencies.append(rr_ms)
                            rec = evaluate_single_query(
                                query_id=q.query_id,
                                question=q.question,
                                hop_type=q.hop_type,
                                retrieved_ids=pred_ids,
                                ground_truth_ids=q.ground_truth_node_ids,
                                latency_ms=total_ms,
                                status=status,
                                error_message=err_msg,
                                scores=pred_scores,
                            )
                            rec["method"] = eval_key
                            rec["candidate_ids"] = all_cand_ids
                            rec["rerank_latency_ms"] = round(rr_ms, 2)
                            query_records.append(rec)
                            if i % 20 == 0 or i == len(queries):
                                print(f"   Đã xử lý {i}/{len(queries)} câu...")

                        rr_lat_summary = self._summarize_latencies(
                            rerank_only_latencies
                        )
                        if save_logits_active and save_pool_logits_file is not None:
                            out_logits = Path(save_pool_logits_file)
                            out_logits.parent.mkdir(parents=True, exist_ok=True)
                            payload = {
                                "created_at": datetime.datetime.now().isoformat(),
                                "model_name": rr_model,
                                "effective_max_length": runtime_meta[
                                    "effective_max_length"
                                ],
                                "pool_hash": pool_hash,
                                "pool_source_spec": candidate_pool.get(
                                    "pool_source_spec", "hybrid"
                                ),
                                "dataset_hash": candidate_pool["dataset_hash"],
                                "candidate_depth": depth,
                                "rerank_only_latency": rr_lat_summary,
                                "entries": logits_entries,
                            }
                            with open(out_logits, "w", encoding="utf-8") as lf:
                                json.dump(payload, lf, ensure_ascii=False, indent=2)
                            print(
                                f"   [Logit Cache] Đã lưu pool logits ({len(logits_entries)} queries) -> {out_logits}"
                            )

                        rep = compute_evaluation_report(query_records)
                        rep["run_metadata"] = {
                            **runtime_meta,
                            "warmup_steps": warmup_steps,
                            "candidate_pool_hash": pool_hash,
                            "pool_source_spec": candidate_pool.get(
                                "pool_source_spec", "hybrid"
                            ),
                            "dataset_hash": candidate_pool["dataset_hash"],
                            "candidate_depth": depth,
                            "fusion_mode": rerank_fusion_mode,
                            "fusion_alpha": float(rerank_fusion_alpha),
                            "truncation": trunc_stats,
                            "rerank_only_latency": rr_lat_summary,
                        }
                        results[eval_key] = rep
                    else:
                        reranker.warmup(steps=warmup_steps)
                        rr_searcher = HybridSearcher(
                            semantic_searcher=self.semantic_searcher,
                            bm25_searcher=self.bm25_searcher,
                            default_rrf_k=self.rrf_k,
                            reranker=reranker,
                        )
                        for i, q in enumerate(queries, start=1):
                            rec = self.evaluate_query(rr_searcher, q, top_k=top_k)
                            rec["method"] = eval_key
                            query_records.append(rec)
                            if i % 10 == 0 or i == len(queries):
                                print(f"   Đã xử lý {i}/{len(queries)} câu...")
                        rep = compute_evaluation_report(query_records)
                        rep["run_metadata"] = {
                            **runtime_meta,
                            "warmup_steps": warmup_steps,
                        }
                        results[eval_key] = rep
                        del rr_searcher

                    # Giải phóng RAM/VRAM trước khi nạp model reranker tiếp theo
                    del reranker
                    gc.collect()
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                continue

            if method_key not in base_searchers:
                logger.warning("Bỏ qua phương pháp không hỗ trợ: %s", method_key)
                continue

            display_name, searcher = base_searchers[method_key]
            print(f"\n{'='*75}")
            print(f">> Đang chạy đánh giá: {display_name} (Top-K = {top_k})...")
            print(f"{'='*75}")

            # Warm-up nhẹ trước khi bấm giờ
            for wq in queries[: min(max(warmup_steps, 1), len(queries))]:
                searcher.search(query=wq.question, top_k=top_k)

            query_records = []
            for i, q in enumerate(queries, start=1):
                rec = self.evaluate_query(searcher, q, top_k=top_k)
                rec["method"] = method_key
                query_records.append(rec)
                if i % 10 == 0 or i == len(queries):
                    print(f"   Đã xử lý {i}/{len(queries)} câu...")

            report = compute_evaluation_report(query_records)
            results[method_key] = report

        return results


def evaluate_fusion_grid_from_logits(
    queries: Sequence[EvalQuery],
    cached_pool_logits: Dict[str, Any],
    depths: Sequence[int] = (15, 20, 30),
    alphas: Sequence[float] = (0.0, 0.2, 0.3, 0.4, 0.5),
    fusion_modes: Sequence[str] = ("minmax", "rank_fusion"),
    top_k: int = 10,
    rank_rrf_k: int = 60,
) -> List[Dict[str, Any]]:
    """Tái sử dụng logits đã chấm trên depth tối đa để duyệt lưới (depth, mode, alpha) trên tập Val."""
    entries = cached_pool_logits.get("entries", {})
    max_cached_depth = int(cached_pool_logits.get("candidate_depth") or 30)
    expected_dataset_hash = RetrievalEvaluator._compute_dataset_hash(list(queries))
    cached_dataset_hash = cached_pool_logits.get("dataset_hash")
    if cached_dataset_hash and cached_dataset_hash != expected_dataset_hash:
        raise ValueError(
            "Dataset mismatch vs cached_pool_logits "
            f"(cached={cached_dataset_hash}, current={expected_dataset_hash})."
        )
    missing = [q.query_id for q in queries if q.query_id not in entries]
    if missing:
        raise ValueError(
            f"cached_pool_logits thiếu {len(missing)} queries (ví dụ: {missing[:3]})."
        )

    base_lat = cached_pool_logits.get("rerank_only_latency") or {}
    base_median_ms = float(base_lat.get("median_ms") or 0.0)
    rows: List[Dict[str, Any]] = []

    for depth in depths:
        depth_i = int(depth)
        if depth_i <= 0 or depth_i > max_cached_depth:
            raise ValueError(
                f"Grid depth={depth_i} phải nằm trong [1, {max_cached_depth}]."
            )
        scale = depth_i / max(max_cached_depth, 1)
        est_rerank_median_ms = round(base_median_ms * scale, 2)

        for mode in fusion_modes:
            for alpha in alphas:
                alpha_f = round(float(alpha), 4)
                query_records = []
                pool_hits = 0
                for q in queries:
                    entry = entries[q.query_id]
                    sub_cands = entry.get("candidates", [])[:depth_i]
                    sub_logits = [float(c.get("rerank_logit", 0.0)) for c in sub_cands]
                    all_cand_ids = [c["node_id"] for c in sub_cands if c.get("node_id")]
                    if any(nid in set(q.ground_truth_node_ids) for nid in all_cand_ids):
                        pool_hits += 1
                    fused_top = fuse_stage1_and_rerank_scores(
                        candidates=sub_cands,
                        raw_logits=sub_logits,
                        fusion_mode=mode,
                        alpha=alpha_f,
                        rank_rrf_k=rank_rrf_k,
                        top_k=top_k,
                    )
                    pred_ids = [n["node_id"] for n in fused_top if n.get("node_id")]
                    pred_scores = [
                        float(n.get("fused_score", n.get("rerank_logit", 0.0)))
                        for n in fused_top
                    ]
                    rec = evaluate_single_query(
                        query_id=q.query_id,
                        question=q.question,
                        hop_type=q.hop_type,
                        retrieved_ids=pred_ids,
                        ground_truth_ids=q.ground_truth_node_ids,
                        latency_ms=float(entry.get("stage1_latency_ms", 0.0))
                        + est_rerank_median_ms,
                        status="SUCCESS" if pred_ids else "NO_RESULTS",
                        scores=pred_scores,
                    )
                    query_records.append(rec)

                overall = compute_evaluation_report(query_records)["overall"]
                rows.append(
                    {
                        "depth": depth_i,
                        "fusion_mode": mode,
                        "alpha": alpha_f,
                        "pool_ceiling_hit_pct": round(
                            pool_hits / max(len(queries), 1) * 100.0, 2
                        ),
                        "hit@1": float(overall.get("hit@1", 0.0)),
                        "hit@5": float(overall.get("hit@5", 0.0)),
                        "hit@10": float(overall.get("hit@10", 0.0)),
                        "mrr@10": float(overall.get("mrr@10", 0.0)),
                        "ndcg@10": float(overall.get("ndcg@10", 0.0)),
                        "est_rerank_median_ms": est_rerank_median_ms,
                    }
                )
    return rows


def select_best_fusion_config(
    grid_rows: Sequence[Dict[str, Any]],
    primary_metric: str = "mrr@10",
    max_est_rerank_ms: Optional[float] = None,
) -> Dict[str, Any]:
    """Chọn đúng 1 cấu hình thắng cuộc trên tập Val theo quy tắc định trước."""
    if not grid_rows:
        raise ValueError("grid_rows rỗng, không thể chọn cấu hình.")
    candidates = list(grid_rows)
    if max_est_rerank_ms is not None:
        filtered = [
            r
            for r in candidates
            if float(r.get("est_rerank_median_ms", 0.0)) <= float(max_est_rerank_ms)
        ]
        if filtered:
            candidates = filtered

    mode_priority = {"minmax": 0, "rank_fusion": 1, "none": 2}
    best = max(
        candidates,
        key=lambda r: (
            round(float(r.get(primary_metric, 0.0)), 6),
            round(float(r.get("hit@5", 0.0)), 6),
            round(float(r.get("hit@1", 0.0)), 6),
            -int(r.get("depth", 999)),
            -float(r.get("alpha", 1.0)),
            -mode_priority.get(str(r.get("fusion_mode", "")), 9),
        ),
    )
    return dict(best)


def export_evaluation_results(
    results: Dict[str, Dict[str, Any]],
    validation_report: Dict[str, Any],
    output_dir: Path,
    top_k: int = 10,
) -> Tuple[Path, Path, Path]:
    """Xuất kết quả ra CSV chi tiết, JSON tổng hợp và file Markdown báo cáo."""
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    # 1. Xuất file CSV chi tiết
    csv_path = output_dir / f"retrieval_evaluation_detailed_{timestamp_str}.csv"
    fieldnames = [
        "method",
        "query_id",
        "hop_type",
        "status",
        "first_hit_rank",
        "hit@1",
        "hit@5",
        "hit@10",
        "recall@1",
        "recall@5",
        "recall@10",
        "mrr@10",
        "ndcg@10",
        "latency_ms",
        "rerank_latency_ms",
        "ground_truth_ids",
        "predicted_ids",
        "candidate_ids",
        "question",
        "error_message",
    ]

    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for method, report in results.items():
            for q in report.get("queries", []):
                row = {
                    "method": method,
                    "query_id": q["query_id"],
                    "hop_type": q["hop_type"],
                    "status": q["status"],
                    "first_hit_rank": q["first_hit_rank"] or "",
                    "hit@1": q["hit@1"],
                    "hit@5": q["hit@5"],
                    "hit@10": q["hit@10"],
                    "recall@1": q["recall@1"],
                    "recall@5": q["recall@5"],
                    "recall@10": q["recall@10"],
                    "mrr@10": q["mrr@10"],
                    "ndcg@10": q["ndcg@10"],
                    "latency_ms": q["latency_ms"],
                    "rerank_latency_ms": q.get("rerank_latency_ms", ""),
                    "ground_truth_ids": ";".join(q["ground_truth_ids"]),
                    "predicted_ids": ";".join(q["predicted_ids"]),
                    "candidate_ids": ";".join(q.get("candidate_ids", [])),
                    "question": q["question"],
                    "error_message": q["error_message"],
                }
                writer.writerow(row)

    # 2. Xuất file JSON tổng hợp
    json_path = output_dir / f"retrieval_evaluation_summary_{timestamp_str}.json"
    summary_data = {
        "timestamp": datetime.datetime.now().isoformat(),
        "top_k": top_k,
        "validation_report": validation_report,
        "overall_summary": {method: rep["overall"] for method, rep in results.items()},
        "by_hop_type_summary": {
            method: rep["by_hop_type"] for method, rep in results.items()
        },
        "run_metadata": {
            method: rep.get("run_metadata", {})
            for method, rep in results.items()
            if rep.get("run_metadata")
        },
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(summary_data, f, ensure_ascii=False, indent=2)

    # 3. Xuất file Markdown báo cáo
    md_path = output_dir / f"retrieval_evaluation_report_{timestamp_str}.md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("# Báo Cáo Thực Nghiệm Đánh Giá Retrieval (Ablation Study)\n\n")
        f.write(
            f"- **Thời gian thực nghiệm:** {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        )
        f.write(
            f"- **Tập dữ liệu:** `{validation_report.get('dataset_file')}` ({validation_report.get('total_queries')} câu hỏi)\n"
        )
        f.write(
            f"- **Phân bố độ phức tạp:** `{validation_report.get('hop_type_distribution')}`\n"
        )
        f.write(f"- **Ngưỡng cắt Top-K:** {top_k}\n\n")

        f.write("## 1. Bảng So Sánh Hiệu Năng Tổng Thể (Overall Performance)\n\n")
        f.write(
            "| Phương pháp | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | Recall@1 (%) | Recall@5 (%) | Recall@10 (%) | MRR@10 | NDCG@10 | Latency TB / Med / P95 (ms) |\n"
        )
        f.write(
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |\n"
        )

        default_labels = {
            "bm25": "BM25 (Lexical)",
            "semantic": "Dense Semantic (vnlegal-lal)",
            "hybrid": "**Hybrid (BM25 + Semantic RRF, k=10)**",
            "hybrid_pool": "**Hybrid Stage-1 Pool (depth->Top-10)**",
        }
        for m_key in results:
            m_name = default_labels.get(m_key, f"**{m_key}**")
            ov = results[m_key]["overall"]
            lat_cell = (
                f"{ov['avg_latency_ms']} / {ov.get('median_latency_ms', 0.0)} / "
                f"{ov.get('p95_latency_ms', 0.0)}"
            )
            f.write(
                f"| {m_name} | {ov['hit@1']}% | {ov['hit@5']}% | {ov['hit@10']}% | "
                f"{ov['recall@1']}% | {ov['recall@5']}% | {ov['recall@10']}% | "
                f"{ov['mrr@10']:.4f} | {ov['ndcg@10']:.4f} | {lat_cell} |\n"
            )

        meta_items = [
            (mk, rep.get("run_metadata"))
            for mk, rep in results.items()
            if rep.get("run_metadata")
        ]
        if meta_items:
            f.write(
                "\n## 1b. Kiểm Soát Thực Nghiệm (Locked Pool, Giới Hạn Token & Rerank Latency)\n\n"
            )
            for mk, rm in meta_items:
                f.write(f"- **`{mk}`**: ")
                parts = []
                if "candidate_pool_hash" in rm:
                    parts.append(
                        f"`pool_hash={rm['candidate_pool_hash']}` (depth={rm.get('candidate_depth')})"
                    )
                if "pool_ceiling_hit_pct" in rm:
                    parts.append(
                        f"trần Hit@{rm.get('candidate_depth')} của pool = `{rm['pool_ceiling_hit_pct']}%`"
                    )
                if "effective_max_length" in rm:
                    parts.append(
                        f"`device={rm.get('device')}` (`{rm.get('gpu_name') or 'CPU'}`, `{rm.get('dtype')}`, `batch_size={rm.get('batch_size')}`)"
                    )
                    parts.append(
                        f"`effective_max_length={rm['effective_max_length']}` (configured `{rm.get('configured_max_length')}`)"
                    )
                if "truncation" in rm:
                    tr = rm["truncation"]
                    parts.append(
                        f"cặp bị cắt token: `{tr['truncated_pairs']}/{tr['total_pairs']}` (`{tr['truncated_pairs_pct']}%`, p95={tr['p95_tokens']} tok, max={tr['max_tokens']} tok)"
                    )
                if "rerank_only_latency" in rm:
                    rl = rm["rerank_only_latency"]
                    parts.append(
                        f"Rerank-only latency (Avg/Med/P95): `{rl['avg_ms']} / {rl['median_ms']} / {rl['p95_ms']} ms`"
                    )
                f.write("; ".join(parts) + "\n")

        f.write("\n## 2. Phân Tích Chi Tiết Theo Hop Type (Độ phức tạp truy xuất)\n\n")
        all_hops = sorted(validation_report.get("hop_type_distribution", {}).keys())
        for ht in all_hops:
            f.write(f"### Nhóm: `{ht}`\n\n")
            f.write(
                "| Phương pháp | Hit@1 (%) | Hit@5 (%) | Hit@10 (%) | Recall@5 (%) | Recall@10 (%) | MRR@10 |\n"
            )
            f.write("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |\n")
            for m_key in results:
                if ht in results[m_key]["by_hop_type"]:
                    m_name = default_labels.get(m_key, f"**{m_key}**")
                    sub = results[m_key]["by_hop_type"][ht]
                    f.write(
                        f"| {m_name} | {sub['hit@1']}% | {sub['hit@5']}% | {sub['hit@10']}% | "
                        f"{sub['recall@5']}% | {sub['recall@10']}% | {sub['mrr@10']:.4f} |\n"
                    )
            f.write("\n")

        f.write("## 3. Nhận Xét & Kết Luận Khoa Học\n\n")
        f.write(
            "- **BM25:** Kết quả và độ trễ được đo trên tập câu hỏi này; không suy rộng sang mọi truy vấn.\n"
        )
        f.write(
            "- **Dense Semantic:** So sánh các metric trong bảng; cần kiểm thử thêm để kết luận khả năng xử lý diễn đạt khác từ khóa.\n"
        )
        if "semantic" in results and "hybrid" in results:
            sem = results["semantic"]["overall"]
            hyb = results["hybrid"]["overall"]
            for metric in ("hit@1", "hit@5", "recall@5", "recall@10", "mrr@10"):
                diff = hyb[metric] - sem[metric]
                relation = (
                    "cao hơn" if diff > 0 else ("thấp hơn" if diff < 0 else "bằng")
                )
                f.write(
                    f"- **Hybrid so với Semantic – {metric}:** {relation} ({hyb[metric]} so với {sem[metric]}).\n"
                )
            f.write(
                "- **Lưu ý:** Đây là kết quả retrieval trước graph traversal. Không thể suy ra Hybrid vượt trội trên mọi tình huống chỉ từ benchmark này.\n"
            )

    return csv_path, json_path, md_path


def print_comparison_table(results: Dict[str, Dict[str, Any]]) -> None:
    """In bảng so sánh Markdown ra terminal."""
    print("\n" + "=" * 98)
    print("                         BẢNG TỔNG HỢP SO SÁNH HIỆU NĂNG RETRIEVAL")
    print("=" * 98)
    header = (
        f"{'Phương pháp':<36} | {'Hit@1':<7} | {'Hit@5':<7} | {'Hit@10':<7} | "
        f"{'Rec@5':<7} | {'Rec@10':<7} | {'MRR@10':<7} | {'Latency':<10}"
    )
    print(header)
    print("-" * 98)

    default_labels = {
        "bm25": "BM25 (Lexical)",
        "semantic": "Semantic (vnlegal-lal)",
        "hybrid": "Hybrid (BM25+Sem RRF)",
    }
    for m_key in results:
        m_name = default_labels.get(m_key, m_key)[:36]
        ov = results[m_key]["overall"]
        row = (
            f"{m_name:<36} | {ov['hit@1']:>5.1f}% | {ov['hit@5']:>5.1f}% | {ov['hit@10']:>5.1f}% | "
            f"{ov['recall@5']:>5.1f}% | {ov['recall@10']:>5.1f}% | {ov['mrr@10']:>7.4f} | {ov['avg_latency_ms']:>6.1f} ms"
        )
        print(row)
    print("=" * 98 + "\n")


def resolve_path(path_str: str, base_dir: Path) -> Path:
    """Chuẩn hóa đường dẫn tương đối, tránh lỗi lặp backend/backend."""
    p = Path(path_str)
    if p.is_absolute():
        return p
    # Thử ghép trực tiếp
    cand1 = base_dir / p
    if cand1.exists() or cand1.parent.exists():
        return cand1
    # Nếu path_str bắt đầu bằng backend/ và base_dir kết thúc bằng backend
    if path_str.startswith("backend/") or path_str.startswith("backend\\"):
        sub = path_str[8:]
        cand2 = base_dir / sub
        if cand2.exists() or cand2.parent.exists():
            return cand2
    return cand1


def stratified_split_queries(
    queries: List[EvalQuery],
    split: str = "all",
    val_ratio: float = 0.3,
    seed: int = 42,
) -> List[EvalQuery]:
    """Chia tập dữ liệu phân tầng theo hop_type thành 'val' và 'test' không giao nhau."""
    norm_split = (split or "all").strip().lower()
    if norm_split == "all":
        return list(queries)
    if norm_split not in ("val", "test"):
        raise ValueError(
            f"split không hợp lệ: {split!r} (chỉ hỗ trợ 'all', 'val', 'test')."
        )
    if not (0.0 < val_ratio < 1.0):
        raise ValueError(
            f"val_ratio phải nằm trong khoảng (0, 1), nhận được {val_ratio}."
        )

    by_hop: Dict[str, List[EvalQuery]] = defaultdict(list)
    for q in queries:
        by_hop[q.hop_type or "UNKNOWN"].append(q)

    rng = random.Random(seed)
    val_ids: Set[str] = set()
    for hop_type in sorted(by_hop.keys()):
        group = sorted(by_hop[hop_type], key=lambda item: item.query_id)
        rng.shuffle(group)
        if len(group) <= 1:
            continue
        val_count = min(len(group) - 1, max(1, int(round(len(group) * val_ratio))))
        for item in group[:val_count]:
            val_ids.add(item.query_id)

    if norm_split == "val":
        return [q for q in queries if q.query_id in val_ids]
    return [q for q in queries if q.query_id not in val_ids]


def main():
    parser = argparse.ArgumentParser(
        description="Chạy Retrieval Evaluation độc lập (BM25 vs Semantic vs Hybrid)."
    )
    parser.add_argument(
        "--dataset",
        type=str,
        default="data/eval/zalo_blds_scope.json",
        help="Đường dẫn file dataset JSON.",
    )
    parser.add_argument(
        "--top_k",
        type=int,
        default=10,
        help="Số lượng kết quả top-k cần lấy (mặc định: 10).",
    )
    parser.add_argument(
        "--methods",
        type=str,
        default="bm25,semantic,hybrid",
        help="Danh sách các phương pháp cần chạy (phân tách bởi dấu phẩy, ví dụ: 'bm25,semantic,hybrid').",
    )
    parser.add_argument(
        "--output_dir",
        type=str,
        default="experiments/eval",
        help="Thư mục xuất báo cáo CSV, JSON và Markdown.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Yêu cầu Neo4j và Chroma, không cho phép fallback",
    )
    parser.add_argument(
        "--rrf_k",
        type=int,
        default=60,
        help="Hằng số làm mịn RRF cho Hybrid Search (mặc định: 60).",
    )
    parser.add_argument(
        "--reranker_models",
        type=str,
        default=None,
        help="Danh sách model Reranker cần so sánh (phân tách bởi dấu phẩy, vd: 'AITeamVN/Vietnamese_Reranker,BAAI/bge-reranker-v2-m3').",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Giới hạn số câu hỏi đầu tiên khi chạy thử nghiệm nhanh.",
    )
    parser.add_argument(
        "--candidate_pool_file",
        type=str,
        default=None,
        help="Đường dẫn file JSON khóa cứng candidate pool Stage 1 để mọi Reranker chấm trên cùng ứng viên.",
    )
    parser.add_argument(
        "--candidate_depth",
        type=int,
        default=30,
        help="Số lượng ứng viên mỗi câu hỏi trong locked candidate pool (mặc định: 30).",
    )
    parser.add_argument(
        "--warmup_steps",
        type=int,
        default=3,
        help="Số lượt warm-up trước khi đo latency (mặc định: 3).",
    )
    parser.add_argument(
        "--split",
        type=str,
        default="all",
        help="Chia tập dữ liệu: 'all' (mặc định), 'val' hoặc 'test'.",
    )
    parser.add_argument(
        "--val_ratio",
        type=float,
        default=0.3,
        help="Tỷ lệ tập validation khi dùng --split val|test (mặc định: 0.3).",
    )
    parser.add_argument(
        "--split_seed",
        type=int,
        default=42,
        help="Hạt giống ngẫu nhiên cố định khi chia tập val/test (mặc định: 42).",
    )
    parser.add_argument(
        "--pool_source",
        type=str,
        default="hybrid",
        help="Nguồn trích xuất Stage-1 candidate pool: 'hybrid' | 'semantic' | 'weighted_rrf'.",
    )
    parser.add_argument(
        "--weight_semantic",
        type=float,
        default=1.0,
        help="Trọng số nhánh Semantic cho Weighted RRF (mặc định: 1.0).",
    )
    parser.add_argument(
        "--weight_bm25",
        type=float,
        default=1.0,
        help="Trọng số nhánh BM25 cho Weighted RRF (mặc định: 1.0).",
    )
    parser.add_argument(
        "--reranker_max_length",
        type=int,
        default=None,
        help="Ghi đè max_length token cho Cross-Encoder Reranker (tùy chọn).",
    )
    parser.add_argument(
        "--reranker_query_char_limit",
        type=int,
        default=None,
        help="Ghi đè giới hạn ký tự query trước khi tokenize (0 = không cắt).",
    )
    parser.add_argument(
        "--reranker_passage_char_limit",
        type=int,
        default=None,
        help="Ghi đè giới hạn ký tự passage trước khi tokenize (0 = không cắt).",
    )
    parser.add_argument(
        "--rerank_fusion_mode",
        type=str,
        default="none",
        help="Cách kết hợp điểm Stage-1 + Rerank: 'none' | 'minmax' | 'rank_fusion'.",
    )
    parser.add_argument(
        "--rerank_fusion_alpha",
        type=float,
        default=0.0,
        help="Trọng số nhánh Stage-1 trong score fusion [0.0..1.0] (mặc định: 0.0).",
    )
    parser.add_argument(
        "--save_pool_logits",
        type=str,
        default=None,
        help="Lưu cache logits Cross-Encoder trên depth tối đa để tái sử dụng cho tuning Val.",
    )
    parser.add_argument(
        "--eval_fusion_grid_logits",
        type=str,
        default=None,
        help="Đọc file logits đã cache trên Val và duyệt lưới (depth, mode, alpha) mà không chạy lại model.",
    )
    parser.add_argument(
        "--grid_depths",
        type=str,
        default="15,20,30",
        help="Danh sách depth để thử trên cached logits (mặc định: 15,20,30).",
    )
    parser.add_argument(
        "--grid_alphas",
        type=str,
        default="0.0,0.2,0.3,0.4,0.5",
        help="Danh sách alpha để thử trên cached logits (mặc định: 0.0,0.2,0.3,0.4,0.5).",
    )
    parser.add_argument(
        "--grid_fusion_modes",
        type=str,
        default="minmax,rank_fusion",
        help="Danh sách fusion_mode để thử trên cached logits (mặc định: minmax,rank_fusion).",
    )
    parser.add_argument(
        "--grid_max_rerank_ms",
        type=float,
        default=None,
        help="Giới hạn trần latency ước lượng (ms) khi chọn cấu hình trên Val (tùy chọn).",
    )
    args = parser.parse_args()

    backend_dir = Path(__file__).resolve().parents[2]
    dataset_path = resolve_path(args.dataset, backend_dir)
    output_dir = resolve_path(args.output_dir, backend_dir)

    methods = [m.strip().lower() for m in args.methods.split(",") if m.strip()]
    reranker_models = (
        [m.strip() for m in args.reranker_models.split(",") if m.strip()]
        if args.reranker_models
        else None
    )

    print(f">> Nạp dataset: {dataset_path}")
    loader = EvaluationDatasetLoader(
        kg_nodes_path=backend_dir / "data" / "processed" / "nodes.json"
    )
    queries, val_report = loader.load_dataset(dataset_path)
    if args.split.strip().lower() != "all":
        queries = stratified_split_queries(
            queries,
            split=args.split,
            val_ratio=args.val_ratio,
            seed=args.split_seed,
        )
        val_report = dict(val_report)
        val_report["split"] = args.split.strip().lower()
        val_report["val_ratio"] = args.val_ratio
        val_report["split_seed"] = args.split_seed
        val_report["total_queries"] = len(queries)
        val_report["hop_type_distribution"] = dict(Counter(q.hop_type for q in queries))
        print(
            f">> Áp dụng --split={args.split} (ratio={args.val_ratio}, seed={args.split_seed}): {len(queries)} queries."
        )
    if args.limit is not None and args.limit > 0:
        queries = queries[: args.limit]
        val_report = dict(val_report)
        val_report["total_queries"] = len(queries)
        val_report["hop_type_distribution"] = dict(Counter(q.hop_type for q in queries))
        print(
            f">> Áp dụng --limit={args.limit}: chạy trên {len(queries)} queries đầu tiên."
        )

    print(f">> Đã nạp {len(queries)} queries.")
    print(f"   Phân bố hop_type: {val_report.get('hop_type_distribution')}")
    if not val_report.get("is_valid"):
        raise ValueError(f"Dataset không hợp lệ: {val_report}")
    if val_report.get("unmatched_kg_nodes"):
        print(
            f"   CẢNH BÁO node không có trong KG: {val_report.get('unmatched_kg_nodes')}"
        )

    if args.eval_fusion_grid_logits:
        logits_path = resolve_path(args.eval_fusion_grid_logits, backend_dir)
        with open(logits_path, "r", encoding="utf-8") as lf:
            cached_logits = json.load(lf)
        depths = [int(x.strip()) for x in args.grid_depths.split(",") if x.strip()]
        alphas = [float(x.strip()) for x in args.grid_alphas.split(",") if x.strip()]
        fusion_modes = [
            x.strip().lower() for x in args.grid_fusion_modes.split(",") if x.strip()
        ]
        grid_rows = evaluate_fusion_grid_from_logits(
            queries=queries,
            cached_pool_logits=cached_logits,
            depths=depths,
            alphas=alphas,
            fusion_modes=fusion_modes,
            top_k=args.top_k,
            rank_rrf_k=args.rrf_k,
        )
        selected = select_best_fusion_config(
            grid_rows=grid_rows,
            primary_metric="mrr@10",
            max_est_rerank_ms=args.grid_max_rerank_ms,
        )
        output_dir.mkdir(parents=True, exist_ok=True)
        grid_csv = output_dir / "fusion_grid_val.csv"
        with open(grid_csv, "w", encoding="utf-8", newline="") as gf:
            fieldnames = list(grid_rows[0].keys())
            writer = csv.DictWriter(gf, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(grid_rows)
        summary_payload = {
            "split": args.split,
            "total_queries": len(queries),
            "model_name": cached_logits.get("model_name"),
            "pool_source_spec": cached_logits.get("pool_source_spec"),
            "pool_hash": cached_logits.get("pool_hash"),
            "selection_rule": {
                "primary_metric": "mrr@10",
                "tie_breakers": ["hit@5", "hit@1", "smaller_depth", "smaller_alpha"],
                "max_est_rerank_ms": args.grid_max_rerank_ms,
            },
            "selected_config": selected,
            "grid_results": sorted(
                grid_rows,
                key=lambda r: (r["mrr@10"], r["hit@5"], r["hit@1"]),
                reverse=True,
            ),
        }
        grid_json = output_dir / "fusion_grid_val_summary.json"
        with open(grid_json, "w", encoding="utf-8") as jf:
            json.dump(summary_payload, jf, ensure_ascii=False, indent=2)
        print("\n>> [VAL FUSION GRID] Top 10 cấu hình trên tập Validation:")
        for row in summary_payload["grid_results"][:10]:
            print(
                f"   depth={row['depth']:2d} | mode={row['fusion_mode']:11s} | alpha={row['alpha']:.1f} | "
                f"Hit@1={row['hit@1']:5.2f}% | Hit@5={row['hit@5']:5.2f}% | Hit@10={row['hit@10']:5.2f}% | "
                f"MRR@10={row['mrr@10']:.4f} | EstRR={row['est_rerank_median_ms']:.1f}ms"
            )
        print(
            f"\n>> [SELECTED ON VAL] depth={selected['depth']} | mode={selected['fusion_mode']} | "
            f"alpha={selected['alpha']:.1f} | MRR@10={selected['mrr@10']:.4f} -> {grid_json}"
        )
        return

    evaluator = RetrievalEvaluator(
        backend_dir=backend_dir,
        rrf_k=args.rrf_k,
        reranker_models=reranker_models,
        weight_semantic=args.weight_semantic,
        weight_bm25=args.weight_bm25,
    )
    if args.strict and (
        evaluator.backend_info.get("graph") != "neo4j"
        or evaluator.backend_info.get("vector") not in ("chroma", "qdrant")
    ):
        raise RuntimeError(
            f"Strict mode yêu cầu Neo4j và Vector Store (Chroma/Qdrant) thực: {evaluator.backend_info}"
        )
    if args.top_k < 10:
        raise ValueError("Cần --top_k >= 10 vì báo cáo có Hit@10/Recall@10")
    if not evaluator.bm25_searcher.articles or evaluator.vector_store is None:
        raise RuntimeError(
            "Không có corpus BM25 hoặc Vector Store để benchmark công bằng"
        )
    bm_ids = set(evaluator.backend_info["bm25_corpus_ids"])
    if isinstance(evaluator.vector_store, NpzVectorStore):
        vec_ids = set(evaluator.vector_store.node_ids)
        missing = bm_ids - vec_ids
        extra = vec_ids - bm_ids
        if missing or extra:
            raise RuntimeError(
                f"BM25/NPZ không cùng Article corpus: BM25-only={len(missing)} Vector-only={len(extra)}; ví dụ={list(sorted(missing))[:5]}"
            )
    else:
        collection = evaluator.vector_store.collection
        vec_ids = set()
        total = collection.count()
        for offset in range(0, total, 1000):
            page = collection.get(
                limit=min(1000, total - offset), offset=offset, include=[]
            )
            vec_ids.update(page["ids"])
        missing = bm_ids - vec_ids
        extra = vec_ids - bm_ids
        if missing or extra:
            raise RuntimeError(
                f"BM25/VectorStore không cùng Article corpus: BM25-only={len(missing)} Vector-only={len(extra)}; ví dụ={list(sorted(missing))[:5]}"
            )
    candidate_pool = None
    if args.candidate_pool_file:
        pool_path = resolve_path(args.candidate_pool_file, backend_dir)
        candidate_pool = evaluator.build_or_load_candidate_pool(
            queries=queries,
            pool_file=pool_path,
            candidate_depth=args.candidate_depth,
            warmup_steps=args.warmup_steps,
            pool_source=args.pool_source,
            weight_semantic=args.weight_semantic,
            weight_bm25=args.weight_bm25,
        )

    save_pool_logits_path = (
        resolve_path(args.save_pool_logits, backend_dir)
        if args.save_pool_logits
        else None
    )
    results = evaluator.run_benchmark(
        queries=queries,
        methods=methods,
        top_k=args.top_k,
        candidate_pool=candidate_pool,
        warmup_steps=args.warmup_steps,
        reranker_max_length=args.reranker_max_length,
        reranker_query_char_limit=args.reranker_query_char_limit,
        reranker_passage_char_limit=args.reranker_passage_char_limit,
        rerank_fusion_mode=args.rerank_fusion_mode,
        rerank_fusion_alpha=args.rerank_fusion_alpha,
        save_pool_logits_file=save_pool_logits_path,
    )

    print_comparison_table(results)

    csv_p, json_p, md_p = export_evaluation_results(
        results=results,
        validation_report=val_report,
        output_dir=output_dir,
        top_k=args.top_k,
    )

    print(f">> Xuất báo cáo chi tiết thành công:")
    print(f"   - File CSV : {csv_p}")
    print(f"   - File JSON: {json_p}")
    print(f"   - File MD  : {md_p}")


if __name__ == "__main__":
    main()
