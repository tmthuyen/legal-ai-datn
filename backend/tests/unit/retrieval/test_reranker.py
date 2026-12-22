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


def test_retrieval_util_format_reranked_laws_assigns_sequential_citations():
    from src.retrieval.retrieval_util import RetrievalUtil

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

    formatted = RetrievalUtil.format_reranked_laws(reranked)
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


def test_post_flat_groups_sorts_and_attaches_allowed_legal_relations():
    from src.retrieval.retrieval_util import RetrievalUtil

    relevant_laws = [
        {
            "node_id": "ART_1",
            "title": "Điều 1",
            "citation": "Điều 1",
            "full_text": "Điều 1 nội dung dài " + ("a " * 950),
            "document_id": "DOC_1",
            "rank": 1,
            "score": 0.9,
            "labels": ["Article"],
            "relationships": [
                {
                    "relation_type": "CONTAINS",
                    "direction": "OUTGOING",
                    "related_node": {
                        "node_id": "ART_1_K3",
                        "parent_id": "ART_1",
                        "number": 3,
                        "citation": "Khoản 3 Điều 1",
                        "text": "Khoản 3 điều 1 quan trọng",
                        "document_id": "DOC_1",
                        "labels": ["Clause"],
                        "depth": 1,
                    },
                },
                {
                    "relation_type": "CONTAINS",
                    "direction": "OUTGOING",
                    "related_node": {
                        "node_id": "ART_1_K1",
                        "parent_id": "ART_1",
                        "number": 1,
                        "citation": "Khoản 1 Điều 1",
                        "text": "Khoản 1 điều 1 rìa",
                        "document_id": "DOC_1",
                        "labels": ["Clause"],
                        "depth": 1,
                    },
                },
                {
                    "relation_type": "REFERENCES",
                    "direction": "OUTGOING",
                    "related_node": {
                        "node_id": "ART_5_K2",
                        "parent_id": "ART_5",
                        "number": 2,
                        "citation": "Khoản 2 Điều 5",
                        "text": "Khoản 2 Điều 5 dẫn chiếu từ Điều 1",
                        "document_id": "DOC_1",
                        "labels": ["Clause"],
                    },
                },
                {
                    "relation_type": "REFERENCES",
                    "direction": "OUTGOING",
                    "related_node": {
                        "node_id": "ART_5_K2_DIEM_A",
                        "parent_id": "ART_5_K2",
                        "number": "a",
                        "citation": "Điểm a Khoản 2 Điều 5",
                        "text": "Điểm a khoản 2 Điều 5 không được rớt",
                        "document_id": "DOC_1",
                        "labels": ["Point"],
                    },
                },
                {
                    "relation_type": "CUSTOM_IGNORED",
                    "direction": "OUTGOING",
                    "related_node": {
                        "node_id": "ART_99",
                        "citation": "Điều 99",
                        "text": "Quan hệ ngoài whitelist",
                        "document_id": "DOC_1",
                        "labels": ["Article"],
                    },
                },
            ],
        },
        {
            "node_id": "ART_2",
            "title": "Điều 2",
            "citation": "Điều 2",
            "full_text": "Điều 2 ngắn",
            "document_id": "DOC_1",
            "rank": 2,
            "score": 0.8,
            "labels": ["Article"],
            "relationships": [],
        },
    ]

    candidates = RetrievalUtil.prepare_post_flat_candidates(
        relevant_laws=relevant_laws,
        mode="smart",
        short_article_char_limit=1800,
        include_legal_relations=True,
    )
    cand_ids = [c["node_id"] for c in candidates]
    # Điểm con không được rớt dù node cha (ART_5_K2) nằm trước trong relationships
    assert "ART_5_K2" in cand_ids
    assert "ART_5_K2_DIEM_A" in cand_ids
    assert "ART_99" not in cand_ids

    class _ScoreByMapReranker:
        def rerank(self, query, candidates, top_k=None, **kwargs):
            score_map = {
                "ART_2": 5.0,
                "ART_1_K3": 4.0,
                "ART_1_K1": 3.0,
                "ART_5_K2": 0.5,
                "ART_5_K2_DIEM_A": 0.2,
            }
            ranked = sorted(
                (dict(c, score=score_map.get(c["node_id"], 0.0)) for c in candidates),
                key=lambda item: -item["score"],
            )
            return ranked[:top_k] if top_k else ranked

    # top_k=3 chỉ chọn được ART_2, ART_1_K3, ART_1_K1; relation của ART_1 vẫn phải được kéo kèm và gom về nhóm ART_1
    final = RetrievalUtil.rerank_post_flat_candidates(
        query_text="truy vấn",
        candidates=candidates,
        reranker=_ScoreByMapReranker(),
        top_k=3,
        max_total_chars=10000,
    )
    assert [x["node_id"] for x in final] == [
        "ART_2",
        "ART_1_K1",
        "ART_1_K3",
        "ART_5_K2",
        "ART_5_K2_DIEM_A",
    ]
    assert [x["rank"] for x in final] == [1, 2, 3, 4, 5]

    formatted = RetrievalUtil.format_reranked_laws(final)
    assert formatted[3]["source_article_id"] == "ART_1"
    assert formatted[3]["granularity"] == "relation"
    assert formatted[3]["relation_type"] == "REFERENCES"
    assert formatted[3]["relation_direction"] == "OUTGOING"


