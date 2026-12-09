import json

import pytest

from src.eval.dataset_eval import EvalQuery
from src.eval.runner_eval import RetrievalEvaluator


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
