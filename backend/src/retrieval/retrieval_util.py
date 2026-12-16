import re
from typing import Any, Optional

from src.utils.dict_util import DictUtil
from src.utils.logger import setup_logger

logger = setup_logger(name="RetrievalUtil")

ALLOWED_LEGAL_REL_TYPES = frozenset(
    {
        "REFERENCES",
        "IMPLEMENTS",
        "INTERPRETED_BY",
        "AMENDS",
        "REPEALS",
        "REPLACED_BY",
        "RELATED_TO",
    }
)
_ATTACHABLE_INCOMING_REL_TYPES = frozenset(
    {"IMPLEMENTS", "INTERPRETED_BY", "AMENDS", "REPEALS", "REPLACED_BY"}
)
_NODE_ID_CLAUSE_RE = re.compile(r"_K(\d+)(?:_|$)")
_NODE_ID_POINT_RE = re.compile(r"_DIEM_([A-ZĐ0-9]+)$")


class RetrievalUtil:

    @staticmethod
    def is_descendant_relationship(relationship: dict) -> bool:
        """
        Kiểm tra xem relationship có phải là quan hệ cha-con (descendant) hay không
        """
        return (
            relationship.get("relation_type") == "CONTAINS"
            and relationship.get("direction") == "OUTGOING"
        )

    @staticmethod
    def add_descendents(relevant_laws: list[dict]) -> list[dict]:
        """
        Thêm descentdents vào relevant_laws
        """

        """
        {
          "relation_type": "CONTAINS",
          "direction": "OUTGOING",
          "related_node": {
            "number": 2,
            "parent_id": "BLDS_2015_D4",
            "text": "Luật khác có liên quan điều chỉnh quan hệ dân sự trong các lĩnh vực cụ thể không được trái với các nguyên tắc cơ bản của pháp luật dân sự quy định tại Điều 3 của Bộ luật này.",
            "document_id": "BLDS_2015",
            "node_id": "BLDS_2015_D4_K2",
            "labels": [
              "LegalNode",
              "Clause"
            ],
            "depth": 1,
            "citation": "Khoản 2 Điều 4 Chương I Phần thứ nhất của Bộ luật Dân sự 2015"
          }
        },
        """

        for law in relevant_laws:
            relationships: list[dict] = law.get("relationships", [])
            descendants = []
            for rel in relationships:
                if RetrievalUtil.is_descendant_relationship(rel):
                    related_node = rel.get("related_node", {})
                    descendants.append(
                        {
                            **related_node,
                            "content": related_node.get("text")
                            or related_node.get("full_text"),
                        }
                    )
            law["descendants"] = descendants

        return relevant_laws

    # Thêm key flatten_with_descendants vào laws
    @staticmethod
    def flatten_with_descendants(relevant_laws: list[dict]) -> list[dict]:
        """
        Flatten relevant_laws với descendants
        """
        flattened_laws = []
        for law in relevant_laws:
            flattened_laws.append(
                {
                    **law,
                    "content": law.get("full_text") or law.get("text"),
                }
            )
            relationships: list[dict] = law.get("relationships", [])

            for rel in relationships:
                if RetrievalUtil.is_descendant_relationship(rel):
                    related_node = rel.get("related_node", {})
                    flattened_laws.append(
                        {
                            **related_node,
                            "content": related_node.get("text")
                            or related_node.get("full_text"),
                        }
                    )

        logger.info(
            f"Flattened relevant laws length={len(relevant_laws)} with descendants, total flattened count: {len(flattened_laws)}"
        )

        return flattened_laws

    @staticmethod
    def _extract_node_labels(node: dict) -> list[str]:
        """Chuẩn hóa danh sách nhãn node từ `labels` hoặc `label`."""
        labels = node.get("labels")
        if isinstance(labels, str):
            return [labels]
        if isinstance(labels, list) and labels:
            return [str(lb) for lb in labels if lb]
        label = node.get("label")
        return [str(label)] if label else []

    @staticmethod
    def _node_order_key(node: dict) -> tuple[int, str, str]:
        """Sắp xếp Khoản/Điểm theo thứ tự tự nhiên dựa vào `number` hoặc `node_id`."""
        node_id = str(node.get("node_id") or "")
        raw_num = node.get("number")
        if raw_num is None and node_id:
            clause_match = _NODE_ID_CLAUSE_RE.search(node_id)
            point_match = _NODE_ID_POINT_RE.search(node_id)
            if point_match:
                raw_num = point_match.group(1)
            elif clause_match:
                raw_num = clause_match.group(1)
        try:
            num_val = int(raw_num)
            prefix = ""
        except (TypeError, ValueError):
            num_val = 10**6
            prefix = str(raw_num or "")
        return (num_val, prefix, node_id)

    @staticmethod
    def _build_candidate_entry(
        node: dict,
        content: str,
        parent_law: dict,
        granularity: str,
        title: Optional[str] = None,
        score_scale: float = 1.0,
        relation_type: Optional[str] = None,
        relation_direction: Optional[str] = None,
        hop: Optional[int] = None,
        via_node_id: Optional[str] = None,
    ) -> dict:
        """Tạo một ứng viên chuẩn hóa phục vụ bước rerank sau khi flat."""
        base_score = parent_law.get("score")
        scaled_score = (
            round(float(base_score) * score_scale, 6)
            if base_score is not None
            else None
        )
        labels = RetrievalUtil._extract_node_labels(node)
        entry = {
            "node_id": node.get("node_id"),
            "title": title if title is not None else node.get("title"),
            "citation": node.get("citation"),
            "content": content,
            "full_text": content,
            "document_id": node.get("document_id") or parent_law.get("document_id"),
            "document_name": node.get("document_name")
            or parent_law.get("document_name"),
            "parent_id": node.get("parent_id"),
            "number": node.get("number"),
            "rank": parent_law.get("rank"),
            "score": scaled_score,
            "retrieval_source": parent_law.get("retrieval_source") or "hybrid",
            "labels": labels,
            "source_article_id": parent_law.get("node_id"),
            "granularity": granularity,
        }
        if relation_type:
            entry["relation_type"] = relation_type
        if relation_direction:
            entry["relation_direction"] = relation_direction
        if hop is not None:
            entry["hop"] = hop
        if via_node_id:
            entry["via_node_id"] = via_node_id
        return entry

    @staticmethod
    def _append_legal_relation_candidates(
        candidates: list[dict],
        seen_ids: set[str],
        law: dict,
        skipped_article_ids: set[str],
        skipped_parent_ids: set[str],
    ) -> None:
        """Thêm các node quan hệ pháp lý hợp lệ (ngoài CONTAINS) vào danh sách ứng viên."""
        for rel in law.get("relationships", []):
            rel_type = rel.get("relation_type")
            if not rel_type or rel_type not in ALLOWED_LEGAL_REL_TYPES:
                continue
            rnode = rel.get("related_node") or {}
            rid = rnode.get("node_id")
            rtext = str(
                rnode.get("content")
                or rnode.get("text")
                or rnode.get("full_text")
                or ""
            ).strip()
            if not rid or not rtext or rid in seen_ids:
                continue
            r_parent = rnode.get("parent_id")
            if rid in skipped_article_ids or (
                r_parent and r_parent in skipped_parent_ids
            ):
                continue
            seen_ids.add(rid)
            candidates.append(
                RetrievalUtil._build_candidate_entry(
                    node=rnode,
                    content=rtext,
                    parent_law=law,
                    granularity="relation",
                    score_scale=0.85,
                    relation_type=rel_type,
                    relation_direction=rel.get("direction", "OUTGOING"),
                    hop=rel.get("hop"),
                    via_node_id=rel.get("via_node_id"),
                )
            )

    @staticmethod
    def prepare_raw_flattened_candidates(
        relevant_laws: list[dict],
        include_legal_relations: bool = False,
    ) -> list[dict]:
        """Cách A: Chuẩn hóa trực tiếp từ `flatten_with_descendants` để đưa vào Reranker."""
        candidates: list[dict] = []
        seen_ids: set[str] = set()

        for law in relevant_laws:
            law_id = law.get("node_id")
            law_text = str(
                law.get("full_text") or law.get("text") or law.get("content") or ""
            ).strip()
            if law_id and law_text and law_id not in seen_ids:
                seen_ids.add(law_id)
                candidates.append(
                    RetrievalUtil._build_candidate_entry(
                        node=law,
                        content=law_text,
                        parent_law=law,
                        granularity="article",
                    )
                )

            descendants = law.get("descendants")
            if not isinstance(descendants, list):
                descendants = [
                    rel.get("related_node", {})
                    for rel in law.get("relationships", [])
                    if RetrievalUtil.is_descendant_relationship(rel)
                ]
            for child in descendants:
                cid = child.get("node_id")
                ctext = str(
                    child.get("content")
                    or child.get("text")
                    or child.get("full_text")
                    or ""
                ).strip()
                if not cid or not ctext or cid in seen_ids:
                    continue
                seen_ids.add(cid)
                candidates.append(
                    RetrievalUtil._build_candidate_entry(
                        node=child,
                        content=ctext,
                        parent_law=law,
                        title=law.get("title") or child.get("title"),
                        granularity="descendant",
                    )
                )

            if include_legal_relations:
                RetrievalUtil._append_legal_relation_candidates(
                    candidates=candidates,
                    seen_ids=seen_ids,
                    law=law,
                    skipped_article_ids=set(),
                    skipped_parent_ids=set(),
                )

        return candidates

    @staticmethod
    def build_smart_rerank_candidates(
        relevant_laws: list[dict],
        short_article_char_limit: int = 1800,
        include_legal_relations: bool = True,
    ) -> list[dict]:
        """Cách B: Gom ứng viên thông minh từ `descendants` để không lặp chữ và giữ đủ điều kiện.

        - Điều ngắn (<= `short_article_char_limit`) hoặc không có Khoản con: giữ nguyên 1 khối cả Điều.
        - Điều dài (> `short_article_char_limit`) có Khoản con: bỏ Điều cha, gom từng Khoản kèm toàn bộ
          Điểm con bên dưới và tiêu đề Điều cha thành 1 khối hoàn chỉnh.
        - Giữ thêm các node tham chiếu pháp lý ngoài CONTAINS (REFERENCES, IMPLEMENTS...) nếu có nội dung.
        """
        candidates: list[dict] = []
        seen_ids: set[str] = set()
        kept_full_article_ids: set[str] = set()
        covered_article_ids = {
            law.get("node_id") for law in relevant_laws if law.get("node_id")
        }

        for law in relevant_laws:
            law_id = law.get("node_id")
            if not law_id:
                continue
            article_text = str(
                law.get("full_text") or law.get("text") or law.get("content") or ""
            ).strip()
            art_title = str(law.get("title") or "").strip()

            descendants = law.get("descendants")
            if not isinstance(descendants, list):
                descendants = [
                    rel.get("related_node", {})
                    for rel in law.get("relationships", [])
                    if RetrievalUtil.is_descendant_relationship(rel)
                ]

            clauses: list[dict] = []
            points_by_clause: dict[str, list[dict]] = {}
            for node in descendants:
                labels = set(RetrievalUtil._extract_node_labels(node))
                depth = node.get("depth")
                if "Clause" in labels or depth == 1:
                    clauses.append(node)
                elif "Point" in labels or depth == 2:
                    pid = node.get("parent_id")
                    if pid:
                        points_by_clause.setdefault(pid, []).append(node)

            if len(article_text) <= short_article_char_limit or not clauses:
                if law_id not in seen_ids and article_text:
                    seen_ids.add(law_id)
                    kept_full_article_ids.add(law_id)
                    candidates.append(
                        RetrievalUtil._build_candidate_entry(
                            node=law,
                            content=article_text,
                            parent_law=law,
                            granularity="article",
                        )
                    )
            else:
                for clause in sorted(clauses, key=RetrievalUtil._node_order_key):
                    cid = clause.get("node_id")
                    if not cid or cid in seen_ids:
                        continue
                    ctext = str(
                        clause.get("content")
                        or clause.get("text")
                        or clause.get("full_text")
                        or ""
                    ).strip()
                    if not ctext:
                        continue
                    cnum = clause.get("number")
                    clause_line = (
                        ctext
                        if cnum is None or ctext.lower().startswith("khoản ")
                        else f"Khoản {cnum}. {ctext}"
                    )
                    lines = [clause_line]
                    child_points = sorted(
                        points_by_clause.get(cid, []),
                        key=RetrievalUtil._node_order_key,
                    )
                    for pt in child_points:
                        ptext = str(
                            pt.get("content")
                            or pt.get("text")
                            or pt.get("full_text")
                            or ""
                        ).strip()
                        if not ptext:
                            continue
                        pnum = pt.get("number")
                        pt_line = (
                            ptext
                            if not pnum or ptext.lower().startswith("điểm ")
                            else f"Điểm {pnum}) {ptext}"
                        )
                        lines.append(pt_line)

                    combined_body = "\n".join(lines)
                    if (
                        art_title
                        and art_title.lower()
                        not in combined_body[: len(art_title) + 20].lower()
                    ):
                        combined_body = f"{art_title}\n{combined_body}"

                    seen_ids.add(cid)
                    candidates.append(
                        RetrievalUtil._build_candidate_entry(
                            node=clause,
                            content=combined_body,
                            parent_law=law,
                            title=art_title or clause.get("title"),
                            granularity="clause_with_points",
                        )
                    )

            if include_legal_relations:
                RetrievalUtil._append_legal_relation_candidates(
                    candidates=candidates,
                    seen_ids=seen_ids,
                    law=law,
                    skipped_article_ids=covered_article_ids,
                    skipped_parent_ids=kept_full_article_ids,
                )

        return candidates

    @staticmethod
    def prepare_post_flat_candidates(
        relevant_laws: list[dict],
        mode: str = "smart",
        short_article_char_limit: int = 1800,
        include_legal_relations: bool = True,
    ) -> list[dict]:
        """Tạo danh sách ứng viên cho bước rerank sau flat theo chiến lược 'smart' hoặc 'raw'."""
        if (mode or "smart").strip().lower() == "raw":
            return RetrievalUtil.prepare_raw_flattened_candidates(
                relevant_laws=relevant_laws,
                include_legal_relations=include_legal_relations,
            )
        return RetrievalUtil.build_smart_rerank_candidates(
            relevant_laws=relevant_laws,
            short_article_char_limit=short_article_char_limit,
            include_legal_relations=include_legal_relations,
        )

    @staticmethod
    def group_and_sort_reranked_laws(items: list[dict]) -> list[dict]:
        """Gom nhóm và sắp xếp kết quả sau rerank theo Điều gốc -> Khoản/Điểm -> Quan hệ.

        Thứ tự giữa các nhóm Điều giữ theo độ liên quan cao nhất từ bước rerank,
        còn bên trong mỗi nhóm xếp gọn theo thứ tự cây pháp lý.
        """
        if not items:
            return []

        granularity_priority = {
            "article": 0,
            "clause_with_points": 1,
            "descendant": 1,
            "relation": 2,
        }
        groups: dict[str, list[tuple[int, dict]]] = {}
        for idx, item in enumerate(items):
            group_id = str(
                item.get("source_article_id") or item.get("node_id") or f"__group_{idx}"
            )
            groups.setdefault(group_id, []).append((idx, item))

        def group_sort_key(group_entries: list[tuple[int, dict]]) -> tuple[int, int]:
            primary_indices = [
                orig_idx
                for orig_idx, entry in group_entries
                if entry.get("granularity") != "relation"
            ]
            best_idx = min(primary_indices) if primary_indices else group_entries[0][0]
            return (0 if primary_indices else 1, best_idx)

        sorted_groups = sorted(groups.values(), key=group_sort_key)

        grouped: list[dict] = []
        for group_entries in sorted_groups:

            def entry_sort_key(pair: tuple[int, dict]) -> tuple[Any, ...]:
                orig_idx, entry = pair
                gran = str(entry.get("granularity") or "")
                prio = granularity_priority.get(gran, 3)
                if gran in ("clause_with_points", "descendant"):
                    return (prio, RetrievalUtil._node_order_key(entry), orig_idx)
                return (prio, orig_idx)

            for _, entry in sorted(group_entries, key=entry_sort_key):
                grouped.append(entry)
        return grouped

    @staticmethod
    def rerank_post_flat_candidates(
        query_text: str,
        candidates: list[dict],
        reranker: Any,
        top_k: Optional[int] = None,
        max_total_chars: Optional[int] = None,
        fusion_mode: Optional[str] = None,
        fusion_alpha: Optional[float] = None,
        batch_size: Optional[int] = None,
        max_length: Optional[int] = None,
        attach_legal_relations: bool = True,
    ) -> list[dict]:
        """Rerank danh sách ứng viên sau bước flat, giữ kèm quan hệ hợp lệ và gom thứ tự Điều."""
        if not candidates:
            return []
        if reranker is None:
            all_ranked = [dict(c) for c in candidates]
        else:
            all_ranked = reranker.rerank(
                query=query_text,
                candidates=candidates,
                top_k=None,
                fusion_mode=fusion_mode,
                fusion_alpha=fusion_alpha,
                batch_size=batch_size,
                max_length=max_length,
            )

        selected = list(all_ranked[:top_k]) if top_k else list(all_ranked)

        if attach_legal_relations and top_k:
            winning_article_ids = {
                str(item.get("source_article_id") or item.get("node_id"))
                for item in selected
                if item.get("source_article_id") or item.get("node_id")
            }
            selected_ids = {
                str(item.get("node_id")) for item in selected if item.get("node_id")
            }
            for item in all_ranked:
                if item.get("granularity") != "relation":
                    continue
                rel_type = item.get("relation_type")
                if not rel_type or rel_type not in ALLOWED_LEGAL_REL_TYPES:
                    continue
                rel_dir = item.get("relation_direction", "OUTGOING")
                if (
                    rel_dir != "OUTGOING"
                    and rel_type not in _ATTACHABLE_INCOMING_REL_TYPES
                ):
                    continue
                src_art_id = str(item.get("source_article_id") or "")
                rid = str(item.get("node_id") or "")
                if (
                    not rid
                    or rid in selected_ids
                    or src_art_id not in winning_article_ids
                ):
                    continue
                selected_ids.add(rid)
                selected.append(item)

        grouped = RetrievalUtil.group_and_sort_reranked_laws(selected)

        if max_total_chars is None or max_total_chars <= 0:
            for final_rank, item in enumerate(grouped, 1):
                item["rank"] = final_rank
            return grouped

        trimmed: list[dict] = []
        used_chars = 0
        for idx, item in enumerate(grouped):
            text_len = len(str(item.get("content") or item.get("full_text") or ""))
            if idx > 0 and used_chars + text_len > max_total_chars:
                continue
            trimmed.append(item)
            used_chars += text_len
        for final_rank, item in enumerate(trimmed, 1):
            item["rank"] = final_rank
        return trimmed

    @staticmethod
    def format_reranked_laws(reranked_laws: list[dict]) -> list[dict]:
        """Gán citation_id tuần tự và chuẩn hóa key cho danh sách luật đã rerank sau flat."""
        formatted_laws: list[dict] = []
        for citation_id, law in enumerate(reranked_laws or [], 1):
            if not isinstance(law, dict):
                continue

            labels = RetrievalUtil._extract_node_labels(law)
            formatted_laws.append(
                {
                    "citation_id": citation_id,
                    "node_id": law.get("node_id"),
                    "title": law.get("title"),
                    "citation": law.get("citation"),
                    "content": law.get("content")
                    or law.get("full_text")
                    or law.get("text"),
                    "document_id": law.get("document_id"),
                    "document_name": law.get("document_name"),
                    "parent_id": law.get("parent_id"),
                    "rank": law.get("rank", citation_id),
                    "labels": labels,
                    "source_article_id": law.get("source_article_id"),
                    "granularity": law.get("granularity"),
                    "relation_type": law.get("relation_type"),
                    "relation_direction": law.get("relation_direction"),
                    "hop": law.get("hop"),
                    "via_node_id": law.get("via_node_id"),
                }
            )

        logger.info("Formatted %d reranked laws for RAG.", len(formatted_laws))
        return formatted_laws

    @staticmethod
    def format_relevant_laws(
        relevant_laws: list[dict],
        required_keys: list[str] = [
            "node_id",
            "citation",
            "document_id",
            "rank",
        ],
    ) -> list[dict]:
        """Lọc và định dạng `relevant_laws` thành danh sách phẳng không làm biến đổi input."""
        logger.info(f"Formatting relevant laws, total count: {len(relevant_laws)}")

        formatted_laws = []
        citation_id_counter = 1

        for law in relevant_laws:
            if not DictUtil.check_required_keys(data=law, required_keys=required_keys):
                logger.warning(f"Law missing required keys: {law}")
                continue

            law_id = law.get("node_id")
            law_rank = law.get("rank")
            document_name = law.get("document_name", None)
            law_content = law.get("content") or law.get("full_text") or law.get("text")

            formatted_laws.append(
                {
                    "citation_id": citation_id_counter,
                    "node_id": law_id,
                    "title": law.get("title", None),
                    "citation": law.get("citation"),
                    "content": law_content,
                    "document_id": law.get("document_id"),
                    "document_name": document_name,
                    "parent_id": law.get("parent_id", None),
                    "rank": law_rank,
                    "labels": RetrievalUtil._extract_node_labels(law),
                    "source_article_id": law_id,
                    "granularity": "article",
                }
            )
            citation_id_counter += 1

            relationships = law.get("relationships", [])
            descendants = []
            other_relationships = []
            for rel in relationships:
                related_node = rel.get("related_node", {})
                rel_type = rel.get("relation_type")
                rel_dir = rel.get("direction", "OUTGOING")
                if RetrievalUtil.is_descendant_relationship(rel):
                    descendants.append(
                        {
                            "citation_id": citation_id_counter,
                            "node_id": related_node.get("node_id"),
                            "document_id": related_node.get("document_id"),
                            "document_name": document_name,
                            "parent_id": related_node.get("parent_id"),
                            "citation": related_node.get("citation"),
                            "content": related_node.get("text")
                            or related_node.get("full_text"),
                            "rank": law_rank,
                            "labels": RetrievalUtil._extract_node_labels(related_node),
                            "source_article_id": law_id,
                            "granularity": "descendant",
                        }
                    )
                    citation_id_counter += 1
                elif rel_type in ALLOWED_LEGAL_REL_TYPES and (
                    rel_dir == "OUTGOING" or rel_type in _ATTACHABLE_INCOMING_REL_TYPES
                ):
                    other_relationships.append(
                        {
                            "citation_id": citation_id_counter,
                            "node_id": related_node.get("node_id"),
                            "document_id": related_node.get("document_id"),
                            "document_name": related_node.get(
                                "document_name", document_name
                            ),
                            "parent_id": related_node.get("parent_id"),
                            "citation": related_node.get("citation"),
                            "content": related_node.get("text")
                            or related_node.get("full_text"),
                            "rank": law_rank,
                            "labels": RetrievalUtil._extract_node_labels(related_node),
                            "source_article_id": law_id,
                            "granularity": "relation",
                            "relation_type": rel_type,
                            "relation_direction": rel_dir,
                            "hop": rel.get("hop"),
                            "via_node_id": rel.get("via_node_id"),
                        }
                    )
                    citation_id_counter += 1

            formatted_laws.extend(descendants)
            formatted_laws.extend(other_relationships)

        logger.info(
            f"Flattened and formatted relevant laws, total count: {len(formatted_laws)}"
        )
        return formatted_laws

    @staticmethod
    def format_relevant_documents(relevant_documents: list[dict]) -> list[dict]:
        logger.info(
            f"Formatting relevant documents, total count: {len(relevant_documents)}"
        )

        return [
            {
                "document_id": doc.get("document_id"),
                "node_id": doc.get("node_id"),
                "document_name": doc.get("document_name"),
                "number": doc.get("number"),
                "title": doc.get("title"),
                "citation": doc.get("citation"),
                "effective_from": doc.get("effective_from"),
                "status": doc.get("status"),
            }
            for doc in relevant_documents
        ]