def test_graph_repository_relationship_cypher_traverses_contains_descendants():
    from src.graph.graph_repository import LegalGraphRepository

    class _FakeDb:
        def __init__(self):
            self.queries = []

        def execute_read(self, query, params):
            self.queries.append((query, params))
            return []

    db = _FakeDb()
    repo = LegalGraphRepository(db)
    repo.get_outgoing_relationships("LUAT_HNGD_2014_D8", limit=25)
    repo.get_incoming_relationships("LUAT_HNGD_2014_D8", limit=25)

    out_q, out_p = db.queries[0]
    in_q, in_p = db.queries[1]
    assert "-[:CONTAINS*0..3]->(n:LegalNode)-[r]->(m:LegalNode)" in out_q
    assert "-[:CONTAINS*0..3]->(n:LegalNode)<-[r]-(m:LegalNode)" in in_q
    assert "AND NOT (root)-[:CONTAINS*0..3]->(m)" in out_q
    assert out_p["node_id"] == "LUAT_HNGD_2014_D8"
    assert in_p["node_id"] == "LUAT_HNGD_2014_D8"


def test_graph_traverse_expands_hop2_outgoing_and_retrieve_mixed_returns_final_laws():
    from src.api.api_schemas import ConfigData, HybridGraphResult
    from src.retrieval.graph_traverse import GraphTraverse
    from src.retrieval.retrieval_service import RetrievalService

    nodes_db = {
        "BLDS_2015": {
            "node_id": "BLDS_2015",
            "title": "Bộ luật Dân sự 2015",
            "labels": ["Document"],
        },
        "BLDS_2015_D651": {
            "node_id": "BLDS_2015_D651",
            "title": "Người thừa kế theo pháp luật",
            "full_text": "Điều 651. Người thừa kế theo pháp luật.",
            "document_id": "BLDS_2015",
            "labels": ["Article"],
        },
        "BLDS_2015_D653": {
            "node_id": "BLDS_2015_D653",
            "title": "Quan hệ thừa kế giữa con nuôi và cha nuôi, mẹ nuôi",
            "text": "Con nuôi được thừa kế theo Điều 651 và Điều 652.",
            "document_id": "BLDS_2015",
            "labels": ["Article"],
        },
        "BLDS_2015_D652": {
            "node_id": "BLDS_2015_D652",
            "title": "Thừa kế thế vị",
            "text": "Cháu được hưởng phần di sản mà cha hoặc mẹ được hưởng.",
            "document_id": "BLDS_2015",
            "labels": ["Article"],
        },
    }

    class _FakeGraphService:
        def get_breadcrumbs(self, node_id):
            return []

        def get_descendants(self, node_id, max_depth=5, limit=100):
            return []

        def get_related_laws(self, node_id, limit=50):
            if node_id == "BLDS_2015_D651":
                return [
                    {
                        "relation_type": "REFERENCES",
                        "direction": "INCOMING",
                        "source_node": dict(nodes_db["BLDS_2015_D653"]),
                    }
                ]
            return []

        def get_outgoing_related_laws(self, node_id, limit=20):
            if node_id == "BLDS_2015_D653":
                return [
                    {
                        "relation_type": "REFERENCES",
                        "direction": "OUTGOING",
                        "target_node": dict(nodes_db["BLDS_2015_D651"]),
                    },
                    {
                        "relation_type": "REFERENCES",
                        "direction": "OUTGOING",
                        "target_node": dict(nodes_db["BLDS_2015_D652"]),
                    },
                ]
            return []

        def get_node_by_id(self, node_id):
            return nodes_db.get(node_id)

        def get_citation_path(self, node_id):
            return f"Citation {node_id}"

    class _FakeHybrid:
        def __init__(self):
            self.reranker = None

        def search(self, query, top_k=5, use_reranker=True, **kwargs):
            return {
                "results": [
                    {
                        **nodes_db["BLDS_2015_D651"],
                        "score": 0.9,
                        "rank": 1,
                    }
                ],
                "total_found": 1,
            }

    gt = GraphTraverse(_FakeGraphService())
    service = RetrievalService(
        semantic_service=_FakeHybrid(),
        legal_graph_service=object(),
        legal_query_extractor=None,
        hybrid_service=_FakeHybrid(),
        graph_traverse=gt,
    )

    out_post_flat = service.retrieve_mixed(
        query_text="Ai được hưởng thừa kế?",
        config_data=ConfigData(
            rerank_stage="post_flat", reranker_enabled=False, post_flat_top_k=2
        ),
    )
    post_ids = [x["node_id"] for x in out_post_flat["final_relevant_laws"]]
    assert "BLDS_2015_D651" in post_ids
    assert "BLDS_2015_D652" in post_ids
    assert out_post_flat["final_relevant_laws"][0]["citation_id"] == 1
    d652_entry = next(
        x
        for x in out_post_flat["final_relevant_laws"]
        if x["node_id"] == "BLDS_2015_D652"
    )
    assert d652_entry["hop"] == 2
    assert d652_entry["via_node_id"] == "BLDS_2015_D653"
    assert (
        HybridGraphResult(**out_post_flat).final_relevant_laws
        == out_post_flat["final_relevant_laws"]
    )

    out_stage1 = service.retrieve_mixed(
        query_text="Ai được hưởng thừa kế?",
        config_data=ConfigData(rerank_stage="stage1", reranker_enabled=False),
    )
    stage1_ids = [x["node_id"] for x in out_stage1["final_relevant_laws"]]
    assert stage1_ids == ["BLDS_2015_D651", "BLDS_2015_D652"]
    assert "full_text" in out_stage1["relevant_laws"][0]


