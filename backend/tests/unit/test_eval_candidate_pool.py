import json
from types import SimpleNamespace

import pytest

from src.common.setting_config import Settings
from src.eval.dataset_eval import EvalQuery
from src.eval.runner_eval import RetrievalEvaluator, stratified_split_queries
from src.retrieval.hybrid import HybridSearcher


class _FakeHybridSearcher:
    def __init__(self):
        self.calls = 0

    def search(self, query, top_k, use_reranker):
        self.calls += 1
        return {
            "related_nodes": [
                {
                    "node_id": "BLDS_2015_D1",
                    "document_id": "BLDS_2015",
                    "title": "Điều 1",
                    "text": query,
                    "full_text": query,
                    "score": 1.0,
                }
            ][:top_k]
        }


def test_locked_pool_is_rebuilt_when_question_changes(tmp_path):
    evaluator = object.__new__(RetrievalEvaluator)
    evaluator.hybrid_searcher = _FakeHybridSearcher()
    pool_file = tmp_path / "candidate-pool.json"
    first_query = EvalQuery(
        query_id="q1",
        question="Câu hỏi ban đầu",
        ground_truth_node_ids=["BLDS_2015_D1"],
    )

    first_pool = evaluator.build_or_load_candidate_pool(
        [first_query], pool_file, candidate_depth=1, warmup_steps=1
    )
    calls_after_first_build = evaluator.hybrid_searcher.calls
    changed_query = EvalQuery(
        query_id="q1",
        question="Câu hỏi đã thay đổi",
        ground_truth_node_ids=["BLDS_2015_D1"],
    )

    second_pool = evaluator.build_or_load_candidate_pool(
        [changed_query], pool_file, candidate_depth=1, warmup_steps=1
    )

    assert evaluator.hybrid_searcher.calls > calls_after_first_build
    assert first_pool["pool_hash"] != second_pool["pool_hash"]
    assert second_pool["entries"]["q1"]["question"] == "Câu hỏi đã thay đổi"


def test_locked_pool_is_rebuilt_when_saved_content_hash_is_invalid(tmp_path):
    evaluator = object.__new__(RetrievalEvaluator)
    evaluator.hybrid_searcher = _FakeHybridSearcher()
    pool_file = tmp_path / "candidate-pool.json"
    query = EvalQuery(
        query_id="q1",
        question="Câu hỏi",
        ground_truth_node_ids=["BLDS_2015_D1"],
    )
    first_pool = evaluator.build_or_load_candidate_pool(
        [query], pool_file, candidate_depth=1, warmup_steps=1
    )
    saved_data = json.loads(pool_file.read_text(encoding="utf-8"))
    saved_data["entries"]["q1"]["candidates"][0]["full_text"] = "Đã bị sửa"
    pool_file.write_text(json.dumps(saved_data, ensure_ascii=False), encoding="utf-8")
    calls_after_mutation = evaluator.hybrid_searcher.calls

    rebuilt_pool = evaluator.build_or_load_candidate_pool(
        [query], pool_file, candidate_depth=1, warmup_steps=1
    )

    assert evaluator.hybrid_searcher.calls > calls_after_mutation
    assert rebuilt_pool["pool_hash"] == first_pool["pool_hash"]


def test_controlled_benchmark_rejects_model_specific_token_truncation(monkeypatch):
    class _TruncatingReranker:
        model_name = "fixture/reranker"

        def __init__(self, model_name):
            self.model_name = model_name

        def load_model(self):
            return None

        def get_runtime_metadata(self):
            return {
                "effective_max_length": 512,
                "configured_max_length": 512,
            }

        def measure_truncation_stats(self, query_candidates):
            return {
                "truncated_pairs": 1,
                "total_pairs": 1,
                "truncated_pairs_pct": 100.0,
                "p95_tokens": 700,
                "max_tokens": 700,
            }

    monkeypatch.setattr(
        "src.eval.runner_eval.CrossEncoderReranker", _TruncatingReranker
    )
    evaluator = object.__new__(RetrievalEvaluator)
    evaluator.reranker_models = ["fixture/reranker"]
    evaluator.bm25_searcher = None
    evaluator.semantic_searcher = None
    evaluator.hybrid_searcher = None
    evaluator.rrf_k = 60
    query = EvalQuery(
        query_id="q1",
        question="Câu hỏi",
        ground_truth_node_ids=["BLDS_2015_D1"],
    )
    candidate_pool = {
        "candidate_depth": 1,
        "dataset_hash": "dataset-hash",
        "pool_hash": "pool-hash",
        "entries": {
            "q1": {
                "candidates": [
                    {
                        "node_id": "BLDS_2015_D1",
                        "title": "Điều 1",
                        "full_text": "Nội dung",
                    }
                ]
            }
        },
    }

    with pytest.raises(ValueError, match="requires zero tokenizer truncation"):
        evaluator.run_benchmark(
            [query],
            methods=["hybrid_rerank"],
            top_k=1,
            candidate_pool=candidate_pool,
        )


