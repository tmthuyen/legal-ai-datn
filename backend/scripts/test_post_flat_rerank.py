"""Đo đối chiếu A/B hai chiến lược Rerank sau bước Flat bằng BAAI/bge-reranker-v2-m3 và ConfigData.

So sánh trên cùng tập câu hỏi tình huống & câu hỏi có điều kiện / Điều dài:
- Baseline: `RAGUtil.format_relevant_laws` hiện tại (bung cả Điều cha + mọi Khoản/Điểm).
- Cách A (raw): `flattened_with_descendants` -> BGE rerank.
- Cách B (smart): gom thông minh từ `descendants` (Điều ngắn giữ nguyên, Điều dài gom theo Khoản kèm Điểm) -> BGE rerank.
"""

import copy
import json
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from src.api.api_schemas import ConfigData
from src.common.container import build_services
from src.common.setting_config import get_settings
from src.rag.rag_service import RAGUtil
from src.retrieval.retrieval_util import RetrievalUtil
from src.utils.file_util import FileUtil

TEST_CASES = [
    {
        "id": "Q1_ket_hon_du_dieu_kien",
        "query": (
            "Chị Dung 23 tuổi và anh Hùng 28 tuổi quyết định về chung một nhà và thực hiện thủ tục kết hôn. "
            "Cả hai đều có tinh thần minh mẫn, không bị mất năng lực hành vi dân sự và không vi phạm các điều cấm kết hôn của pháp luật. "
            "Hãy xác định xem pháp luật quy định nam nữ kết hôn phải tuân theo các điều kiện chung nào?"
        ),
        "expected_articles": ["LUAT_HNGD_2014_D8"],
        "must_keep_phrases": ["Nam từ đủ 20 tuổi", "tự nguyện quyết định", "mất năng lực hành vi dân sự"],
    },
    {
        "id": "Q2_nguoi_14_tuoi_boi_thuong",
        "query": "Người 14 tuổi gây thiệt hại thì ai phải bồi thường?",
        "expected_articles": ["BLDS_2015_D586"],
        "must_keep_phrases": ["mười lăm tuổi", "chưa đủ mười lăm tuổi"],
    },
    {
        "id": "Q3_giao_dich_dan_su_hieu_luc",
        "query": "Giao dịch dân sự có hiệu lực khi nào?",
        "expected_articles": ["BLDS_2015_D117"],
        "must_keep_phrases": ["năng lực pháp luật dân sự", "hoàn toàn tự nguyện", "không vi phạm điều cấm"],
    },
    {
        "id": "Q4_ket_hon_can_huyet",
        "query": "Em và anh ấy đang yêu nhau nhưng phát hiện ông ngoại em và ông ngoại anh ấy là 2 anh em ruột thì có được kết hôn không?",
        "expected_articles": ["LUAT_HNGD_2014_D5"],
        "must_keep_phrases": ["phạm vi ba đời"],
    },
    {
        "id": "Q5_dieu_3_giai_thich_tu_ngu",
        "query": "Thế nào là kết hôn giả tạo và tảo hôn theo Luật Hôn nhân và gia đình?",
        "expected_articles": ["LUAT_HNGD_2014_D3"],
        "must_keep_phrases": ["Tảo hôn", "Kết hôn giả tạo"],
    },
    {
        "id": "Q6_cham_dut_nghia_vu_d372",
        "query": "Nghĩa vụ dân sự chấm dứt trong những trường hợp nào?",
        "expected_articles": ["BLDS_2015_D372"],
        "must_keep_phrases": ["Nghĩa vụ được hoàn thành", "Theo thỏa thuận"],
    },
]


def _total_chars(items: list[dict]) -> int:
    return sum(len(str(x.get("content") or x.get("full_text") or "")) for x in items)


def _total_words(items: list[dict]) -> int:
    return sum(len(str(x.get("content") or x.get("full_text") or "").split()) for x in items)


def _check_phrases(items: list[dict], phrases: list[str]) -> tuple[int, int, list[str]]:
    joined = "\n".join(str(x.get("content") or x.get("full_text") or "") for x in items).lower()
    missing = [p for p in phrases if p.lower() not in joined]
    return len(phrases) - len(missing), len(phrases), missing


def _count_dup_sources(items: list[dict]) -> int:
    """Đếm số mục con cháu nằm lặp cùng Điều cha đã có nguyên văn trong danh sách."""
    article_ids = {
        x.get("node_id")
        for x in items
        if "Article" in (x.get("labels") or []) or x.get("granularity") == "article"
    }
    dups = 0
    for x in items:
        nid = x.get("node_id") or ""
        if nid not in article_ids:
            art_prefix = "_D".join(nid.split("_D")[:2]) if "_D" in nid else ""
            if art_prefix in article_ids:
                dups += 1
    return dups