def test_rag_service_saves_full_retrieval_trace_in_run_store(tmp_path, monkeypatch):
    from src.api.api_schemas import ConfigData
    from src.rag.rag_run_store import RAGRunStore
    from src.rag.rag_service import LegalRAGService

    monkeypatch.setattr(LegalRAGService, "_create_client", lambda self: None)

    class _FakeRetrievalService:
        def retrieve_mixed(self, query_text, top_k=None, config_data=None):
            return {
                "input": query_text,
                "relevant_laws": [
                    {
                        "node_id": "ART_1",
                        "citation": "Điều 1",
                        "full_text": "Nội dung Điều 1",
                        "document_id": "DOC_1",
                        "rank": 1,
                    }
                ],
                "relevant_documents": [
                    {"document_id": "DOC_1", "node_id": "DOC_1", "title": "Luật 1"}
                ],
                "flattened_with_descendants": [{"node_id": "ART_1"}],
                "reranked_laws": [
                    {"node_id": "ART_1", "content": "Nội dung Điều 1", "rank": 1}
                ],
                "final_relevant_laws": [
                    {
                        "citation_id": 1,
                        "node_id": "ART_1",
                        "citation": "Điều 1",
                        "content": "Nội dung Điều 1",
                        "document_id": "DOC_1",
                        "rank": 1,
                    }
                ],
            }

    class _FakeRuleService:
        def select_answerable_results(self, results):
            return []

    store = RAGRunStore(output_dir=tmp_path)
    svc = LegalRAGService(
        retrieval_service=_FakeRetrievalService(),
        rule_service=_FakeRuleService(),
        run_store=store,
    )
    svc._run_question_answering = lambda **kwargs: "Theo Điều 1 [1]."

    events = list(
        svc.run_pipeline(
            input="Hỏi Điều 1?",
            config_data=ConfigData(),
            mode="content",
        )
    )
    assert events[-1]["event"] == "done"

    import json

    saved_files = list(tmp_path.glob("*.json"))
    assert len(saved_files) == 1
    saved = json.loads(saved_files[0].read_text(encoding="utf-8"))
    assert saved["retrieval"]["final_relevant_laws"][0]["node_id"] == "ART_1"
    assert saved["retrieval"]["raw_relevant_laws"][0]["node_id"] == "ART_1"
    assert saved["retrieval"]["flattened_with_descendants"][0]["node_id"] == "ART_1"
    assert saved["retrieval"]["reranked_laws"][0]["node_id"] == "ART_1"


