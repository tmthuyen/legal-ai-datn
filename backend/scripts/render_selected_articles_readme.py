r"""In README danh sách Article được chọn chưa có rules.

Script đọc file context đã dựng bởi `build_selected_article_context.py`, lọc các
Article chưa có `related_rules` và xuất Markdown gồm meta node_id, citation,
full content và toàn bộ node con cháu.

Ví dụ chạy từ thư mục `backend/`:

    $env:PYTHONIOENCODING = "utf-8"
    .\.venv\Scripts\python.exe scripts\render_selected_articles_readme.py
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
from typing import Any

from src.utils.file_util import FileUtil
from src.utils.logger import setup_logger

LOGGER = setup_logger(
    name="render_selected_articles_readme",
    filename="render_selected_articles_readme.log",
)

BACKEND_DIR = FileUtil.get_project_root()
DEFAULT_CONTEXT_PATH = (
    BACKEND_DIR / "data" / "processed" / "qa_selected_article_context.json"
)
DEFAULT_OUTPUT_PATH = (
    BACKEND_DIR
    / "data"
    / "processed"
    / "README_selected_articles_without_rules.md"
)


def _load_context(path: Path) -> dict[str, Any]:
    """Đọc file context JSON."""
    if not path.exists():
        raise FileNotFoundError(f"Không tìm thấy file context: {path}")
    data = FileUtil.load_json_file(file_path=path)
    if not isinstance(data, dict):
        raise ValueError("File context phải là JSON object.")
    return data


def _escape_table_cell(value: Any) -> str:
    """Escape ký tự xuống dòng và pipe cho bảng Markdown."""
    return str(value or "").replace("|", "\\|").replace("\n", "<br>")


def _render_article(article: dict[str, Any]) -> list[str]:
    """Render một Article thành các dòng Markdown."""
    meta = article.get("meta")
    meta_data = meta if isinstance(meta, dict) else {}
    node_id = str(meta_data.get("node_id") or article.get("node_id") or "")
    citation = str(meta_data.get("citation") or article.get("citation") or "")
    content = str(meta_data.get("content") or article.get("content") or "")
    display = str(article.get("display") or article.get("article_id") or "")
    lines = [
        f"## {display} — `{article.get('article_id')}`",
        "",
        f"- **Node ID:** `{node_id}`",
        f"- **Citation:** {citation}",
        f"- **Document:** `{article.get('document_id')}` — {article.get('document_name')}",
        f"- **Topic:** {article.get('topic') or ''}",
        f"- **Description:** {article.get('description') or ''}",
        f"- **Nodes:** {len(article.get('primary', {}).get('nodes', []))}",
        "",
        "### Full content",
        "",
        content.strip() or "_Không có nội dung._",
        "",
        "### Nodes",
        "",
        "| Node ID | Type | Number | Citation | Content |",
        "|---|---|---|---|---|",
    ]
    primary_nodes = article.get("primary", {}).get("nodes", [])
    if isinstance(primary_nodes, list):
        for node in primary_nodes:
            if not isinstance(node, dict):
                continue
            lines.append(
                "| "
                + " | ".join(
                    [
                        f"`{node.get('node_id', '')}`",
                        _escape_table_cell(node.get("type")),
                        _escape_table_cell(node.get("number")),
                        _escape_table_cell(node.get("citation")),
                        _escape_table_cell(node.get("content")),
                    ]
                )
                + " |"
            )
    lines.append("")
    return lines


def _render_readme(
    context: dict[str, Any],
    include_with_rules: bool = False,
) -> tuple[str, list[dict[str, Any]]]:
    """Tạo nội dung Markdown cho các Article theo bộ lọc."""
    articles = [
        article
        for article in context.get("articles", [])
        if isinstance(article, dict)
    ]
    selected = [
        article
        for article in articles
        if include_with_rules or not article.get("related_rules")
    ]
    by_document = Counter(
        str(article.get("document_id") or "") for article in selected
    )
    lines = [
        "# Selected Articles Without Rules"
        if not include_with_rules
        else "# Selected Articles",
        "",
        f"- Tổng số Điều được chọn trong context: {len(articles)}",
        f"- Số Điều trong README: {len(selected)}",
    ]
    for document_id, count in sorted(by_document.items()):
        lines.append(f"  - `{document_id}`: {count}")
    lines.extend(["", "---", ""])

    for article in selected:
        lines.extend(_render_article(article))
        lines.extend(["---", ""])
    return "\n".join(lines).rstrip() + "\n", selected


def parse_args() -> argparse.Namespace:
    """Parse tham số CLI."""
    parser = argparse.ArgumentParser(
        description=(
            "Render README các Article chưa có rules từ file context đã dựng."
        )
    )
    parser.add_argument(
        "--context",
        type=Path,
        default=DEFAULT_CONTEXT_PATH,
        help="File context JSON.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="File README Markdown output.",
    )
    parser.add_argument(
        "--include-with-rules",
        action="store_true",
        help="In cả các Article đã có rules.",
    )
    return parser.parse_args()


def main() -> None:
    """Entrypoint CLI."""
    args = parse_args()
    context_path = args.context.resolve()
    output_path = args.output.resolve()
    context = _load_context(path=context_path)
    content, selected = _render_readme(
        context=context,
        include_with_rules=args.include_with_rules,
    )
    saved_path = FileUtil.save_text_file(
        content=content,
        dir=output_path.parent,
        file_name=output_path.name,
    )
    LOGGER.info(
        "Đã render README: articles=%s/%s output=%s",
        len(selected),
        len(context.get("articles", [])),
        saved_path,
    )
    print(f"Đã ghi README: {saved_path}")
    print(f"Số Article trong README: {len(selected)}")


if __name__ == "__main__":
    main()
