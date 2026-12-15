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
        self,
        batch,
        padding=True,
        truncation=True,
        max_length=None,
        return_tensors=None,
        **kwargs,
    ):
        self.calls.append((batch, max_length))
        input_ids = [list(range(len(q.split()) + len(d.split()))) for q, d in batch]
        return _DummyInputs({"pair_texts": batch, "input_ids": input_ids})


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


def test_cross_encoder_reranker_measures_truncation_stats():
    reranker = CrossEncoderReranker(
        model_name="kiencnt2205/vietnamese-legal-reranker-bge-base",
        device="cpu",
        max_length=6,
        tokenizer=_FakeTokenizer(),
        model=_FakeRerankModel(target_keyword="vay"),
    )
    query_cands = [
        (
            "quy định vay",
            [
                {"node_id": "D1", "title": "", "full_text": "ngắn gọn"},
                {
                    "node_id": "D2",
                    "title": "Điều 463",
                    "full_text": "hợp đồng vay tài sản có kỳ hạn dài",
                },
            ],
        )
    ]
    stats = reranker.measure_truncation_stats(query_cands)
    meta = reranker.get_runtime_metadata()
    assert stats["total_pairs"] == 2
    assert stats["truncated_pairs"] == 1
    assert stats["queries_with_truncation"] == 1
    assert meta["effective_max_length"] == 6
    assert meta["configured_max_length"] == 6


def test_cross_encoder_uses_shared_character_limits_before_tokenization():
    tokenizer = _FakeTokenizer()
    reranker = CrossEncoderReranker(
        model_name="AITeamVN/Vietnamese_Reranker",
        device="cpu",
        max_length=1024,
        query_char_limit=5,
        passage_char_limit=8,
        tokenizer=tokenizer,
        model=_FakeRerankModel(target_keyword=""),
    )

    reranker.score_pairs([("abcdefghi", "1234567890")])

    assert tokenizer.calls[0][0] == [("abcde", "12345678")]


def test_cross_encoder_normalizes_unicode_before_character_truncation():
    tokenizer = _FakeTokenizer()
    reranker = CrossEncoderReranker(
        model_name="AITeamVN/Vietnamese_Reranker",
        device="cpu",
        query_char_limit=1,
        passage_char_limit=1,
        tokenizer=tokenizer,
        model=_FakeRerankModel(target_keyword=""),
    )

    reranker.score_pairs([("e\u0301x", "a\u0301y")])

    assert tokenizer.calls[0][0] == [("é", "á")]


def test_cross_encoder_pins_tokenizer_to_loaded_model_revision(monkeypatch):
    class _RevisionModel:
        config = SimpleNamespace(
            max_position_embeddings=512,
            model_type="bert",
            _commit_hash="resolved-commit",
        )

        def to(self, device):
            return self

        def eval(self):
            return self

    tokenizer_kwargs = {}
    monkeypatch.setattr(
        "src.retrieval.reranker.AutoModelForSequenceClassification.from_pretrained",
        lambda model_name, **kwargs: _RevisionModel(),
    )

    def load_tokenizer(model_name, **kwargs):
        tokenizer_kwargs.update(kwargs)
        return _FakeTokenizer()

    monkeypatch.setattr(
        "src.retrieval.reranker.AutoTokenizer.from_pretrained", load_tokenizer
    )
    reranker = CrossEncoderReranker(
        model_name="fixture/reranker",
        device="cpu",
    )

    reranker.load_model()

    assert tokenizer_kwargs["revision"] == "resolved-commit"
    assert reranker.get_runtime_metadata()["model_revision"] == "resolved-commit"


def test_cross_encoder_reports_common_character_truncation():
    reranker = CrossEncoderReranker(
        model_name="AITeamVN/Vietnamese_Reranker",
        device="cpu",
        max_length=6,
        query_char_limit=5,
        passage_char_limit=8,
        tokenizer=_FakeTokenizer(),
        model=_FakeRerankModel(target_keyword=""),
    )

    stats = reranker.measure_truncation_stats(
        [("abcdefghi", [{"title": "", "full_text": "1234567890"}])]
    )

    assert stats["input_char_truncated_pairs"] == 1
    assert stats["query_char_truncated_pairs"] == 1
    assert stats["passage_char_truncated_pairs"] == 1
    assert stats["truncated_pairs"] == 0