def test_post_flat_dedupes_grandchildren_prefers_hop1_and_sorts_relations_naturally():
    from src.retrieval.retrieval_util import RetrievalUtil

    relevant_laws = [
        {
            "node_id": "LUAT_HNGD_2014_D15",
            "title": "Quyền và nghĩa vụ...",
            "citation": "Điều 15",
            "full_text": "Điều 15 ngắn",
            "document_id": "LUAT_HNGD_2014",
            "rank": 1,
            "score": 0.9,
            "labels": ["Article"],
            "descendants": [],
            "relationships": [
                {
                    "relation_type": "REFERENCES",
                    "direction": "OUTGOING",
                    "hop": 2,
                    "via_node_id": "LUAT_HNGD_2014_D14_K1",
                    "related_node": {
                        "node_id": "LUAT_HNGD_2014_D16",
                        "citation": "Điều 16",
                        "text": "Nội dung Điều 16",
                        "document_id": "LUAT_HNGD_2014",
                        "labels": ["Article"],
                    },
                },
                {
                    "relation_type": "REFERENCES",
                    "direction": "OUTGOING",
                    "related_node": {
                        "node_id": "LUAT_HNGD_2014_D8_K1_DIEM_A",
                        "parent_id": "LUAT_HNGD_2014_D8_K1",
                        "citation": "Điểm a Khoản 1 Điều 8",
                        "text": "Nam từ đủ 20 tuổi trở lên",
                        "document_id": "LUAT_HNGD_2014",
                        "labels": ["Point"],
                    },
                },
            ],
        },
        {
            "node_id": "LUAT_HNGD_2014_D14",
            "title": "Giải quyết hậu quả...",
            "citation": "Điều 14",
            "full_text": "Điều 14 ngắn",
            "document_id": "LUAT_HNGD_2014",
            "rank": 2,
            "score": 0.8,
            "labels": ["Article"],
            "descendants": [],
            "relationships": [
                {
                    "relation_type": "REFERENCES",
                    "direction": "OUTGOING",
                    "related_node": {
                        "node_id": "LUAT_HNGD_2014_D16",
                        "citation": "Điều 16",
                        "text": "Nội dung Điều 16",
                        "document_id": "LUAT_HNGD_2014",
                        "labels": ["Article"],
                    },
                }
            ],
        },
        {
            "node_id": "LUAT_HNGD_2014_D8",
            "title": "Điều kiện kết hôn",
            "citation": "Điều 8",
            "full_text": "Điều 8 ngắn gồm Điểm a",
            "document_id": "LUAT_HNGD_2014",
            "rank": 3,
            "score": 0.7,
            "labels": ["Article"],
            "descendants": [
                {
                    "node_id": "LUAT_HNGD_2014_D8_K1",
                    "parent_id": "LUAT_HNGD_2014_D8",
                    "labels": ["Clause"],
                    "depth": 1,
                },
                {
                    "node_id": "LUAT_HNGD_2014_D8_K1_DIEM_A",
                    "parent_id": "LUAT_HNGD_2014_D8_K1",
                    "labels": ["Point"],
                    "depth": 2,
                },
            ],
            "relationships": [
                {
                    "relation_type": "REFERENCES",
                    "direction": "OUTGOING",
                    "related_node": {
                        "node_id": "LUAT_HNGD_2014_D5_K2_DIEM_D",
                        "parent_id": "LUAT_HNGD_2014_D5_K2",
                        "citation": "Điểm d Khoản 2 Điều 5",
                        "text": "Điểm d",
                        "document_id": "LUAT_HNGD_2014",
                        "labels": ["Point"],
                    },
                },
                {
                    "relation_type": "REFERENCES",
                    "direction": "OUTGOING",
                    "related_node": {
                        "node_id": "LUAT_HNGD_2014_D5_K2_DIEM_A",
                        "parent_id": "LUAT_HNGD_2014_D5_K2",
                        "citation": "Điểm a Khoản 2 Điều 5",
                        "text": "Điểm a",
                        "document_id": "LUAT_HNGD_2014",
                        "labels": ["Point"],
                    },
                },
                {
                    "relation_type": "REFERENCES",
                    "direction": "OUTGOING",
                    "related_node": {
                        "node_id": "LUAT_HNGD_2014_D5_K2",
                        "parent_id": "LUAT_HNGD_2014_D5",
                        "citation": "Khoản 2 Điều 5",
                        "text": "Cấm các hành vi sau đây:",
                        "document_id": "LUAT_HNGD_2014",
                        "labels": ["Clause"],
                    },
                },
            ],
        },
    ]

    candidates = RetrievalUtil.prepare_post_flat_candidates(
        relevant_laws=relevant_laws,
        mode="smart",
        short_article_char_limit=1800,
        include_legal_relations=True,
    )
    cand_ids = [c["node_id"] for c in candidates]
    # Grandchild D8_K1_DIEM_A must NOT appear separately when D8 is kept full
    assert "LUAT_HNGD_2014_D8_K1_DIEM_A" not in cand_ids
    # Direct 1-hop D14 must claim D16 instead of 2-hop D15
    d16_cand = next(c for c in candidates if c["node_id"] == "LUAT_HNGD_2014_D16")
    assert d16_cand["source_article_id"] == "LUAT_HNGD_2014_D14"

    class _ScoreDescReranker:
        def rerank(self, query, candidates, top_k=None, **kwargs):
            score_map = {
                "LUAT_HNGD_2014_D8": 5.0,
                "LUAT_HNGD_2014_D5_K2_DIEM_D": 2.0,
                "LUAT_HNGD_2014_D5_K2_DIEM_A": 1.0,
                "LUAT_HNGD_2014_D5_K2": 0.1,
            }
            ranked = sorted(
                (dict(c, score=score_map.get(c["node_id"], 0.0)) for c in candidates),
                key=lambda x: -x["score"],
            )
            return ranked[:top_k] if top_k else ranked

    final = RetrievalUtil.rerank_post_flat_candidates(
        query_text="kết hôn",
        candidates=candidates,
        reranker=_ScoreDescReranker(),
        top_k=2,
        max_total_chars=10000,
    )
    assert [x["node_id"] for x in final] == [
        "LUAT_HNGD_2014_D8",
        "LUAT_HNGD_2014_D5_K2",
        "LUAT_HNGD_2014_D5_K2_DIEM_A",
        "LUAT_HNGD_2014_D5_K2_DIEM_D",
    ]