def test_stratified_split_queries_is_disjoint_and_deterministic():
    queries = [
        EvalQuery(
            query_id=f"s_{i}",
            question=f"Single {i}",
            ground_truth_node_ids=["D1"],
            hop_type="SINGLE_HOP",
        )
        for i in range(10)
    ] + [
        EvalQuery(
            query_id=f"m_{i}",
            question=f"Multi {i}",
            ground_truth_node_ids=["D2"],
            hop_type="MULTI_HOP",
        )
        for i in range(4)
    ]

    val_a = stratified_split_queries(queries, split="val", val_ratio=0.3, seed=42)
    test_a = stratified_split_queries(queries, split="test", val_ratio=0.3, seed=42)
    val_b = stratified_split_queries(queries, split="val", val_ratio=0.3, seed=42)

    val_ids = {q.query_id for q in val_a}
    test_ids = {q.query_id for q in test_a}
    assert val_ids == {q.query_id for q in val_b}
    assert val_ids.isdisjoint(test_ids)
    assert val_ids | test_ids == {q.query_id for q in queries}
    assert any(q.hop_type == "SINGLE_HOP" for q in val_a)
    assert any(q.hop_type == "MULTI_HOP" for q in val_a)
    assert len(val_a) == 4  # round(10*0.3)=3 + round(4*0.3)=1


def test_hybrid_searcher_applies_weights_even_when_qdrant_sparse_bm25_exists():
    class _FakeQdrantStore:
        has_sparse_bm25 = True

        def query_hybrid(self, **kwargs):
            raise AssertionError(
                "query_hybrid (50/50 RRF) must not be called when weights are unequal"
            )

    class _FakeSem:
        vector_store = _FakeQdrantStore()
        embedder = SimpleNamespace(model_name="fake-vnlegal")

        def search(self, query, top_k=10, document_filter=None):
            return {
                "related_nodes": [
                    {
                        "node_id": "D_SEM_1",
                        "document_id": "BLDS",
                        "rank": 1,
                        "score": 0.9,
                    },
                    {
                        "node_id": "D_BM_1",
                        "document_id": "BLDS",
                        "rank": 2,
                        "score": 0.8,
                    },
                ],
                "related_documents": [],
            }

    class _FakeBM:
        document_map = {}

        def search(self, query, top_k=10, document_filter=None):
            return {
                "related_nodes": [
                    {
                        "node_id": "D_BM_1",
                        "document_id": "BLDS",
                        "rank": 1,
                        "score": 50.0,
                    },
                    {
                        "node_id": "D_SEM_1",
                        "document_id": "BLDS",
                        "rank": 2,
                        "score": 40.0,
                    },
                ],
                "related_documents": [],
            }

    searcher = HybridSearcher(
        semantic_searcher=_FakeSem(),
        bm25_searcher=_FakeBM(),
        weight_semantic=0.8,
        weight_bm25=0.2,
    )
    res = searcher.search(query="test weighted rrf", top_k=2, use_reranker=False)
    assert res["related_nodes"][0]["node_id"] == "D_SEM_1"
    assert res["fusion_method"].startswith("WeightedRRF")


def test_locked_pool_rebuilds_when_pool_source_changes(tmp_path):
    class _FakeSemanticSearcher:
        def __init__(self):
            self.calls = 0

        def search(self, query, top_k):
            self.calls += 1
            return {
                "related_nodes": [
                    {
                        "node_id": "BLDS_2015_D2",
                        "document_id": "BLDS_2015",
                        "title": "Điều 2",
                        "text": query,
                        "full_text": query,
                        "score": 0.99,
                    }
                ][:top_k]
            }

    evaluator = object.__new__(RetrievalEvaluator)
    evaluator.hybrid_searcher = _FakeHybridSearcher()
    evaluator.semantic_searcher = _FakeSemanticSearcher()
    pool_file = tmp_path / "pool.json"
    query = EvalQuery(
        query_id="q1",
        question="Câu hỏi",
        ground_truth_node_ids=["BLDS_2015_D2"],
    )

    hybrid_pool = evaluator.build_or_load_candidate_pool(
        [query], pool_file, candidate_depth=1, warmup_steps=1, pool_source="hybrid"
    )
    sem_pool = evaluator.build_or_load_candidate_pool(
        [query], pool_file, candidate_depth=1, warmup_steps=1, pool_source="semantic"
    )

    assert evaluator.semantic_searcher.calls >= 2
    assert hybrid_pool["pool_source_spec"] == "hybrid"
    assert sem_pool["pool_source_spec"] == "semantic"
    assert sem_pool["entries"]["q1"]["candidates"][0]["node_id"] == "BLDS_2015_D2"


def test_settings_default_hybrid_weights_match_v12_selection():
    settings = Settings(_env_file=None)
    assert settings.hybrid_rrf_k == 60
    assert settings.hybrid_weight_semantic == pytest.approx(0.7)
    assert settings.hybrid_weight_bm25 == pytest.approx(0.3)
