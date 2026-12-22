"""Benchmark chính thức & khảo sát luồng truy xuất mới (`post_flat`) trên local (Neo4j) và GPU Colab (`--offline-kg`).

Hỗ trợ:
- Chạy đồng thời các tập dữ liệu chuẩn & LLM sinh qua `--datasets`:
  `zalo`, `qa_val`, `qa_test`, `qa_all`, `gptluna_v2`, `gptluna_v3`, `geminiflashlite_v3`.
- So sánh Stage 1 cũ (`stage1_hybrid_pool`, `stage1_hybrid_rerank`) với lưới `post_flat` (`k = 2, 5, 8`, ...).
- Đo đầy đủ thời gian từng chặng (`stage1_search_ms`, `graph_flat_ms`, `rerank_ms`, `total_ms` Med/P95)
  và tài nguyên (`avg_candidates`, `avg_rerank_passage_chars`, `avg_output_chars`, GPU peak VRAM, RAM RSS).
- Hỗ trợ `--no-cache` và `--warm-up 3` để đo Latency & tài nguyên thực tế không qua cache.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import random
import statistics
import sys
import time
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import torch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from src.api.api_schemas import ConfigData
from src.common.setting_config import get_settings
from src.eval.dataset_eval import EvalQuery, EvaluationDatasetLoader
from src.eval.metrics_eval import aggregate_query_metrics, evaluate_single_query
from src.eval.runner_eval import StandaloneGraphHydrator, stratified_split_queries
from src.graph.embedder import NodeEmbedder
from src.graph.graph_repository import BaseGraphRepository, LegalGraphRepository
from src.graph.graph_service import LegalGraphService
from src.graph.neo4j_client import Neo4jClient
from src.retrieval.graph_traverse import GraphTraverse
from src.retrieval.hybrid import BM25Searcher, HybridSearcher
from src.retrieval.legal_query_extractor import LegalQueryExtractor
from src.retrieval.reranker import CrossEncoderReranker, _format_candidate_passage
from src.retrieval.retrieval_service import RetrievalService
from src.retrieval.retrieval_util import RetrievalUtil
from src.retrieval.semantic import SemanticSearcher
from src.vector.qdrant_store import QdrantVectorStore

_STRUCTURAL_LABELS = frozenset({"Document", "Part", "Chapter", "Section", "SubSection"})

_DATASET_FILES = {
    "zalo": "zalo_blds_scope.json",
    "qa_val": "qa_civil_family_scope.json",
    "qa_test": "qa_civil_family_scope.json",
    "qa_all": "qa_civil_family_scope.json",
    "gptluna_v2": "scenario_gptluna_v2_scope.json",
    "gptluna_v3": "scenario_gptluna_v3_scope.json",
    "geminiflashlite_v3": "scenario_geminiflashlite_v3_scope.json",
}


def _sync_cuda_if_needed(device: str) -> None:
    if device.startswith("cuda") and torch.cuda.is_available():
        torch.cuda.synchronize()


def _reset_cuda_peak_if_needed(device: str) -> None:
    if device.startswith("cuda") and torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()


def _get_cuda_peak_mb(device: str) -> float | None:
    if device.startswith("cuda") and torch.cuda.is_available():
        return round(torch.cuda.max_memory_allocated() / (1024.0 * 1024.0), 2)
    return None


def _get_process_rss_mb() -> float | None:
    """Đo RAM RSS hiện tại của tiến trình (MB) không phụ thuộc gói ngoài."""
    try:
        status_path = Path("/proc/self/status")
        if status_path.exists():
            for line in status_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    return round(kb / 1024.0, 2)
    except Exception:
        pass
    if platform.system().lower() == "windows":
        try:
            import ctypes
            from ctypes import wintypes

            class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = _PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            k32 = ctypes.WinDLL("kernel32")
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            handle = k32.GetCurrentProcess()
            psapi = ctypes.WinDLL("psapi")
            psapi.GetProcessMemoryInfo.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(_PROCESS_MEMORY_COUNTERS),
                wintypes.DWORD,
            ]
            if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return round(counters.WorkingSetSize / (1024.0 * 1024.0), 2)
        except Exception:
            pass
    return None


def _summarize_distribution(values: list[float]) -> dict[str, float]:
    if not values:
        return {"mean": 0.0, "median": 0.0, "p95": 0.0, "max": 0.0}
    ordered = sorted(float(v) for v in values)
    n = len(ordered)
    pos = 0.95 * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    p95 = ordered[lo] + (pos - lo) * (ordered[hi] - ordered[lo])
    return {
        "mean": round(sum(ordered) / n, 2),
        "median": round(statistics.median(ordered), 2),
        "p95": round(p95, 2),
        "max": round(ordered[-1], 2),
    }


class OfflineGraphRepository:
    """Repository đọc Knowledge Graph trực tiếp từ `nodes.json` + `relations.json` (dùng cho Colab)."""

    def __init__(self, nodes_path: Path, relations_path: Path) -> None:
        raw_nodes = json.loads(nodes_path.read_text(encoding="utf-8"))
        raw_rels = json.loads(relations_path.read_text(encoding="utf-8"))

        self.raw_node_map: dict[str, dict[str, Any]] = {}
        self.nodes: dict[str, dict[str, Any]] = {}
        self.contains_parent: dict[str, str] = {}
        self.contains_children: dict[str, list[str]] = defaultdict(list)
        self.outgoing_rels: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.incoming_rels: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for item in raw_nodes:
            nid = item.get("node_id")
            if not nid:
                continue
            label = str(item.get("label") or item.get("type") or "LegalNode")
            full_text = str(item.get("full_text") or item.get("text") or "")
            norm = dict(item)
            norm["label"] = label
            norm["labels"] = (
                list(item["labels"])
                if isinstance(item.get("labels"), list) and item["labels"]
                else (["LegalNode", label] if label != "LegalNode" else ["LegalNode"])
            )
            norm["full_text"] = full_text
            if "text" not in norm or norm["text"] is None:
                norm["text"] = full_text
            BaseGraphRepository._remove_exclude_properties(norm)
            self.nodes[nid] = norm
            self.raw_node_map[nid] = norm
            pid = item.get("parent_id")
            if pid:
                self.contains_parent[nid] = pid

        seen_contains: set[tuple[str, str]] = set()
        for rel in raw_rels:
            src = rel.get("source_id") or rel.get("from_node_id")
            tgt = rel.get("target_id") or rel.get("to_node_id")
            rtype = rel.get("type") or rel.get("relationship_type")
            if not src or not tgt or not rtype:
                continue
            if rtype == "CONTAINS":
                self.contains_parent[tgt] = src
                if (src, tgt) not in seen_contains:
                    seen_contains.add((src, tgt))
                    self.contains_children[src].append(tgt)
            else:
                props = {
                    k: v
                    for k, v in rel.items()
                    if k
                    not in {
                        "source_id",
                        "target_id",
                        "from_node_id",
                        "to_node_id",
                        "type",
                        "relationship_type",
                    }
                }
                entry = {
                    "source_id": src,
                    "target_id": tgt,
                    "relation_type": rtype,
                    "properties": props,
                }
                self.outgoing_rels[src].append(entry)
                self.incoming_rels[tgt].append(entry)

        for nid, pid in self.contains_parent.items():
            if (pid, nid) not in seen_contains and pid in self.nodes:
                seen_contains.add((pid, nid))
                self.contains_children[pid].append(nid)

    def find_node_by_id(self, node_id: str) -> Optional[dict[str, Any]]:
        node = self.nodes.get(node_id)
        return dict(node) if node else None

    def find_document_by_id(self, document_id: str) -> Optional[dict[str, Any]]:
        node = self.nodes.get(document_id)
        if node and "Document" in node.get("labels", []):
            return dict(node)
        return None

    def get_ancestors(self, node_id: str) -> list[dict[str, Any]]:
        if node_id not in self.nodes:
            return []
        chain: list[dict[str, Any]] = []
        visited: set[str] = set()
        curr: Optional[str] = node_id
        for _ in range(8):
            if not curr or curr in visited or curr not in self.nodes:
                break
            visited.add(curr)
            node = self.nodes[curr]
            chain.append(dict(node))
            if "Document" in node.get("labels", []):
                break
            curr = self.contains_parent.get(curr) or node.get("parent_id")
        chain.reverse()
        if not chain or "Document" not in chain[0].get("labels", []):
            return []
        return chain

    def get_children(self, node_id: str) -> list[dict[str, Any]]:
        children = [
            dict(self.nodes[cid])
            for cid in self.contains_children.get(node_id, [])
            if cid in self.nodes
        ]
        children.sort(
            key=lambda x: (str(x.get("number") or ""), str(x.get("node_id") or ""))
        )
        return children

    def get_descendants(
        self,
        node_id: str,
        max_depth: int = 5,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        if node_id not in self.nodes:
            return []
        queue: deque[tuple[str, int]] = deque([(node_id, 0)])
        seen: set[str] = {node_id}
        results: list[dict[str, Any]] = []
        while queue:
            curr_id, depth = queue.popleft()
            if depth >= max_depth:
                continue
            for cid in self.contains_children.get(curr_id, []):
                if cid in seen or cid not in self.nodes:
                    continue
                seen.add(cid)
                next_depth = depth + 1
                item = dict(self.nodes[cid])
                item["depth"] = next_depth
                results.append(item)
                queue.append((cid, next_depth))
        results.sort(
            key=lambda x: (
                int(x.get("depth") or 1),
                str(x.get("number") or ""),
                str(x.get("node_id") or ""),
            )
        )
        return results[:limit]

    def _collect_subtree_for_rels(self, root_id: str) -> list[tuple[str, int]]:
        root = self.nodes.get(root_id)
        if not root:
            return []
        root_labels = set(root.get("labels", []))
        if root_labels & _STRUCTURAL_LABELS:
            return [(root_id, 0)]
        out: list[tuple[str, int]] = [(root_id, 0)]
        seen = {root_id}
        queue: deque[tuple[str, int]] = deque([(root_id, 0)])
        while queue:
            curr, depth = queue.popleft()
            if depth >= 3:
                continue
            for cid in self.contains_children.get(curr, []):
                if cid in seen or cid not in self.nodes:
                    continue
                seen.add(cid)
                out.append((cid, depth + 1))
                queue.append((cid, depth + 1))
        return out

    def get_outgoing_relationships(
        self,
        node_id: str,
        relation_types: Optional[list[str]] = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        subtree = self._collect_subtree_for_rels(node_id)
        subtree_ids = {nid for nid, _ in subtree}
        allowed = set(relation_types) if relation_types else None
        results: list[dict[str, Any]] = []
        for nid, _ in subtree:
            for edge in self.outgoing_rels.get(nid, []):
                rtype = edge["relation_type"]
                tgt_id = edge["target_id"]
                if allowed is not None and rtype not in allowed:
                    continue
                if tgt_id in subtree_ids or tgt_id not in self.nodes:
                    continue
                results.append(
                    {
                        "relation_type": rtype,
                        "properties": dict(edge["properties"]),
                        "target_node": dict(self.nodes[tgt_id]),
                        "direction": "OUTGOING",
                    }
                )
                if len(results) >= limit:
                    return results
        return results

    def get_incoming_relationships(
        self,
        node_id: str,
        relation_types: Optional[list[str]] = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        subtree = self._collect_subtree_for_rels(node_id)
        subtree_ids = {nid for nid, _ in subtree}
        allowed = set(relation_types) if relation_types else None
        results: list[dict[str, Any]] = []
        for nid, _ in subtree:
            for edge in self.incoming_rels.get(nid, []):
                rtype = edge["relation_type"]
                src_id = edge["source_id"]
                if allowed is not None and rtype not in allowed:
                    continue
                if src_id in subtree_ids or src_id not in self.nodes:
                    continue
                results.append(
                    {
                        "relation_type": rtype,
                        "properties": dict(edge["properties"]),
                        "source_node": dict(self.nodes[src_id]),
                        "direction": "INCOMING",
                    }
                )
                if len(results) >= limit:
                    return results
        return results

    def get_all_node_relationships(
        self,
        node_id: str,
        relation_types: Optional[list[str]] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        half = max(1, limit // 2)
        return self.get_outgoing_relationships(
            node_id, relation_types, limit=half
        ) + self.get_incoming_relationships(node_id, relation_types, limit=half)

    def get_related_legal_nodes(
        self,
        node_id: str,
        hops: int = 1,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        if node_id not in self.nodes:
            return []
        results: list[dict[str, Any]] = []
        seen_targets: set[str] = {node_id}
        for edge in self.outgoing_rels.get(node_id, []) + self.incoming_rels.get(
            node_id, []
        ):
            other_id = (
                edge["target_id"] if edge["source_id"] == node_id else edge["source_id"]
            )
            if other_id in seen_targets or other_id not in self.nodes:
                continue
            seen_targets.add(other_id)
            results.append(
                {
                    "related_node": dict(self.nodes[other_id]),
                    "relation_type": edge["relation_type"],
                    "properties": dict(edge["properties"]),
                    "hop_distance": 1,
                }
            )
            if len(results) >= limit:
                break
        return results


def extract_unique_article_ids(items: list[dict[str, Any]]) -> list[str]:
    """Quy đổi danh sách Khoản/Điểm/Điều sang danh sách mã Điều không trùng lặp."""
    seen: set[str] = set()
    article_ids: list[str] = []
    for item in items:
        art_id = str(
            item.get("source_article_id")
            or RetrievalUtil._extract_article_id(item.get("node_id"))
            or ""
        ).strip()
        if art_id and art_id not in seen:
            seen.add(art_id)
            article_ids.append(art_id)
    return article_ids


class CachedRerankerProxy:
    """Bọc `score_pairs` trên `CrossEncoderReranker`; hỗ trợ bật/tắt cache theo cờ."""

    def __init__(self, inner: CrossEncoderReranker, enable_cache: bool = True) -> None:
        self._inner = inner
        self.enable_cache = enable_cache
        self._pair_cache: dict[tuple[str, str, int], float] = {}
        self.uncached_pairs_scored = 0
        self.cached_pairs_reused = 0
        self._orig_score_pairs = inner.score_pairs
        inner.score_pairs = self.score_pairs  # type: ignore[method-assign]

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def reset_counters(self) -> None:
        self.uncached_pairs_scored = 0
        self.cached_pairs_reused = 0

    def score_pairs(
        self,
        pairs: list[tuple[str, str]],
        batch_size: int | None = None,
        max_length: int | None = None,
    ) -> list[float]:
        if not pairs:
            return []
        if not self.enable_cache:
            scored = self._orig_score_pairs(
                pairs,
                batch_size=batch_size,
                max_length=max_length,
            )
            self.uncached_pairs_scored += len(pairs)
            return [float(v) for v in scored]

        eff_max_len = int(max_length or getattr(self._inner, "max_length", 2304))
        logits = [0.0] * len(pairs)
        missing_idx: list[int] = []
        missing_pairs: list[tuple[str, str]] = []
        for idx, pair in enumerate(pairs):
            key = (str(pair[0]), str(pair[1]), eff_max_len)
            if key in self._pair_cache:
                logits[idx] = self._pair_cache[key]
                self.cached_pairs_reused += 1
            else:
                missing_idx.append(idx)
                missing_pairs.append(pair)
        if missing_pairs:
            scored = self._orig_score_pairs(
                missing_pairs,
                batch_size=batch_size,
                max_length=max_length,
            )
            self.uncached_pairs_scored += len(missing_pairs)
            for idx, pair, val in zip(missing_idx, missing_pairs, scored):
                fval = float(val)
                self._pair_cache[(str(pair[0]), str(pair[1]), eff_max_len)] = fval
                logits[idx] = fval
        return logits

    def rerank(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        return self._inner.rerank(*args, **kwargs)


def _auto_batch_size(device: str, batch_size_override: int) -> int:
    if batch_size_override > 0:
        return batch_size_override
    if device.startswith("cuda") and torch.cuda.is_available():
        vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024**3)
        return 32 if vram_gb >= 20 else 16
    return 8


def build_runtime(
    offline_kg: bool = False,
    local_qdrant: bool = False,
    backend_override: str | None = None,
    device_override: str | None = None,
    batch_size_override: int = 0,
    max_length: int = 2304,
    enable_cache: bool = True,
) -> tuple[
    Any,
    QdrantVectorStore,
    HybridSearcher,
    RetrievalService,
    CachedRerankerProxy,
    ConfigData,
    dict[str, Any],
]:
    """Khởi tạo các service truy xuất + metadata phần cứng/tài nguyên."""
    settings = get_settings()
    cfg = ConfigData()
    if backend_override:
        cfg.reranker_backend = backend_override
    cfg.reranker_max_length = max_length

    device = device_override or ("cuda" if torch.cuda.is_available() else "cpu")
    cfg.reranker_batch_size = _auto_batch_size(device, batch_size_override)

    rss_before_load = _get_process_rss_mb()

    neo4j_client: Any = None
    if offline_kg:
        nodes_path = BACKEND_DIR / "data" / "processed" / "nodes.json"
        relations_path = BACKEND_DIR / "data" / "processed" / "relations.json"
        offline_repo = OfflineGraphRepository(nodes_path, relations_path)
        graph_svc = LegalGraphService(repository=offline_repo)  # type: ignore[arg-type]
        semantic_client: Any = StandaloneGraphHydrator(offline_repo.raw_node_map)
        bm25_client: Any = None
        print(
            f"[KG] Offline KG loaded: {len(offline_repo.nodes)} nodes from {nodes_path.name}",
            flush=True,
        )
    else:
        neo4j_client = Neo4jClient(
            uri=settings.neo4j_uri,
            username=settings.neo4j_username,
            password=settings.neo4j_password,
            database=settings.neo4j_database,
        )
        graph_repo = LegalGraphRepository(db=neo4j_client)
        graph_svc = LegalGraphService(repository=graph_repo)
        semantic_client = neo4j_client
        bm25_client = neo4j_client

    embedder = NodeEmbedder(
        model_name=settings.embedding_model_name,
        device=device,
        batch_size=settings.embedding_batch_size,
    )
    embedder.load_model()

    meta_file = settings.qdrant_path / f"{settings.qdrant_collection}_meta.json"
    if local_qdrant or offline_kg or not settings.qdrant_url:
        qdrant_loc: Any = settings.qdrant_path
        if settings.qdrant_url and not local_qdrant and offline_kg:
            try:
                import urllib.request

                urllib.request.urlopen(
                    f"{settings.qdrant_url}/collections", timeout=1.5
                )
                qdrant_loc = settings.qdrant_url
            except Exception:
                qdrant_loc = settings.qdrant_path
    else:
        qdrant_loc = settings.qdrant_url

    print(
        f"[Qdrant] location={qdrant_loc} | collection={settings.qdrant_collection} | "
        f"device={device} | batch_size={cfg.reranker_batch_size} | cache={enable_cache}",
        flush=True,
    )
    vector_store = QdrantVectorStore(
        qdrant_loc,
        settings.qdrant_collection,
        embedder.model_name,
        embedder.dimension,
        create=False,
        meta_path=meta_file,
    )
    semantic_svc = SemanticSearcher(
        neo4j_client=semantic_client, embedder=embedder, vector_store=vector_store
    )
    bm25_svc = BM25Searcher(neo4j_client=bm25_client, vector_store=vector_store)

    reranker_raw = CrossEncoderReranker(
        model_name=cfg.reranker_model_name,
        device=cfg.reranker_device or device,
        batch_size=cfg.reranker_batch_size,
        max_length=cfg.reranker_max_length,
        query_char_limit=cfg.reranker_query_char_limit,
        passage_char_limit=cfg.reranker_passage_char_limit,
        fusion_mode=cfg.reranker_fusion_mode,
        fusion_alpha=cfg.reranker_fusion_alpha,
        backend=cfg.reranker_backend,
        api_space=cfg.reranker_api_space,
        api_name=cfg.reranker_api_name,
    )
    reranker_raw.load_model()
    reranker_proxy = CachedRerankerProxy(reranker_raw, enable_cache=enable_cache)

    hybrid_svc = HybridSearcher(
        semantic_searcher=semantic_svc,
        bm25_searcher=bm25_svc,
        default_rrf_k=cfg.hybrid_rrf_k,
        weight_semantic=cfg.hybrid_weight_semantic,
        weight_bm25=cfg.hybrid_weight_bm25,
        reranker=reranker_proxy,
    )
    retrieval_svc = RetrievalService(
        legal_graph_service=graph_svc,
        legal_query_extractor=LegalQueryExtractor(None),
        semantic_service=semantic_svc,
        hybrid_service=hybrid_svc,
        graph_traverse=GraphTraverse(graph_svc),
    )
    retrieval_svc._post_flat_rerankers[
        (
            str(cfg.reranker_backend),
            str(cfg.reranker_api_space or ""),
            str(cfg.reranker_model_name),
            str(cfg.reranker_device or device),
        )
    ] = reranker_proxy

    use_cuda = device.startswith("cuda") and torch.cuda.is_available()
    hw_info = {
        "kg_backend": "offline_json" if offline_kg else "neo4j",
        "device": device,
        "gpu_name": torch.cuda.get_device_name(0) if use_cuda else None,
        "gpu_total_vram_gb": (
            round(torch.cuda.get_device_properties(0).total_memory / (1024**3), 2)
            if use_cuda
            else None
        ),
        "reranker_dtype": getattr(reranker_raw, "dtype_label", None),
        "cpu_count": os.cpu_count(),
        "torch_version": torch.__version__,
        "python_version": platform.python_version(),
        "rss_before_load_mb": rss_before_load,
        "rss_after_load_mb": _get_process_rss_mb(),
        "cuda_allocated_after_load_mb": (
            round(torch.cuda.memory_allocated() / (1024.0 * 1024.0), 2)
            if use_cuda
            else None
        ),
    }
    return (
        neo4j_client,
        vector_store,
        hybrid_svc,
        retrieval_svc,
        reranker_proxy,
        cfg,
        hw_info,
    )


def warmup_runtime(
    hybrid_svc: HybridSearcher,
    retrieval_svc: RetrievalService,
    reranker_proxy: CachedRerankerProxy,
    cfg: ConfigData,
    device: str,
    steps: int = 3,
) -> None:
    """Chạy warm-up cho Embedder, Qdrant, Graph và Reranker trước khi đo thời gian."""
    if steps <= 0:
        return
    sample_queries = [
        "Điều kiện kết hôn theo Luật Hôn nhân và gia đình 2014?",
        "Người chưa đủ 15 tuổi gây thiệt hại thì ai phải bồi thường?",
        "Tài sản thế chấp là tài sản vô hiệu được giải quyết như thế nào?",
    ]
    prev_cache = reranker_proxy.enable_cache
    reranker_proxy.enable_cache = False
    try:
        for i in range(steps):
            q = sample_queries[i % len(sample_queries)]
            out = hybrid_svc.search(
                query=q,
                top_k=5,
                use_reranker=False,
                rrf_k=cfg.hybrid_rrf_k,
                weight_semantic=cfg.hybrid_weight_semantic,
                weight_bm25=cfg.hybrid_weight_bm25,
            )
            seeds = out.get("results", [])[:2]
            rel, _ = retrieval_svc._graph_traverse.build_relevant_laws(seeds)
            rel = RetrievalUtil.add_descendents(relevant_laws=rel)
            cands = RetrievalUtil.prepare_post_flat_candidates(
                relevant_laws=rel,
                mode=cfg.post_flat_strategy,
                short_article_char_limit=cfg.post_flat_short_article_char_limit,
                include_legal_relations=True,
            )
            if cands:
                reranker_proxy.rerank(
                    query=q,
                    candidates=cands,
                    top_k=cfg.post_flat_top_k,
                    fusion_mode=cfg.reranker_fusion_mode,
                    fusion_alpha=cfg.reranker_fusion_alpha,
                    batch_size=cfg.reranker_batch_size,
                    max_length=cfg.reranker_max_length,
                )
        _sync_cuda_if_needed(device)
    finally:
        reranker_proxy.enable_cache = prev_cache
        reranker_proxy.reset_counters()
    print(f"[Warm-up] Hoàn tất {steps} bước warm-up trên device={device}.", flush=True)


def _compute_paired_bootstrap_ci(
    target_recs: list[dict[str, Any]],
    baseline_recs: list[dict[str, Any]],
    n_resamples: int = 10000,
    seed: int = 42,
) -> dict[str, dict[str, Any]]:
    """Tính khoảng tin cậy Bootstrap 95% ghép cặp (target - baseline) trên cùng tập câu hỏi."""
    n = min(len(target_recs), len(baseline_recs))
    if n == 0:
        return {}

    metrics = ("hit@1", "hit@5", "recall@5", "mrr@10")
    diffs_by_metric: dict[str, list[float]] = {}
    for m in metrics:
        scale = 100.0 if m != "mrr@10" else 1.0
        diffs_by_metric[m] = [
            (float(target_recs[i].get(m, 0.0)) - float(baseline_recs[i].get(m, 0.0)))
            * scale
            for i in range(n)
        ]

    rng = random.Random(seed)
    boot_means: dict[str, list[float]] = {m: [] for m in metrics}
    for _ in range(n_resamples):
        idxs = [rng.randrange(n) for _ in range(n)]
        for m in metrics:
            vals = diffs_by_metric[m]
            boot_means[m].append(sum(vals[i] for i in idxs) / n)

    out: dict[str, dict[str, Any]] = {}
    lo_idx = int(0.025 * n_resamples)
    hi_idx = min(n_resamples - 1, int(0.975 * n_resamples))
    for m in metrics:
        ordered = sorted(boot_means[m])
        obs_diff = sum(diffs_by_metric[m]) / n
        digits = 4 if m == "mrr@10" else 2
        out[m] = {
            "diff": round(obs_diff, digits),
            "ci95_low": round(ordered[lo_idx], digits),
            "ci95_high": round(ordered[hi_idx], digits),
            "significant": ordered[lo_idx] > 0.0 or ordered[hi_idx] < 0.0,
        }
    return out


def evaluate_dataset(
    dataset_name: str,
    queries: list[EvalQuery],
    hybrid_svc: HybridSearcher,
    retrieval_svc: RetrievalService,
    reranker_proxy: CachedRerankerProxy,
    cfg: ConfigData,
    device: str,
    seed_ks: tuple[int, ...] = (2, 5, 8),
    budgets: tuple[tuple[int, int], ...] = ((6, 4500),),
    alphas: tuple[float, ...] = (0.4,),
    per_article_caps: tuple[Optional[int], ...] = (None, 2),
    run_stage1_rerank: bool = True,
    include_per_query: bool = False,
) -> dict[str, Any]:
    """Chạy toàn bộ các cấu hình Stage 1 và `post_flat`, đo chi tiết chất lượng + thời gian + tài nguyên."""
    records_by_method: dict[str, list[dict[str, Any]]] = defaultdict(list)
    perf_by_method: dict[str, dict[str, list[float]]] = defaultdict(
        lambda: defaultdict(list)
    )
    peak_vram_by_method: dict[str, float] = {}
    wall_time_by_method: dict[str, float] = defaultdict(float)

    total = len(queries)
    max_seed_pool = max(max(seed_ks), cfg.reranker_min_candidates, 30)

    for idx, q in enumerate(queries, start=1):
        _sync_cuda_if_needed(device)
        t_s1 = time.perf_counter()
        s1_out = hybrid_svc.search(
            query=q.question,
            top_k=max_seed_pool,
            use_reranker=False,
            rrf_k=cfg.hybrid_rrf_k,
            weight_semantic=cfg.hybrid_weight_semantic,
            weight_bm25=cfg.hybrid_weight_bm25,
        )
        _sync_cuda_if_needed(device)
        s1_ms = (time.perf_counter() - t_s1) * 1000.0
        pool30 = s1_out.get("results", [])[:30]

        # 1) Stage 1 Hybrid Pool (không rerank)
        pool10 = pool30[:10]
        pool_ids = extract_unique_article_ids(pool10)
        pool_chars = sum(
            len(str(x.get("full_text") or x.get("content") or x.get("text") or ""))
            for x in pool10
        )
        records_by_method["stage1_hybrid_pool"].append(
            evaluate_single_query(
                q.query_id,
                q.question,
                q.hop_type,
                pool_ids,
                q.ground_truth_node_ids,
                s1_ms,
            )
        )
        perf_by_method["stage1_hybrid_pool"]["stage1_search_ms"].append(s1_ms)
        perf_by_method["stage1_hybrid_pool"]["graph_flat_ms"].append(0.0)
        perf_by_method["stage1_hybrid_pool"]["rerank_ms"].append(0.0)
        perf_by_method["stage1_hybrid_pool"]["total_ms"].append(s1_ms)
        perf_by_method["stage1_hybrid_pool"]["cand_count"].append(0.0)
        perf_by_method["stage1_hybrid_pool"]["rerank_passage_chars"].append(0.0)
        perf_by_method["stage1_hybrid_pool"]["out_items"].append(float(len(pool10)))
        perf_by_method["stage1_hybrid_pool"]["out_unique_articles"].append(
            float(len(pool_ids))
        )
        perf_by_method["stage1_hybrid_pool"]["out_chars"].append(float(pool_chars))
        wall_time_by_method["stage1_hybrid_pool"] += s1_ms / 1000.0

        # 2) Stage 1 cũ (Hybrid 70/30 depth=30 -> Rerank minmax alpha=0.4)
        if run_stage1_rerank:
            s1_passage_chars = sum(len(_format_candidate_passage(c)) for c in pool30)
            _reset_cuda_peak_if_needed(device)
            _sync_cuda_if_needed(device)
            t_s1_rr = time.perf_counter()
            s1_reranked = reranker_proxy.rerank(
                query=q.question,
                candidates=pool30,
                top_k=10,
                fusion_mode=cfg.reranker_fusion_mode,
                fusion_alpha=cfg.reranker_fusion_alpha,
                batch_size=cfg.reranker_batch_size,
                max_length=cfg.reranker_max_length,
            )
            _sync_cuda_if_needed(device)
            s1_rr_only_ms = (time.perf_counter() - t_s1_rr) * 1000.0
            peak_mb = _get_cuda_peak_mb(device)
            if peak_mb is not None:
                peak_vram_by_method["stage1_hybrid_rerank"] = max(
                    peak_vram_by_method.get("stage1_hybrid_rerank", 0.0), peak_mb
                )

            s1_total_ms = s1_ms + s1_rr_only_ms
            s1_rr_ids = extract_unique_article_ids(s1_reranked)
            s1_out_chars = sum(
                len(str(x.get("full_text") or x.get("content") or x.get("text") or ""))
                for x in s1_reranked
            )
            records_by_method["stage1_hybrid_rerank"].append(
                evaluate_single_query(
                    q.query_id,
                    q.question,
                    q.hop_type,
                    s1_rr_ids,
                    q.ground_truth_node_ids,
                    s1_total_ms,
                )
            )
            perf_by_method["stage1_hybrid_rerank"]["stage1_search_ms"].append(s1_ms)
            perf_by_method["stage1_hybrid_rerank"]["graph_flat_ms"].append(0.0)
            perf_by_method["stage1_hybrid_rerank"]["rerank_ms"].append(s1_rr_only_ms)
            perf_by_method["stage1_hybrid_rerank"]["total_ms"].append(s1_total_ms)
            perf_by_method["stage1_hybrid_rerank"]["cand_count"].append(
                float(len(pool30))
            )
            perf_by_method["stage1_hybrid_rerank"]["rerank_passage_chars"].append(
                float(s1_passage_chars)
            )
            perf_by_method["stage1_hybrid_rerank"]["out_items"].append(
                float(len(s1_reranked))
            )
            perf_by_method["stage1_hybrid_rerank"]["out_unique_articles"].append(
                float(len(s1_rr_ids))
            )
            perf_by_method["stage1_hybrid_rerank"]["out_chars"].append(
                float(s1_out_chars)
            )
            wall_time_by_method["stage1_hybrid_rerank"] += s1_total_ms / 1000.0

        # 3) Luồng mới post_flat theo (seed_k, budget, alpha)
        explicit_seeds = retrieval_svc._resolve_explicit_citation_seeds(
            query_text=q.question
        )
        gt_set = set(q.ground_truth_node_ids)

        for seed_k in seed_ks:
            t_graph = time.perf_counter()
            base_seeds = pool30[:seed_k]
            if explicit_seeds:
                exp_ids = {s.get("node_id") for s in explicit_seeds if s.get("node_id")}
                seed_nodes = list(explicit_seeds) + [
                    s for s in base_seeds if s.get("node_id") not in exp_ids
                ]
                seed_nodes = seed_nodes[: max(seed_k, len(explicit_seeds))]
            else:
                seed_nodes = base_seeds

            relevant_laws, _ = retrieval_svc._graph_traverse.build_relevant_laws(
                seed_nodes
            )
            relevant_laws = RetrievalUtil.add_descendents(relevant_laws=relevant_laws)
            candidates = RetrievalUtil.prepare_post_flat_candidates(
                relevant_laws=relevant_laws,
                mode=cfg.post_flat_strategy,
                short_article_char_limit=cfg.post_flat_short_article_char_limit,
                include_legal_relations=True,
            )
            graph_flat_ms = (time.perf_counter() - t_graph) * 1000.0

            seed_article_ids = extract_unique_article_ids(seed_nodes)
            cand_article_ids = extract_unique_article_ids(candidates)
            seed_hit = 1.0 if any(aid in gt_set for aid in seed_article_ids) else 0.0
            cand_hit = 1.0 if any(aid in gt_set for aid in cand_article_ids) else 0.0
            has_cand_rel = (
                1.0
                if any(c.get("granularity") == "relation" for c in candidates)
                else 0.0
            )
            rerank_passage_chars = sum(
                len(_format_candidate_passage(c)) for c in candidates
            )

            for pf_top_k, pf_max_chars in budgets:
                for alpha in alphas:
                    fmode = "none" if alpha == 0.0 else "minmax"
                    for art_cap in per_article_caps:
                        cap_suffix = f"_cap{art_cap}" if art_cap and art_cap > 0 else ""
                        method_key = f"pf_k{seed_k}_t{pf_top_k}_c{pf_max_chars}_a{alpha:.1f}{cap_suffix}"
                        _reset_cuda_peak_if_needed(device)
                        _sync_cuda_if_needed(device)
                        t_rr = time.perf_counter()
                        reranked_laws = RetrievalUtil.rerank_post_flat_candidates(
                            query_text=q.question,
                            candidates=candidates,
                            reranker=reranker_proxy,
                            top_k=pf_top_k,
                            max_total_chars=pf_max_chars,
                            max_items_per_article=art_cap,
                            fusion_mode=fmode,
                            fusion_alpha=alpha,
                            batch_size=cfg.reranker_batch_size,
                            max_length=cfg.reranker_max_length,
                        )
                        final_laws = RetrievalUtil.format_reranked_laws(
                            reranked_laws=reranked_laws
                        )
                        _sync_cuda_if_needed(device)
                        rerank_ms = (time.perf_counter() - t_rr) * 1000.0
                        peak_mb = _get_cuda_peak_mb(device)
                        if peak_mb is not None:
                            peak_vram_by_method[method_key] = max(
                                peak_vram_by_method.get(method_key, 0.0), peak_mb
                            )

                        total_ms = s1_ms + graph_flat_ms + rerank_ms
                        pred_article_ids = extract_unique_article_ids(final_laws)
                        total_chars = sum(
                            len(str(x.get("content") or x.get("full_text") or ""))
                            for x in final_laws
                        )
                        out_rel_count = sum(
                            1 for x in final_laws if x.get("granularity") == "relation"
                        )
                        kept_rel_flag = 1.0 if out_rel_count > 0 else 0.0

                        records_by_method[method_key].append(
                            evaluate_single_query(
                                q.query_id,
                                q.question,
                                q.hop_type,
                                pred_article_ids,
                                q.ground_truth_node_ids,
                                total_ms,
                            )
                        )
                        pm = perf_by_method[method_key]
                        pm["stage1_search_ms"].append(s1_ms)
                        pm["graph_flat_ms"].append(graph_flat_ms)
                        pm["rerank_ms"].append(rerank_ms)
                        pm["total_ms"].append(total_ms)
                        pm["seed_hit_any"].append(seed_hit)
                        pm["cand_hit_any"].append(cand_hit)
                        pm["cand_has_rel"].append(has_cand_rel)
                        pm["out_has_rel"].append(kept_rel_flag)
                        pm["out_rel_survived"].append(
                            1.0 if (has_cand_rel > 0.0 and out_rel_count > 0) else 0.0
                        )
                        pm["out_rel_items"].append(float(out_rel_count))
                        pm["cand_count"].append(float(len(candidates)))
                        pm["rerank_passage_chars"].append(float(rerank_passage_chars))
                        pm["out_items"].append(float(len(final_laws)))
                        pm["out_unique_articles"].append(float(len(pred_article_ids)))
                        pm["out_chars"].append(float(total_chars))
                        wall_time_by_method[method_key] += total_ms / 1000.0

        if idx % 20 == 0 or idx == total:
            print(
                f"[{dataset_name}] {idx}/{total} queries done | "
                f"rerank_calls={reranker_proxy.uncached_pairs_scored}, "
                f"cached={reranker_proxy.cached_pairs_reused}",
                flush=True,
            )

    rss_end_mb = _get_process_rss_mb()
    summary: dict[str, Any] = {}
    for method_key, recs in records_by_method.items():
        agg = aggregate_query_metrics(recs)
        by_hop: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for rec in recs:
            by_hop[rec["hop_type"]].append(rec)
        hop_summary = {
            hop: aggregate_query_metrics(hrecs) for hop, hrecs in sorted(by_hop.items())
        }

        pm = perf_by_method[method_key]
        n = max(len(recs), 1)
        latency_breakdown = {
            "stage1_search_ms": _summarize_distribution(pm["stage1_search_ms"]),
            "graph_flat_ms": _summarize_distribution(pm["graph_flat_ms"]),
            "rerank_ms": _summarize_distribution(pm["rerank_ms"]),
            "total_ms": _summarize_distribution(pm["total_ms"]),
            "total_wall_time_s": round(wall_time_by_method[method_key], 2),
        }
        cand_dist = _summarize_distribution(pm["cand_count"])
        pass_dist = _summarize_distribution(pm["rerank_passage_chars"])
        out_char_dist = _summarize_distribution(pm["out_chars"])
        resources: dict[str, Any] = {
            "avg_candidates": cand_dist["mean"],
            "p95_candidates": cand_dist["p95"],
            "max_candidates": cand_dist["max"],
            "avg_rerank_passage_chars": pass_dist["mean"],
            "p95_rerank_passage_chars": pass_dist["p95"],
            "avg_output_items": round(sum(pm["out_items"]) / n, 2),
            "avg_output_unique_articles": round(sum(pm["out_unique_articles"]) / n, 2),
            "avg_output_chars": out_char_dist["mean"],
            "p95_output_chars": out_char_dist["p95"],
            "peak_vram_mb": peak_vram_by_method.get(method_key),
            "rss_mb": rss_end_mb,
        }
        if pm.get("seed_hit_any"):
            resources["seed_hit_rate"] = round(sum(pm["seed_hit_any"]) / n, 4)
            resources["post_graph_cand_hit_rate"] = round(
                sum(pm["cand_hit_any"]) / n, 4
            )
        if pm.get("cand_has_rel"):
            with_rel_cnt = int(sum(pm["cand_has_rel"]))
            kept_rel_cnt = int(sum(pm["out_has_rel"]))
            survived_cnt = int(sum(pm["out_rel_survived"]))
            resources["queries_with_graph_relations"] = with_rel_cnt
            resources["graph_relation_presence_rate"] = round(with_rel_cnt / n, 4)
            resources["queries_keeping_graph_relations"] = kept_rel_cnt
            resources["graph_relation_output_rate"] = round(kept_rel_cnt / n, 4)
            resources["graph_relation_survival_rate"] = (
                round(survived_cnt / with_rel_cnt, 4) if with_rel_cnt > 0 else None
            )
            resources["avg_output_relation_items"] = round(
                sum(pm["out_rel_items"]) / n, 2
            )

        method_entry: dict[str, Any] = {
            "overall": agg,
            "by_hop": hop_summary,
            "latency_breakdown": latency_breakdown,
            "resources": resources,
        }
        if include_per_query:
            method_entry["per_query"] = [
                {
                    "query_id": r["query_id"],
                    "hop_type": r["hop_type"],
                    "predicted_ids": r["predicted_ids"],
                    "ground_truth_ids": r["ground_truth_ids"],
                    "hit@1": r["hit@1"],
                    "hit@5": r["hit@5"],
                    "recall@5": r["recall@5"],
                    "mrr@10": r["mrr@10"],
                    "latency_ms": r["latency_ms"],
                }
                for r in recs
            ]
        summary[method_key] = method_entry

    bootstrap_ci: dict[str, Any] = {}
    for m_key, m_recs in records_by_method.items():
        if not m_key.startswith("pf_"):
            continue
        if "stage1_hybrid_rerank" in records_by_method:
            bootstrap_ci[f"{m_key}__vs__stage1_hybrid_rerank"] = (
                _compute_paired_bootstrap_ci(
                    m_recs, records_by_method["stage1_hybrid_rerank"]
                )
            )
        if "_cap" in m_key:
            base_key = m_key.rsplit("_cap", 1)[0]
            if base_key in records_by_method:
                bootstrap_ci[f"{m_key}__vs__{base_key}"] = _compute_paired_bootstrap_ci(
                    m_recs, records_by_method[base_key]
                )
        for k_other in (5, 8):
            if m_key.startswith(f"pf_k{k_other}_"):
                k2_key = f"pf_k2_{m_key.split('_', 2)[2]}"
                if k2_key in records_by_method:
                    bootstrap_ci[f"{m_key}__vs__{k2_key}"] = (
                        _compute_paired_bootstrap_ci(m_recs, records_by_method[k2_key])
                    )
    if bootstrap_ci:
        summary["bootstrap_ci"] = bootstrap_ci

    return summary


def _parse_int_list(raw: str) -> tuple[int, ...]:
    return tuple(int(x.strip()) for x in raw.split(",") if x.strip())


def _parse_caps(raw: str) -> tuple[Optional[int], ...]:
    caps: list[Optional[int]] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        val = int(part)
        caps.append(val if val > 0 else None)
    return tuple(caps) if caps else (None,)


def _parse_float_list(raw: str) -> tuple[float, ...]:
    return tuple(float(x.strip()) for x in raw.split(",") if x.strip())


def _parse_budgets(raw: str) -> tuple[tuple[int, int], ...]:
    items: list[tuple[int, int]] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        k_str, c_str = part.split(":")
        items.append((int(k_str.strip()), int(c_str.strip())))
    return tuple(items)


def _load_selected_datasets(
    loader: EvaluationDatasetLoader,
    dataset_names: list[str],
    val_ratio: float,
    split_seed: int,
    limit: int,
) -> list[tuple[str, list[EvalQuery]]]:
    eval_dir = BACKEND_DIR / "data" / "eval"
    qa_cache: list[EvalQuery] | None = None
    loaded: list[tuple[str, list[EvalQuery]]] = []

    for ds in dataset_names:
        if ds not in _DATASET_FILES:
            raise ValueError(
                f"Dataset không hợp lệ: {ds!r}. Hợp lệ: {sorted(_DATASET_FILES)}"
            )
        fname = _DATASET_FILES[ds]
        if ds in ("qa_val", "qa_test", "qa_all"):
            if qa_cache is None:
                qa_cache, _ = loader.load_dataset(eval_dir / fname)
            split_mode = {"qa_val": "val", "qa_test": "test", "qa_all": "all"}[ds]
            queries = stratified_split_queries(
                qa_cache, split=split_mode, val_ratio=val_ratio, seed=split_seed
            )
            out_name = f"qa_civil_family_{split_mode}"
        else:
            queries, _ = loader.load_dataset(eval_dir / fname)
            out_name = ds if ds != "zalo" else "zalo_blds_scope"

        if limit and limit > 0:
            queries = queries[:limit]
        loaded.append((out_name, queries))
    return loaded


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Benchmark chính thức & khảo sát luồng post_flat (local/Colab)."
    )
    parser.add_argument(
        "--datasets",
        type=str,
        default="zalo,qa_val",
        help="Danh sách tập cần chạy (vd: zalo,qa_test,gptluna_v2,gptluna_v3,geminiflashlite_v3).",
    )
    parser.add_argument(
        "--limit", type=int, default=0, help="Giới hạn số câu mỗi tập để test nhanh."
    )
    parser.add_argument("--val-ratio", type=float, default=0.3)
    parser.add_argument("--split-seed", type=int, default=42)
    parser.add_argument("--skip-stage1-rerank", action="store_true")
    parser.add_argument(
        "--offline-kg",
        action="store_true",
        help="Dùng nodes.json + relations.json thay cho Neo4j (dùng cho Google Colab).",
    )
    parser.add_argument(
        "--local-qdrant",
        action="store_true",
        help="Buộc dùng Qdrant file cục bộ (data/qdrant) thay vì QDRANT_URL.",
    )
    parser.add_argument("--seed-ks", type=str, default="2,5,8")
    parser.add_argument("--post-flat-budgets", type=str, default="6:4500")
    parser.add_argument("--alphas", type=str, default="0.4")
    parser.add_argument(
        "--per-article-caps",
        type=str,
        default="0,2",
        help="Danh sách max_items_per_article thử A/B (0 = không giới hạn, 2 = tối đa 2 mảnh/Điều).",
    )
    parser.add_argument(
        "--save-per-query",
        action="store_true",
        help="Lưu thêm kết quả từng câu hỏi (per_query) vào JSON báo cáo.",
    )
    parser.add_argument("--batch-size", type=int, default=0)
    parser.add_argument("--max-length", type=int, default=2304)
    parser.add_argument("--reranker-backend", type=str, default=None)
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Tắt cache logit Cross-Encoder để đo Latency & tài nguyên thật.",
    )
    parser.add_argument(
        "--warm-up",
        type=int,
        default=3,
        help="Số bước warm-up trước khi bấm giờ (mặc định 3).",
    )
    parser.add_argument("--output", type=str, default="")
    args = parser.parse_args()

    dataset_names = [x.strip() for x in args.datasets.split(",") if x.strip()]
    seed_ks = _parse_int_list(args.seed_ks)
    budgets = _parse_budgets(args.post_flat_budgets)
    alphas = _parse_float_list(args.alphas)
    per_article_caps = _parse_caps(args.per_article_caps)

    loader = EvaluationDatasetLoader()
    loaded_datasets = _load_selected_datasets(
        loader=loader,
        dataset_names=dataset_names,
        val_ratio=args.val_ratio,
        split_seed=args.split_seed,
        limit=args.limit,
    )

    neo4j, vs, hyb, ret, proxy, cfg, hw_info = build_runtime(
        offline_kg=args.offline_kg,
        local_qdrant=args.local_qdrant,
        backend_override=args.reranker_backend,
        batch_size_override=args.batch_size,
        max_length=args.max_length,
        enable_cache=not args.no_cache,
    )
    warmup_runtime(
        hybrid_svc=hyb,
        retrieval_svc=ret,
        reranker_proxy=proxy,
        cfg=cfg,
        device=hw_info["device"],
        steps=args.warm_up,
    )

    report: dict[str, Any] = {
        "created_at": datetime.now().isoformat(),
        "offline_kg": args.offline_kg,
        "kg_backend": hw_info["kg_backend"],
        "cache_enabled": not args.no_cache,
        "warmup_steps": args.warm_up,
        "hardware": hw_info,
        "grid": {
            "seed_ks": list(seed_ks),
            "post_flat_budgets": [list(b) for b in budgets],
            "alphas": list(alphas),
            "per_article_caps": [c if c is not None else 0 for c in per_article_caps],
        },
        "config": cfg.model_dump(),
        "datasets": {},
    }
    try:
        for ds_name, ds_queries in loaded_datasets:
            report["datasets"][ds_name] = evaluate_dataset(
                ds_name,
                ds_queries,
                hyb,
                ret,
                proxy,
                cfg,
                device=hw_info["device"],
                seed_ks=seed_ks,
                budgets=budgets,
                alphas=alphas,
                per_article_caps=per_article_caps,
                run_stage1_rerank=not args.skip_stage1_rerank,
                include_per_query=args.save_per_query,
            )
    finally:
        if neo4j is not None:
            neo4j.close()
        vs.close()

    out_path = (
        Path(args.output)
        if args.output
        else BACKEND_DIR
        / "experiments"
        / "eval"
        / f"post_flat_official_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("\n=== HARDWARE & RUNTIME ===")
    print(json.dumps(hw_info, ensure_ascii=False, indent=2))
    print("\n=== OFFICIAL SUMMARY ===")
    for ds_name, ds_res in report["datasets"].items():
        print(f"\nDataset: {ds_name}")
        for m_name, m_data in ds_res.items():
            if m_name == "bootstrap_ci":
                continue
            ov = m_data["overall"]
            lb = m_data["latency_breakdown"]
            rs = m_data["resources"]
            mh_recalls = [
                f"{hk}:R5={hv['recall@5']:.1f}%"
                for hk, hv in m_data.get("by_hop", {}).items()
                if "MULTI" in hk
            ]
            mh_str = " ".join(mh_recalls)
            rel_surv = rs.get("graph_relation_survival_rate")
            rel_str = (
                f"rel_surv={rel_surv * 100:.1f}%(out_rel={rs.get('avg_output_relation_items', 0):.2f})"
                if rel_surv is not None
                else ""
            )
            print(
                f"  {m_name:30s} | H@1={ov['hit@1']:5.2f}% H@5={ov['hit@5']:5.2f}% "
                f"H@10={ov['hit@10']:5.2f}% R@5={ov['recall@5']:5.2f}% "
                f"MRR={ov['mrr@10']:.4f} NDCG={ov['ndcg@10']:.4f} | "
                f"Med={lb['total_ms']['median']:6.1f}ms P95={lb['total_ms']['p95']:6.1f}ms "
                f"(S1={lb['stage1_search_ms']['median']:.0f} GF={lb['graph_flat_ms']['median']:.0f} "
                f"RR={lb['rerank_ms']['median']:.0f}) wall={lb['total_wall_time_s']}s | "
                f"arts={rs['avg_output_unique_articles']} out_chars={rs['avg_output_chars']:.0f} "
                f"vram={rs['peak_vram_mb']}MB {rel_str} {mh_str}"
            )
        bci = ds_res.get("bootstrap_ci") or {}
        if bci:
            print("  [Paired Bootstrap 95% CI]")
            for pair_name, stats_map in bci.items():
                h5 = stats_map.get("hit@5", {})
                mrr = stats_map.get("mrr@10", {})
                print(
                    f"    {pair_name}: H@5={h5.get('diff'):+.2f}% "
                    f"[{h5.get('ci95_low'):+.2f}, {h5.get('ci95_high'):+.2f}] | "
                    f"MRR={mrr.get('diff'):+.4f} "
                    f"[{mrr.get('ci95_low'):+.4f}, {mrr.get('ci95_high'):+.4f}]"
                )
    print(f"\nSaved official report to: {out_path}")


if __name__ == "__main__":
    main()