def test_citation_parser_typo_tolerant_hop2_gate_and_hop_ordering():
    from src.api.api_schemas import ConfigData
    from src.retrieval.retrieval_service import RetrievalService
    from src.retrieval.retrieval_util import RetrievalUtil

    # 1. Exact, no-accent, and typo citations
    assert RetrievalUtil.parse_citation_references(
        "Khoản 3 Điều 111 Bộ luật Dân sự 2015 quy định gì?"
    ) == [{"document_id": "BLDS_2015", "article": 111, "clause": 3, "point": None}]
    assert RetrievalUtil.parse_citation_references(
        "diem a khoan 1 deu 8 luat hon nan va gia dinh"
    ) == [{"document_id": "LUAT_HNGD_2014", "article": 8, "clause": 1, "point": "A"}]
    assert (
        RetrievalUtil.parse_citation_references("Giao dịch dân sự vô hiệu khi nào?")
        == []
    )

    # 2. Explicit citation overrides 70/30 Semantic/BM25 miss in RetrievalService
    class _FakeGraphSvc:
        def get_node_by_id(self, node_id):
            if node_id == "BLDS_2015_D111":
                return {
                    "node_id": "BLDS_2015_D111",
                    "title": "Vật chia được và vật không chia được",
                    "full_text": "Điều 111\nKhoản 3. Quy định chi tiết.",
                    "document_id": "BLDS_2015",
                    "labels": ["Article"],
                }
            return None

    class _WrongHybrid:
        def __init__(self):
            self.reranker = None

        def search(self, query, top_k=5, use_reranker=True, **kwargs):
            return {
                "results": [
                    {
                        "node_id": "BLDS_2015_D276",
                        "title": "Điều 276",
                        "full_text": "Nội dung khác",
                        "document_id": "BLDS_2015",
                        "score": 0.0115,
                        "rank": 1,
                    }
                ],
                "total_found": 1,
            }

    class _PassThroughGraphTraverse:
        def build_relevant_laws(self, seed_nodes):
            return [dict(s, relationships=[]) for s in seed_nodes], []

    svc = RetrievalService(
        legal_query_extractor=None,
        legal_graph_service=_FakeGraphSvc(),
        semantic_service=_WrongHybrid(),
        hybrid_service=_WrongHybrid(),
        graph_traverse=_PassThroughGraphTraverse(),
    )
    out = svc.retrieve_mixed(
        query_text="khoan 3 dieu 111 bo luat dan su 2015",
        top_k=2,
        config_data=ConfigData(rerank_stage="post_flat", reranker_enabled=False),
    )
    assert out["relevant_laws"][0]["node_id"] == "BLDS_2015_D111"
    assert out["final_relevant_laws"][0]["node_id"] == "BLDS_2015_D111"

    # 3. Orphaned hop-2 (via dropped) is pruned while bridged hop-2 stays and sorts after hop-1
    cands = [
        {
            "node_id": "D651",
            "source_article_id": "D651",
            "granularity": "article",
            "content": "D651",
            "rank": 1,
            "score": 5.0,
        },
        {
            "node_id": "D131",
            "source_article_id": "D131",
            "granularity": "article",
            "content": "D131",
            "rank": 2,
            "score": 4.0,
        },
        {
            "node_id": "D653",
            "source_article_id": "D651",
            "granularity": "relation",
            "relation_type": "REFERENCES",
            "relation_direction": "INCOMING",
            "hop": 1,
            "content": "D653",
            "rank": 1,
            "score": 3.0,
        },
        {
            "node_id": "D652",
            "source_article_id": "D651",
            "granularity": "relation",
            "relation_type": "REFERENCES",
            "relation_direction": "OUTGOING",
            "hop": 2,
            "via_node_id": "D653",
            "content": "D652",
            "rank": 1,
            "score": 0.5,
        },
        {
            "node_id": "D124",
            "source_article_id": "D131",
            "granularity": "relation",
            "relation_type": "REFERENCES",
            "relation_direction": "OUTGOING",
            "hop": 2,
            "via_node_id": "D407_K1",
            "content": "D124",
            "rank": 2,
            "score": 0.4,
        },
    ]

    class _KeepOrderReranker:
        def rerank(self, query, candidates, top_k=None, **kwargs):
            return candidates[:top_k] if top_k else candidates

    final = RetrievalUtil.rerank_post_flat_candidates(
        query_text="test",
        candidates=cands,
        reranker=_KeepOrderReranker(),
        top_k=3,
        max_total_chars=10000,
    )
    # D653 (hop 1) must appear BEFORE D652 (hop 2), and orphaned D124 (via D407_K1 dropped) must be pruned!
    assert [x["node_id"] for x in final] == ["D651", "D653", "D652", "D131"]