def main() -> None:
    settings = get_settings()
    raw_cfg = FileUtil.load_json_file(BACKEND_DIR / "config" / "config.json") or {}
    config_data = ConfigData(**raw_cfg)
    config_data.reranker_enabled = True

    services = build_services(settings=settings, config_data=config_data)
    retrieval_service = services.retrieval_service
    reranker = retrieval_service._resolve_reranker(config_data=config_data)

    try:
        seed_top_k = max(int(config_data.retrieval_top_k), 5)
        post_top_k = 6
        report: list[dict] = []

        print(
            f"Config: model={config_data.reranker_model_name}, device={reranker.device if reranker else None}, "
            f"fusion={config_data.reranker_fusion_mode}, alpha={config_data.reranker_fusion_alpha}, "
            f"seed_top_k={seed_top_k}, post_top_k={post_top_k}\n"
        )

        stage1_config = config_data.model_copy(update={"reranker_enabled": False})

        for tc in TEST_CASES:
            t0 = time.perf_counter()
            base_out = retrieval_service.retrieve_hybrid_and_graph(
                query_text=tc["query"],
                top_k=seed_top_k,
                config_data=stage1_config,
                post_flat_rerank=False,
            )
            stage1_graph_ms = (time.perf_counter() - t0) * 1000

            relevant_laws = base_out["relevant_laws"]
            baseline_items = RAGUtil.format_relevant_laws(copy.deepcopy(relevant_laws))

            # Cách A: raw flattened_with_descendants -> BGE rerank
            raw_cands = RetrievalUtil.prepare_post_flat_candidates(
                relevant_laws=relevant_laws,
                mode="raw",
                include_legal_relations=False,
            )
            t_a = time.perf_counter()
            way_a_top = RetrievalUtil.rerank_post_flat_candidates(
                query_text=tc["query"],
                candidates=raw_cands,
                reranker=reranker,
                top_k=post_top_k,
                fusion_mode=config_data.reranker_fusion_mode,
                fusion_alpha=config_data.reranker_fusion_alpha,
                batch_size=config_data.reranker_batch_size,
                max_length=config_data.reranker_max_length,
            )
            way_a_ms = (time.perf_counter() - t_a) * 1000

            # Cách B: smart descendants -> BGE rerank
            smart_cands = RetrievalUtil.prepare_post_flat_candidates(
                relevant_laws=relevant_laws,
                mode="smart",
                short_article_char_limit=1800,
                include_legal_relations=True,
            )
            t_b = time.perf_counter()
            way_b_top = RetrievalUtil.rerank_post_flat_candidates(
                query_text=tc["query"],
                candidates=smart_cands,
                reranker=reranker,
                top_k=post_top_k,
                max_total_chars=4500,
                fusion_mode=config_data.reranker_fusion_mode,
                fusion_alpha=config_data.reranker_fusion_alpha,
                batch_size=config_data.reranker_batch_size,
                max_length=config_data.reranker_max_length,
            )
            way_b_ms = (time.perf_counter() - t_b) * 1000

            base_kept, base_tot, base_miss = _check_phrases(baseline_items, tc["must_keep_phrases"])
            a_kept, a_tot, a_miss = _check_phrases(way_a_top, tc["must_keep_phrases"])
            b_kept, b_tot, b_miss = _check_phrases(way_b_top, tc["must_keep_phrases"])

            row = {
                "id": tc["id"],
                "stage1_graph_ms": round(stage1_graph_ms, 1),
                "baseline": {
                    "items": len(baseline_items),
                    "chars": _total_chars(baseline_items),
                    "words": _total_words(baseline_items),
                    "dup_children": _count_dup_sources(baseline_items),
                    "phrases": f"{base_kept}/{base_tot}",
                    "missing": base_miss,
                },
                "way_a_raw": {
                    "candidates_in": len(raw_cands),
                    "items_out": len(way_a_top),
                    "chars": _total_chars(way_a_top),
                    "words": _total_words(way_a_top),
                    "dup_children": _count_dup_sources(way_a_top),
                    "rerank_ms": round(way_a_ms, 1),
                    "phrases": f"{a_kept}/{a_tot}",
                    "missing": a_miss,
                    "top_ids": [x["node_id"] for x in way_a_top],
                },
                "way_b_smart": {
                    "candidates_in": len(smart_cands),
                    "items_out": len(way_b_top),
                    "chars": _total_chars(way_b_top),
                    "words": _total_words(way_b_top),
                    "dup_children": _count_dup_sources(way_b_top),
                    "rerank_ms": round(way_b_ms, 1),
                    "phrases": f"{b_kept}/{b_tot}",
                    "missing": b_miss,
                    "top_ids": [x["node_id"] for x in way_b_top],
                },
            }
            report.append(row)
            print(
                f"[{row['id']}]\n"
                f"  Baseline : items={row['baseline']['items']:2d}, chars={row['baseline']['chars']:5d}, dup={row['baseline']['dup_children']:2d}, cond={row['baseline']['phrases']}\n"
                f"  Cach A   : cands={row['way_a_raw']['candidates_in']:2d} -> {row['way_a_raw']['items_out']} items, chars={row['way_a_raw']['chars']:5d}, dup={row['way_a_raw']['dup_children']:2d}, time={row['way_a_raw']['rerank_ms']:7.1f}ms, cond={row['way_a_raw']['phrases']} (miss={a_miss})\n"
                f"             top_ids={row['way_a_raw']['top_ids']}\n"
                f"  Cach B   : cands={row['way_b_smart']['candidates_in']:2d} -> {row['way_b_smart']['items_out']} items, chars={row['way_b_smart']['chars']:5d}, dup={row['way_b_smart']['dup_children']:2d}, time={row['way_b_smart']['rerank_ms']:7.1f}ms, cond={row['way_b_smart']['phrases']} (miss={b_miss})\n"
                f"             top_ids={row['way_b_smart']['top_ids']}\n"
            )

        out_path = BACKEND_DIR / "logs" / "post_flat_rerank_ab_test.json"
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Saved detailed report to: {out_path}")
    finally:
        services.close()


if __name__ == "__main__":
    main()