def test_cross_encoder_passage_prepends_citation_without_mutating_content():
    from src.retrieval.reranker import _format_candidate_passage

    node = {
        "node_id": "LUAT_HNGD_2014_D3_K8",
        "citation": "Khoản 8 Điều 3 Chương I của Luật Hôn nhân và gia đình 2014",
        "title": "Giải thích từ ngữ",
        "content": "Giải thích từ ngữ\nKhoản 8. Tảo hôn là việc lấy vợ, lấy chồng khi chưa đủ tuổi kết hôn.",
    }
    passage = _format_candidate_passage(node)
    assert passage.startswith(
        "Khoản 8 Điều 3 Chương I của Luật Hôn nhân và gia đình 2014\n"
    )
    assert "Giải thích từ ngữ" in passage
    assert "Khoản 8. Tảo hôn" in passage
    assert node["content"].startswith("Giải thích từ ngữ\n")


def test_cross_encoder_gradio_api_preserves_input_order_and_fallbacks():
    import json

    class _FakeGradioClient:
        def predict(self, query, texts, api_name="/rerank"):
            parsed = json.loads(texts)
            # Cố ý trả results đã đảo thứ tự theo score giảm dần, còn debug.logits giữ đúng thứ tự input
            return {
                "results": [
                    {"text": parsed[1], "raw_logit": 2.5, "score": 0.92},
                    {"text": parsed[0], "raw_logit": -3.0, "score": 0.04},
                ],
                "debug": {"logits": [-3.0, 2.5]},
            }

    reranker = CrossEncoderReranker(
        backend="gradio_api",
        api_space="tmtdev/bge-reranker-v2-m3-api",
        gradio_client=_FakeGradioClient(),
    )
    candidates = [
        {
            "node_id": "N1",
            "citation": "Điều 1",
            "content": "Đoạn không liên quan",
            "rank": 1,
            "score": 0.8,
        },
        {
            "node_id": "N2",
            "citation": "Điều 2",
            "content": "Đoạn trúng quy định",
            "rank": 2,
            "score": 0.4,
        },
    ]
    ranked = reranker.rerank(query="quy định", candidates=candidates, top_k=2)
    assert ranked[0]["node_id"] == "N2"
    assert ranked[0]["pre_rerank_rank"] == 2
    assert ranked[0]["rerank_logit"] == 2.5

    class _BrokenGradioClient:
        def predict(self, **kwargs):
            raise RuntimeError("Space sleeping")

    broken = CrossEncoderReranker(
        backend="gradio_api",
        gradio_client=_BrokenGradioClient(),
    )
    fallback = broken.rerank(query="quy định", candidates=candidates, top_k=2)
    assert [x["node_id"] for x in fallback] == ["N1", "N2"]
    assert fallback[0]["retrieval_source"].endswith("+rerank_fallback")


def test_retrieval_service_separates_stage1_and_post_flat_flows():
    from src.retrieval.retrieval_service import RetrievalService

    class _FakeHybrid:
        def __init__(self):
            self.calls = []
            self.reranker = None

        def search(self, query, top_k=5, use_reranker=True, **kwargs):
            self.calls.append(
                {"query": query, "top_k": top_k, "use_reranker": use_reranker}
            )
            return {
                "results": [{"node_id": "ART_1", "score": 0.9, "rank": 1}],
                "total_found": 1,
            }

    class _FakeGraphTraverse:
        def build_relevant_laws(self, seed_nodes):
            laws = [
                {
                    "node_id": "ART_1",
                    "title": "Điều 1",
                    "citation": "Điều 1 BLDS",
                    "full_text": "Điều 1\nKhoản 1. Nội dung chi tiết.",
                    "document_id": "BLDS_2015",
                    "rank": 1,
                    "score": 0.9,
                    "labels": ["Article"],
                    "relationships": [
                        {
                            "relation_type": "CONTAINS",
                            "direction": "OUTGOING",
                            "depth": 1,
                            "related_node": {
                                "node_id": "ART_1_K1",
                                "parent_id": "ART_1",
                                "number": "1",
                                "citation": "Khoản 1 Điều 1 BLDS",
                                "text": "Khoản 1. Nội dung chi tiết.",
                                "document_id": "BLDS_2015",
                                "labels": ["Clause"],
                            },
                        }
                    ],
                }
            ]
            return laws, [{"document_id": "BLDS_2015"}]

    hybrid = _FakeHybrid()
    service = RetrievalService(
        semantic_service=hybrid,
        legal_graph_service=object(),
        legal_query_extractor=None,
        hybrid_service=hybrid,
        graph_traverse=_FakeGraphTraverse(),
    )

    out_flow1 = service.retrieve_hybrid_and_graph(query_text="nội dung", top_k=3)
    assert hybrid.calls[-1]["use_reranker"] is True
    assert out_flow1["reranked_laws"] == []
    assert len(out_flow1["relevant_laws"]) == 1

    out_flow2 = service.retrieve_hybrid_graph_and_rerank(query_text="nội dung", top_k=3)
    assert hybrid.calls[-1]["use_reranker"] is False
    assert len(out_flow2["reranked_laws"]) == 1
    assert out_flow2["reranked_laws"][0]["node_id"] == "ART_1"