def test_post_flat_prioritizes_primary_winners_before_attached_relations_within_char_budget():
    from src.retrieval.retrieval_util import RetrievalUtil

    class _KeepOrderReranker:
        def rerank(self, query, candidates, top_k=None, **kwargs):
            return candidates[:top_k] if top_k else candidates

    cands = [
        {
            "node_id": "ART_1",
            "source_article_id": "ART_1",
            "granularity": "article",
            "content": "A" * 1500,
            "rank": 1,
            "score": 9.0,
        },
        {
            "node_id": "ART_2",
            "source_article_id": "ART_2",
            "granularity": "article",
            "content": "B" * 1400,
            "rank": 2,
            "score": 8.0,
        },
        {
            "node_id": "ART_3",
            "source_article_id": "ART_3",
            "granularity": "article",
            "content": "C" * 1400,
            "rank": 3,
            "score": 7.0,
        },
        {
            "node_id": "REL_1_BIG",
            "source_article_id": "ART_1",
            "granularity": "relation",
            "relation_type": "REFERENCES",
            "relation_direction": "OUTGOING",
            "hop": 1,
            "content": "R" * 1200,
            "rank": 1,
            "score": 1.0,
        },
        {
            "node_id": "REL_1_SMALL",
            "source_article_id": "ART_1",
            "granularity": "relation",
            "relation_type": "REFERENCES",
            "relation_direction": "OUTGOING",
            "hop": 1,
            "content": "S" * 150,
            "rank": 1,
            "score": 0.5,
        },
    ]

    final = RetrievalUtil.rerank_post_flat_candidates(
        query_text="test",
        candidates=cands,
        reranker=_KeepOrderReranker(),
        top_k=3,
        max_total_chars=4500,
    )
    # Primary winners ART_1 + ART_2 + ART_3 (4300 chars) must NOT be evicted by REL_1_BIG;
    # remaining 200 chars still keeps REL_1_SMALL grouped right after ART_1.
    assert [x["node_id"] for x in final] == ["ART_1", "REL_1_SMALL", "ART_2", "ART_3"]


