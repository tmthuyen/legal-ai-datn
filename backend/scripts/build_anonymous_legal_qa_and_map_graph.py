"""
Lọc QA dataset cho Bộ luật Dân sự 2015 và Luật Hôn nhân và gia đình 2014,
resolve term trích dẫn sang node graph để lấy context.

Chạy (từ thư mục `backend/`):
    python scripts/build_anonymous_legal_qa_and_map_graph.py <input_json> <output_json>

    python scripts/build_anonymous_legal_qa_and_map_graph.py --input_json data/datasets/qa/anonymous_qa_data.json --output_json data/datasets/qa/anonymous_qa_civil_family.json
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from src.common.setting_config import get_settings
from src.graph.graph_repository import LegalGraphRepository
from src.graph.neo4j_client import Neo4jClient
from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

logger = setup_logger(
    name="build_anonymous_legal_qa_and_map_graph",
    filename="build_anonymous_legal_qa_and_map_graph.log",
)

DEFAULT_INPUT = BACKEND_DIR / "data/datasets/qa/anonymous_qa_data.json"
DEFAULT_OUTPUT = BACKEND_DIR / "data/datasets/qa/anonymous_qa_civil_family.json"
DOCUMENTS_CONFIG_FILE = BACKEND_DIR / "data/documents_config.json"

TARGET_DOCUMENT_IDS = {"BLDS_2015", "LUAT_HNGD_2014"}
DOCUMENT_NAME_BY_ID = {
    "BLDS_2015": "Bộ luật Dân sự 2015",
    "LUAT_HNGD_2014": "Luật Hôn nhân và gia đình 2014",
}


@dataclass(frozen=True)
class CitationRef:
    """Thông tin trích dẫn pháp luật đã được chuẩn hóa để map sang graph node."""

    document_id: str
    article: str
    clause: str | None = None
    point: str | None = None


class TermCitationParser:
    """Phân tích term trích dẫn thành các reference có thể map sang graph node."""

    def __init__(self, documents_config: list[dict[str, object]]) -> None:
        """Khởi tạo parser với alias từ cấu hình văn bản.

        Args:
            documents_config: Danh sách cấu hình văn bản.

        Raises:
            ValueError: Khi cấu hình văn bản không có định dạng phù hợp.
        """
        self._alias_to_doc: list[tuple[str, str]] = []
        for config in documents_config:
            document_id = str(config.get("document_id") or "")
            if document_id not in TARGET_DOCUMENT_IDS:
                continue
            aliases = config.get("aliases")
            if not isinstance(aliases, list):
                continue
            for alias in aliases:
                alias_norm = self._norm_text(text=str(alias))
                if alias_norm:
                    self._alias_to_doc.append((alias_norm, document_id))
        self._alias_to_doc.sort(key=lambda item: len(item[0]), reverse=True)

    @staticmethod
    def _norm_text(text: str) -> str:
        """Chuẩn hóa text để so khớp alias và parse pattern.

        Args:
            text: Chuỗi đầu vào.

        Returns:
            Chuỗi đã chuẩn hóa Unicode NFC, lowercase, bỏ khoảng trắng thừa.
        """
        value = unicodedata.normalize("NFC", text or "")
        value = value.lower().replace("\u00a0", " ")
        value = re.sub(r"\s+", " ", value).strip()
        return value

    def detect_document_id(self, term: str) -> str | None:
        """Xác định document_id mục tiêu từ term.

        Args:
            term: Chuỗi term trích dẫn.

        Returns:
            document_id nếu term thuộc văn bản mục tiêu, ngược lại None.
        """
        normalized = self._norm_text(text=term)
        for alias_norm, document_id in self._alias_to_doc:
            if alias_norm in normalized:
                return document_id

        has_hngd = "hôn nhân" in normalized and "gia đình" in normalized
        has_blds = "bộ luật dân sự" in normalized
        if has_hngd:
            return "LUAT_HNGD_2014"
        if has_blds:
            return "BLDS_2015"
        return None

    def parse(self, term: str) -> list[CitationRef]:
        """Phân tích term thành danh sách CitationRef.

        Args:
            term: Chuỗi term trích dẫn.

        Returns:
            Danh sách citation ref theo thứ tự xuất hiện; rỗng nếu không parse được.
        """
        document_id = self.detect_document_id(term=term)
        if not document_id:
            return []

        normalized = self._norm_text(text=term)
        refs: list[CitationRef] = []
        refs.extend(
            self._parse_point_clause_article(
                normalized=normalized, document_id=document_id
            )
        )
        refs.extend(
            self._parse_clause_article(normalized=normalized, document_id=document_id)
        )
        refs.extend(
            self._parse_article_only(normalized=normalized, document_id=document_id)
        )
        refs.extend(
            self._parse_missing_dieu_number(
                normalized=normalized, document_id=document_id
            )
        )

        deduped: list[CitationRef] = []
        seen: set[tuple[str, str, str | None, str | None]] = set()
        for ref in refs:
            key = (ref.document_id, ref.article, ref.clause, ref.point)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(ref)
        return self._keep_deepest_refs(refs=deduped)

    @staticmethod
    def _keep_deepest_refs(refs: list[CitationRef]) -> list[CitationRef]:
        """Giữ ref cụ thể nhất khi có ref bao hàm lẫn nhau.

        Args:
            refs: Danh sách ref đã dedupe.

        Returns:
            Danh sách ref sau khi loại ref kém cụ thể hơn.
        """
        point_keys = {
            (ref.document_id, ref.article, ref.clause)
            for ref in refs
            if ref.point is not None
        }
        has_specific_for_article = {
            (ref.document_id, ref.article)
            for ref in refs
            if ref.clause is not None or ref.point is not None
        }
        filtered: list[CitationRef] = []
        for ref in refs:
            if ref.point is None and ref.clause is None:
                if (ref.document_id, ref.article) in has_specific_for_article:
                    continue
            if ref.point is None and ref.clause is not None:
                if (ref.document_id, ref.article, ref.clause) in point_keys:
                    continue
            filtered.append(ref)
        return filtered

    @staticmethod
    def _finditer(pattern: str, text: str) -> list[re.Match[str]]:
        """Tìm tất cả match regex với IGNORECASE.

        Args:
            pattern: Regex pattern.
            text: Chuỗi đầu vào.

        Returns:
            Danh sách match.
        """
        return list(re.finditer(pattern=pattern, string=text, flags=re.IGNORECASE))

    def _parse_point_clause_article(
        self, normalized: str, document_id: str
    ) -> list[CitationRef]:
        """Phân tích pattern điểm + khoản + điều.

        Args:
            normalized: Term đã chuẩn hóa.
            document_id: Mã văn bản.

        Returns:
            Danh sách CitationRef có point/clause/article.
        """
        refs: list[CitationRef] = []
        pattern = r"điểm\s+([a-zđ])\s+khoản\s+(\d+)\s+điều\s+(\d+)"
        for match in self._finditer(pattern=pattern, text=normalized):
            refs.append(
                CitationRef(
                    document_id=document_id,
                    article=match.group(3),
                    clause=match.group(2),
                    point=match.group(1).lower(),
                )
            )
        pattern_no_clause = r"điểm\s+([a-zđ])\s+điều\s+(\d+)"
        for match in self._finditer(pattern=pattern_no_clause, text=normalized):
            refs.append(
                CitationRef(
                    document_id=document_id,
                    article=match.group(2),
                    clause=None,
                    point=match.group(1).lower(),
                )
            )
        return refs

    def _parse_clause_article(
        self, normalized: str, document_id: str
    ) -> list[CitationRef]:
        """Phân tích pattern khoản + điều.

        Args:
            normalized: Term đã chuẩn hóa.
            document_id: Mã văn bản.

        Returns:
            Danh sách CitationRef có clause/article.
        """
        refs: list[CitationRef] = []
        pattern = (
            r"khoản\s+(\d+(?:\s*(?:,|và)\s*(?:khoản\s*)?\d+)*)\s*(?:,)?\s*điều\s+(\d+)"
        )
        for match in self._finditer(pattern=pattern, text=normalized):
            article = match.group(2)
            clause_blob = match.group(1)
            clause_numbers = re.findall(pattern=r"\d+", string=clause_blob)
            for clause in clause_numbers:
                refs.append(
                    CitationRef(
                        document_id=document_id,
                        article=article,
                        clause=clause,
                        point=None,
                    )
                )
        malformed = r"khoản\s+điều\s+(\d+)"
        for match in self._finditer(pattern=malformed, text=normalized):
            refs.append(CitationRef(document_id=document_id, article=match.group(1)))
        return refs

    def _parse_article_only(
        self, normalized: str, document_id: str
    ) -> list[CitationRef]:
        """Phân tích pattern điều hoặc danh sách điều.

        Args:
            normalized: Term đã chuẩn hóa.
            document_id: Mã văn bản.

        Returns:
            Danh sách CitationRef cấp điều.
        """
        refs: list[CitationRef] = []
        pattern = r"điều\s+(\d+(?:\s*(?:,|và)\s*(?:điều\s*)?\d+)*)"
        for match in self._finditer(pattern=pattern, text=normalized):
            article_blob = match.group(1)
            article_numbers = re.findall(pattern=r"\d+", string=article_blob)
            for article in article_numbers:
                refs.append(CitationRef(document_id=document_id, article=article))
        return refs

    def _parse_missing_dieu_number(
        self, normalized: str, document_id: str
    ) -> list[CitationRef]:
        """Phân tích pattern thiếu chữ Điều nhưng có số trước tên luật.

        Args:
            normalized: Term đã chuẩn hóa.
            document_id: Mã văn bản.

        Returns:
            Danh sách CitationRef cấp điều.
        """
        refs: list[CitationRef] = []
        if "điều" in normalized:
            return refs
        pattern = r"theo\s+(\d+)\s+(?:luật|bộ luật)\b"
        for match in self._finditer(pattern=pattern, text=normalized):
            refs.append(CitationRef(document_id=document_id, article=match.group(1)))
        return refs


class GraphCitationResolver:
    """Resolve CitationRef sang node graph và lấy content/hierarchy."""

    def __init__(self, repository: LegalGraphRepository) -> None:
        """Khởi tạo resolver.

        Args:
            repository: Repository đọc graph Neo4j.
        """
        self._repo = repository
        self._node_cache: dict[str, dict[str, object] | None] = {}
        self._ancestors_cache: dict[str, list[dict[str, object]]] = {}

    def resolve(self, ref: CitationRef) -> dict[str, object]:
        """Resolve một citation ref sang node graph.

        Args:
            ref: Citation reference đã parse.

        Returns:
            Dict chứa node_id, citation, hierarchy, content.
        """
        node = self._resolve_node(ref=ref)
        node_id = node.get("node_id") if node else None
        node_id_str = str(node_id) if isinstance(node_id, str) else None
        ancestors = self._get_ancestors(node_id=node_id_str) if node_id_str else []
        hierarchy = self._build_hierarchy(ref=ref, node=node, ancestors=ancestors)
        content = self._extract_content(node=node)
        citation = self._build_citation(ref=ref)
        return {
            "node_id": node_id_str,
            "citation": citation,
            "hierarchy": hierarchy,
            "content": content,
        }

    def _resolve_node(self, ref: CitationRef) -> dict[str, object] | None:
        """Tìm node graph cụ thể nhất cho ref.

        Args:
            ref: Citation reference.

        Returns:
            Node dict hoặc None.
        """
        for node_id in self._candidate_node_ids(ref=ref):
            node = self._get_node(node_id=node_id)
            if node:
                return node
        return None

    @staticmethod
    def _candidate_node_ids(ref: CitationRef) -> list[str]:
        """Sinh danh sách node_id ứng viên từ cụ thể đến chung.

        Args:
            ref: Citation reference.

        Returns:
            Danh sách node_id ứng viên.
        """
        article = ref.article
        if ref.point and ref.clause:
            point = ref.point.upper()
            return [
                f"{ref.document_id}_D{article}_K{ref.clause}_DIEM_{point}",
                f"{ref.document_id}_D{article}_DIEM_{point}",
                f"{ref.document_id}_D{article}_K{ref.clause}",
                f"{ref.document_id}_D{article}",
            ]
        if ref.point:
            point = ref.point.upper()
            return [
                f"{ref.document_id}_D{article}_DIEM_{point}",
                f"{ref.document_id}_D{article}",
            ]
        if ref.clause:
            return [
                f"{ref.document_id}_D{article}_K{ref.clause}",
                f"{ref.document_id}_D{article}",
            ]
        return [f"{ref.document_id}_D{article}"]

    def _get_node(self, node_id: str) -> dict[str, object] | None:
        """Lấy node theo id có cache.

        Args:
            node_id: Node ID.

        Returns:
            Node dict hoặc None.
        """
        if node_id not in self._node_cache:
            node = self._repo.find_node_by_id(node_id=node_id)
            self._node_cache[node_id] = dict(node) if isinstance(node, dict) else None
        return self._node_cache[node_id]

    def _get_ancestors(self, node_id: str) -> list[dict[str, object]]:
        """Lấy ancestors theo id có cache.

        Args:
            node_id: Node ID.

        Returns:
            Danh sách ancestor dict.
        """
        if node_id not in self._ancestors_cache:
            ancestors = self._repo.get_ancestors(node_id=node_id)
            self._ancestors_cache[node_id] = [
                dict(item) for item in ancestors if isinstance(item, dict)
            ]
        return self._ancestors_cache[node_id]

    @staticmethod
    def _extract_content(node: dict[str, object] | None) -> str | None:
        """Trích content phù hợp từ node.

        Args:
            node: Node graph.

        Returns:
            Nội dung text hoặc None.
        """
        if not node:
            return None
        full_text = node.get("full_text")
        text = node.get("text")
        if isinstance(full_text, str) and full_text.strip():
            return full_text.strip()
        if isinstance(text, str) and text.strip():
            return text.strip()
        return None

    @staticmethod
    def _build_citation(ref: CitationRef) -> str:
        """Tạo citation text chuẩn hóa.

        Args:
            ref: Citation reference.

        Returns:
            Chuỗi citation.
        """
        doc_name = DOCUMENT_NAME_BY_ID.get(ref.document_id, ref.document_id)
        if ref.point and ref.clause:
            return f"Điểm {ref.point} Khoản {ref.clause} Điều {ref.article} {doc_name}"
        if ref.point:
            return f"Điểm {ref.point} Điều {ref.article} {doc_name}"
        if ref.clause:
            return f"Khoản {ref.clause} Điều {ref.article} {doc_name}"
        return f"Điều {ref.article} {doc_name}"

    def _build_hierarchy(
        self,
        ref: CitationRef,
        node: dict[str, object] | None,
        ancestors: list[dict[str, object]],
    ) -> dict[str, str | None]:
        """Dựng hierarchy field cho relevant_laws.

        Args:
            ref: Citation reference.
            node: Node resolve được.
            ancestors: Danh sách ancestors từ graph.

        Returns:
            Dict hierarchy theo schema output.
        """
        hierarchy: dict[str, str | None] = {
            "article": ref.article,
            "clause": ref.clause,
            "point": ref.point,
            "section": None,
            "subsection": None,
            "part": None,
            "chapter": None,
        }
        nodes: list[dict[str, object]] = list(ancestors)
        if node:
            nodes.append(node)
        for item in nodes:
            labels_value = item.get("labels")
            labels = set(labels_value) if isinstance(labels_value, list) else set()
            node_type = None
            for candidate in [
                "Point",
                "Clause",
                "Article",
                "SubSection",
                "Section",
                "Chapter",
                "Part",
            ]:
                if candidate in labels:
                    node_type = candidate
                    break
            number = item.get("number")
            if number is None:
                continue
            value = str(number)
            if node_type == "Point":
                hierarchy["point"] = value.lower()
            elif node_type == "Clause":
                hierarchy["clause"] = value
            elif node_type == "Article":
                hierarchy["article"] = value
            elif node_type == "SubSection":
                hierarchy["subsection"] = value
            elif node_type == "Section":
                hierarchy["section"] = value
            elif node_type == "Chapter":
                hierarchy["chapter"] = value
            elif node_type == "Part":
                hierarchy["part"] = value
        hierarchy["article"] = ref.article
        if ref.clause is not None:
            hierarchy["clause"] = ref.clause
        if ref.point is not None:
            hierarchy["point"] = ref.point
        return hierarchy


class QaCivilFamilyDatasetBuilder:
    """Build dataset QA BLDS/HNGĐ từ raw QA JSON và graph."""

    def __init__(
        self, parser: TermCitationParser, resolver: GraphCitationResolver
    ) -> None:
        """Khởi tạo builder.

        Args:
            parser: Parser term trích dẫn.
            resolver: Resolver map term sang graph node.
        """
        self._parser = parser
        self._resolver = resolver

    def build(
        self, rows: list[dict[str, object]]
    ) -> tuple[list[dict[str, object]], dict[str, int]]:
        """Chuyển đổi danh sách row QA sang dataset đích.

        Args:
            rows: Danh sách row QA gốc.

        Returns:
            Tuple gồm danh sách row đầu ra và thống kê xử lý.
        """
        output: list[dict[str, object]] = []
        stats = {
            "input_rows": len(rows),
            "selected_rows": 0,
            "skipped_not_target": 0,
            "skipped_no_provision": 0,
            "rows_with_unresolved_refs": 0,
        }

        for row in rows:
            term = str(row.get("terms") or "").strip()
            question = str(row.get("question") or "")
            answer = str(row.get("answer") or "")
            document_id = self._parser.detect_document_id(term=term)
            if document_id is None:
                stats["skipped_not_target"] += 1
                continue

            refs = self._parser.parse(term=term)
            if not refs:
                stats["skipped_no_provision"] += 1
                continue

            relevant_laws: list[dict[str, object]] = []
            doc_ids: list[str] = []
            unresolved = False
            for index, ref in enumerate(refs, start=1):
                resolved = self._resolver.resolve(ref=ref)
                if not resolved["content"]:
                    unresolved = True
                if ref.document_id not in doc_ids:
                    doc_ids.append(ref.document_id)
                relevant_laws.append(
                    {
                        "document_name": DOCUMENT_NAME_BY_ID.get(
                            ref.document_id, ref.document_id
                        ),
                        "document_id": ref.document_id,
                        "node_id": resolved["node_id"],
                        "citation": resolved["citation"],
                        "hierarchy": resolved["hierarchy"],
                        "content": resolved["content"],
                        "evidence_in_raw_answer": self._extract_evidence(
                            answer=answer, term=term, ref=ref
                        ),
                        "citation_id": index,
                    }
                )

            answer_v2 = self._build_answer_v2(
                answer=answer, relevant_laws=relevant_laws
            )
            relevant_documents = [
                {
                    "document_id": doc_id,
                    "document_name": DOCUMENT_NAME_BY_ID.get(doc_id, doc_id),
                }
                for doc_id in doc_ids
            ]

            output.append(
                {
                    "question": question,
                    "answer": answer,
                    "terms": term,
                    "answer_v2": answer_v2,
                    "relevant_laws": relevant_laws,
                    "relevant_documents": relevant_documents,
                }
            )
            stats["selected_rows"] += 1
            if unresolved:
                stats["rows_with_unresolved_refs"] += 1

        return output, stats

    @staticmethod
    def _extract_evidence(answer: str, term: str, ref: CitationRef) -> str:
        """Trích đoạn evidence từ answer gốc.

        Args:
            answer: Câu trả lời gốc.
            term: Term trích dẫn gốc.
            ref: Citation reference.

        Returns:
            Đoạn evidence ngắn hoặc term gốc.
        """
        if not answer:
            return term
        patterns = [rf"(?i)điều\s+{re.escape(ref.article)}\b"]
        if ref.clause:
            patterns.insert(
                0,
                rf"(?i)khoản\s+{re.escape(ref.clause)}\s+điều\s+{re.escape(ref.article)}\b",
            )
        if ref.point and ref.clause:
            patterns.insert(
                0,
                rf"(?i)điểm\s+{re.escape(ref.point)}\s+khoản\s+{re.escape(ref.clause)}\s+điều\s+{re.escape(ref.article)}\b",
            )

        for pattern in patterns:
            match = re.search(pattern=pattern, string=answer)
            if not match:
                continue
            start = max(0, match.start() - 80)
            end = min(len(answer), match.end() + 220)
            snippet = answer[start:end].strip()
            snippet = re.sub(pattern=r"\s+", repl=" ", string=snippet)
            return snippet
        return term

    @staticmethod
    def _build_answer_v2(answer: str, relevant_laws: list[dict[str, object]]) -> str:
        """Tạo answer_v2 có block citation ở đầu.

        Args:
            answer: Answer gốc.
            relevant_laws: Danh sách relevant laws đã resolve.

        Returns:
            Chuỗi answer_v2.
        """
        citation_lines: list[str] = []
        for law in relevant_laws:
            citation = str(law.get("citation") or "").strip()
            citation_id = law.get("citation_id")
            content = law.get("content")
            if not citation or not content:
                continue
            citation_lines.append(f"Dựa trên, căn cứ theo {citation} [{citation_id}].")

        if not citation_lines:
            return answer
        return "\n".join(citation_lines) + "\n\n" + answer


def parse_args() -> argparse.Namespace:
    """Phân tích tham số dòng lệnh.

    Returns:
        Namespace tham số CLI.
    """
    parser = argparse.ArgumentParser(description="Build QA dataset cho BLDS/HNGD.")
    parser.add_argument(
        "--input_json",
        nargs="?",
        default=str(DEFAULT_INPUT),
        help="Đường dẫn file QA JSON đầu vào.",
    )
    parser.add_argument(
        "--output_json",
        nargs="?",
        default=str(DEFAULT_OUTPUT),
        help="Đường dẫn file JSON đầu ra.",
    )
    return parser.parse_args()


def load_documents_config() -> list[dict[str, object]]:
    """Đọc cấu hình văn bản từ documents_config.json.

    Returns:
        Danh sách cấu hình văn bản.

    Raises:
        ValueError: Khi nội dung documents_config.json không phải JSON array.
    """
    data = FileUtil.load_json_file(file_path=DOCUMENTS_CONFIG_FILE)
    if not isinstance(data, list):
        raise ValueError("documents_config.json phải là JSON array")
    return [dict(item) for item in data if isinstance(item, dict)]


def load_qa_rows(input_path: Path) -> list[dict[str, object]]:
    """Đọc danh sách row QA từ file JSON.

    Args:
        input_path: Đường dẫn file QA JSON đầu vào.

    Returns:
        Danh sách row QA.

    Raises:
        ValueError: Khi nội dung file đầu vào không phải JSON array.
    """
    data = FileUtil.load_json_file(file_path=input_path)
    if not isinstance(data, list):
        raise ValueError("Input QA JSON phải là array")
    return [dict(item) for item in data if isinstance(item, dict)]


def save_dataset(output_path: Path, dataset: list[dict[str, object]]) -> Path:
    """Lưu dataset QA ra file JSON.

    Args:
        output_path: Đường dẫn file JSON đầu ra.
        dataset: Danh sách row dataset.

    Returns:
        Đường dẫn file đã lưu.
    """
    return FileUtil.save_json_file(
        data=dataset, dir=output_path.parent, file_name=output_path.name
    )


def main() -> int:
    """Chạy pipeline build dataset.

    Returns:
        Mã thoát 0 khi chạy thành công.
    """
    load_dotenv(dotenv_path=BACKEND_DIR / ".env")
    args = parse_args()
    input_path = Path(args.input_json)
    output_path = Path(args.output_json)
    if not input_path.is_absolute():
        input_path = (BACKEND_DIR / input_path).resolve()
    if not output_path.is_absolute():
        output_path = (BACKEND_DIR / output_path).resolve()

    rows = load_qa_rows(input_path=input_path)

    settings = get_settings()
    db = Neo4jClient(
        uri=settings.neo4j_uri,
        username=settings.neo4j_username,
        password=settings.neo4j_password,
        database=settings.neo4j_database,
    )
    try:
        parser = TermCitationParser(documents_config=load_documents_config())
        resolver = GraphCitationResolver(repository=LegalGraphRepository(db=db))
        builder = QaCivilFamilyDatasetBuilder(parser=parser, resolver=resolver)
        dataset, stats = builder.build(rows=rows)
    finally:
        db.close()

    saved_path = save_dataset(output_path=output_path, dataset=dataset)

    logger.info("Build QA dataset done | stats=%s | output=%s", stats, saved_path)
    print("=== QA CIVIL/FAMILY DATASET ===")
    for key, value in stats.items():
        print(f"{key}: {value}")
    print(f"output: {saved_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