def test_rag_util_format_reranked_laws_assigns_sequential_citations():
    from src.rag.rag_service import RAGUtil

    reranked = [
        {
            "node_id": "BLDS_2015_D8_K1",
            "citation": "Khoản 1 Điều 8",
            "content": "Nội dung 1",
            "document_id": "BLDS_2015",
            "labels": "Clause",
            "rank": 1,
        },
        {
            "node_id": "BLDS_2015_D9",
            "citation": "Điều 9",
            "full_text": "Nội dung 2",
            "document_id": "BLDS_2015",
            "label": "Article",
        },
    ]

    formatted = RAGUtil.format_reranked_laws(reranked)
    assert len(formatted) == 2
    assert [item["citation_id"] for item in formatted] == [1, 2]
    assert formatted[0]["labels"] == ["Clause"]
    assert formatted[1]["content"] == "Nội dung 2"
    assert formatted[1]["labels"] == ["Article"]
    assert formatted[1]["rank"] == 2


def test_config_json_and_post_flat_config_data_drive_retrieval_service():
    import json
    from pathlib import Path

    from src.api.api_schemas import ConfigData
    from src.retrieval.retrieval_service import RetrievalService

    cfg_path = Path(__file__).resolve().parents[3] / "config" / "config.json"
    cfg_raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg = ConfigData(**cfg_raw)
    assert cfg.rerank_stage == "post_flat"
    assert cfg.post_flat_strategy == "smart"
    assert cfg.post_flat_top_k == 6
    assert cfg.post_flat_max_total_chars == 4500
    assert cfg.post_flat_short_article_char_limit == 1800

    class _FakeHybrid:
        def __init__(self):
            self.reranker = None

        def search(self, query, top_k=5, use_reranker=True, **kwargs):
            return {
                "results": [{"node_id": "ART_1", "score": 0.9, "rank": 1}],
                "total_found": 1,
            }

    class _FakeGraphTraverse:
        def build_relevant_laws(self, seed_nodes):
            laws = [
                {
                    "node_id": "ART_1",
                    "title": "Điều 1",
                    "citation": "Điều 1 BLDS",
                    "full_text": "Điều 1\nKhoản 1. Nội dung chi tiết 1.\nKhoản 2. Nội dung chi tiết 2.",
                    "document_id": "BLDS_2015",
                    "rank": 1,
                    "score": 0.9,
                    "labels": ["Article"],
                    "relationships": [
                        {
                            "relation_type": "CONTAINS",
                            "direction": "OUTGOING",
                            "depth": 1,
                            "related_node": {
                                "node_id": "ART_1_K1",
                                "parent_id": "ART_1",
                                "number": "1",
                                "citation": "Khoản 1 Điều 1 BLDS",
                                "text": "Khoản 1. Nội dung chi tiết 1.",
                                "document_id": "BLDS_2015",
                                "labels": ["Clause"],
                            },
                        },
                        {
                            "relation_type": "CONTAINS",
                            "direction": "OUTGOING",
                            "depth": 1,
                            "related_node": {
                                "node_id": "ART_1_K2",
                                "parent_id": "ART_1",
                                "number": "2",
                                "citation": "Khoản 2 Điều 1 BLDS",
                                "text": "Khoản 2. Nội dung chi tiết 2.",
                                "document_id": "BLDS_2015",
                                "labels": ["Clause"],
                            },
                        },
                    ],
                }
            ]
            return laws, [{"document_id": "BLDS_2015"}]

    service = RetrievalService(
        semantic_service=_FakeHybrid(),
        legal_graph_service=object(),
        legal_query_extractor=None,
        hybrid_service=_FakeHybrid(),
        graph_traverse=_FakeGraphTraverse(),
    )

    cfg_raw_mode = cfg.model_copy(
        update={
            "reranker_enabled": False,
            "post_flat_strategy": "raw",
            "post_flat_top_k": 2,
        }
    )
    out = service.retrieve_hybrid_graph_and_rerank(
        query_text="nội dung",
        top_k=2,
        config_data=cfg_raw_mode,
    )
    assert len(out["reranked_laws"]) == 2
    assert out["reranked_laws"][1]["node_id"] == "ART_1_K1"