def test_post_flat_max_items_per_article_diversity_and_backfill():
    from src.retrieval.retrieval_util import RetrievalUtil

    class _KeepOrderReranker:
        def rerank(self, query, candidates, top_k=None, **kwargs):
            return candidates[:top_k] if top_k else candidates

    diverse_cands = [
        {
            "node_id": "A1_K1",
            "source_article_id": "A1",
            "granularity": "clause_with_points",
            "content": "c1",
            "score": 9.0,
        },
        {
            "node_id": "A1_K2",
            "source_article_id": "A1",
            "granularity": "clause_with_points",
            "content": "c2",
            "score": 8.0,
        },
        {
            "node_id": "A1_K3",
            "source_article_id": "A1",
            "granularity": "clause_with_points",
            "content": "c3",
            "score": 7.0,
        },
        {
            "node_id": "A2_K1",
            "source_article_id": "A2",
            "granularity": "clause_with_points",
            "content": "c4",
            "score": 6.0,
        },
        {
            "node_id": "A3_K1",
            "source_article_id": "A3",
            "granularity": "clause_with_points",
            "content": "c5",
            "score": 5.0,
        },
    ]
    final_diverse = RetrievalUtil.rerank_post_flat_candidates(
        query_text="test",
        candidates=diverse_cands,
        reranker=_KeepOrderReranker(),
        top_k=4,
        max_total_chars=4500,
        max_items_per_article=2,
        attach_legal_relations=False,
    )
    assert [x["node_id"] for x in final_diverse] == ["A1_K1", "A1_K2", "A2_K1", "A3_K1"]

    single_art_cands = [
        {
            "node_id": f"A1_K{i}",
            "source_article_id": "A1",
            "granularity": "clause_with_points",
            "content": f"c{i}",
            "score": 10.0 - i,
        }
        for i in range(1, 5)
    ]
    final_backfill = RetrievalUtil.rerank_post_flat_candidates(
        query_text="test",
        candidates=single_art_cands,
        reranker=_KeepOrderReranker(),
        top_k=4,
        max_total_chars=4500,
        max_items_per_article=2,
        attach_legal_relations=False,
    )
    assert [x["node_id"] for x in final_backfill] == [
        "A1_K1",
        "A1_K2",
        "A1_K3",
        "A1_K4",
    ]


def test_default_config_sets_retrieval_top_k_5():
    import json
    from pathlib import Path

    from src.api.api_schemas import ConfigData

    assert ConfigData().retrieval_top_k == 5
    assert ConfigData().qa_retrieval_top_k == 5
    assert ConfigData().post_flat_max_items_per_article == 2
    cfg_path = Path(__file__).resolve().parents[3] / "config" / "config.json"
    cfg = ConfigData(**json.loads(cfg_path.read_text(encoding="utf-8")))
    assert cfg.retrieval_top_k == 5
    assert cfg.qa_retrieval_top_k == 5
    assert cfg.post_flat_max_items_per_article == 2
