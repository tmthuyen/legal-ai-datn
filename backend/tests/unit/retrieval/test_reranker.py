"""Unit tests cho CrossEncoderReranker và tích hợp Reranker vào HybridSearcher."""

from types import SimpleNamespace

import torch

from src.retrieval.hybrid import HybridSearcher
from src.retrieval.reranker import CrossEncoderReranker


class _DummyInputs(dict):
    def to(self, device):
        return self


class _FakeTokenizer:
    def __init__(self):
        self.calls = []

    def __call__(
        self, batch, padding=True, truncation=True, max_length=None, return_tensors=None
    ):
        self.calls.append((batch, max_length))
        return _DummyInputs({"pair_texts": batch})


class _FakeRerankModel:
    def __init__(self, target_keyword: str):
        self.target_keyword = target_keyword

    def to(self, device):
        return self

    def eval(self):
        return self

    def __call__(self, **kwargs):
        pair_texts = kwargs["pair_texts"]
        logits = [
            3.5 if self.target_keyword in doc.lower() else -2.0 for _, doc in pair_texts
        ]
        return SimpleNamespace(logits=torch.tensor(logits, dtype=torch.float32))


def test_cross_encoder_reranker_reorders_by_relevance():
    tokenizer = _FakeTokenizer()
    model = _FakeRerankModel(target_keyword="bồi thường")
    reranker = CrossEncoderReranker(
        model_name="AITeamVN/Vietnamese_Reranker",
        device="cpu",
        batch_size=2,
        max_length=1024,
        tokenizer=tokenizer,
        model=model,
    )

    candidates = [
        {
            "node_id": "BLDS_2015_D20",
            "title": "Người thành niên",
            "full_text": "Người thành niên là người từ đủ mười tám tuổi trở lên.",
            "rank": 1,
            "score": 0.9,
            "retrieval_source": "hybrid[qdrant_dense+bm25]",
        },
        {
            "node_id": "BLDS_2015_D584",
            "title": "Căn cứ phát sinh trách nhiệm bồi thường thiệt hại",
            "full_text": "Người nào có hành vi xâm phạm tài sản gây thiệt hại thì phải bồi thường.",
            "rank": 2,
            "score": 0.5,
            "retrieval_source": "hybrid[qdrant_dense+bm25]",
        },
    ]

    reranked = reranker.rerank(
        query="khi nào phải bồi thường thiệt hại",
        candidates=candidates,
        top_k=2,
    )

    assert len(reranked) == 2
    assert reranked[0]["node_id"] == "BLDS_2015_D584"
    assert reranked[0]["rank"] == 1
    assert reranked[0]["pre_rerank_rank"] == 2
    assert reranked[0]["score"] > reranked[1]["score"] > 0.0
    assert reranked[0]["retrieval_source"].endswith("+rerank")
    assert tokenizer.calls[0][1] == 1024


def test_hybrid_searcher_applies_reranker_on_stage1_candidates():
    class _FakeSemantic:
        embedder = SimpleNamespace(model_name="fake-embedder")

        def search(self, query, top_k=10, document_filter=None):
            return {
                "related_nodes": [
                    {
                        "node_id": "D1",
                        "title": "Điều 1",
                        "full_text": "Nội dung chung chung",
                        "document_id": "DOC_1",
                        "rank": 1,
                        "score": 0.95,
                        "retrieval_source": "vector",
                    },
                    {
                        "node_id": "D2",
                        "title": "Điều 2",
                        "full_text": "Quy định chi tiết về đặt cọc phạt cọc",
                        "document_id": "DOC_2",
                        "rank": 2,
                        "score": 0.70,
                        "retrieval_source": "vector",
                    },
                ],
                "related_documents": [
                    {"node_id": "DOC_1", "document_id": "DOC_1", "title": "Văn bản 1"},
                    {"node_id": "DOC_2", "document_id": "DOC_2", "title": "Văn bản 2"},
                ],
            }

    class _FakeBM25:
        document_map = {}

        def search(self, query, top_k=10, document_filter=None):
            return {"related_nodes": [], "related_documents": []}

    reranker = CrossEncoderReranker(
        model_name="AITeamVN/Vietnamese_Reranker",
        device="cpu",
        tokenizer=_FakeTokenizer(),
        model=_FakeRerankModel(target_keyword="đặt cọc"),
    )
    hybrid = HybridSearcher(
        semantic_searcher=_FakeSemantic(),
        bm25_searcher=_FakeBM25(),
        reranker=reranker,
    )

    res = hybrid.search(query="mất tiền đặt cọc", top_k=1)
    assert res["total_found"] == 1
    assert res["related_nodes"][0]["node_id"] == "D2"
    assert "Rerank" in res["fusion_method"]
    assert res["related_documents"][0]["node_id"] == "DOC_2"
