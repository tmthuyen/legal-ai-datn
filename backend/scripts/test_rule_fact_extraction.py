"""Kiểm thử thủ công luồng rule retrieval và fact extraction.

Cách chạy từ thư mục backend:

    python scripts/test_rule_fact_extraction.py --rules-only
    python scripts/test_rule_fact_extraction.py
    python scripts/test_rule_fact_extraction.py --live
"""

import argparse
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from src.reasoning.rule_service import RuleService
from src.utils.file_util import FileUtil


def _print_json(label: str, data: object) -> None:
    """In dữ liệu JSON với tiêu đề."""
    print(f"\n{label}:")
    print(json.dumps(data, ensure_ascii=False, indent=2))


def main() -> None:
    """Chạy kiểm thử rule retrieval, predicate và fact extraction."""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input-file",
        default=str(BACKEND_DIR / "scripts" / "test_retrieval_result.json"),
        help="File JSON chứa relevant_laws.",
    )
    parser.add_argument(
        "--input",
        default="Người chưa thành niên gây thiệt hại thì ai phải bồi thường?",
        help="Câu hỏi dùng cho bước extraction.",
    )
    parser.add_argument(
        "--rules-only",
        action="store_true",
        help="Chỉ chạy rule retrieval và predicate, không gọi LLM.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Gọi LLM thật để extraction và verification.",
    )
    args = parser.parse_args()

    retrieval_result = FileUtil.load_json_file(file_path=Path(args.input_file))
    relevant_laws = retrieval_result.get("relevant_laws", [])

    service = RuleService()
    rules = service.retrieve_rules(relevant_laws=relevant_laws)
    _print_json(
        "Rules",
        [
            {
                "id": rule.get("id"),
                "status": rule.get("meta", {}).get("status"),
                "source": rule.get("source", {}).get("node_ids", []),
            }
            for rule in rules
        ],
    )

    predicates = service.collect_predicates(rules)
    _print_json("Predicates", predicates)

    if args.rules_only:
        return

    extraction_input = service.build_extraction_input(input=args.input, rules=rules)
    print("\nExtraction prompt:")
    print(extraction_input["prompt"])

    if not args.live:
        return

    from src.rag.rag_service import LegalRAGService

    rag_service = LegalRAGService(
        retrieval_service=None,
        rule_service=service,
    )
    facts = rag_service._run_fact_extraction(
        input=args.input,
        legal_rules=rules,
    )
    _print_json("Validated facts", facts)

    verification_results = service.verify_rules(rules=rules, facts=facts["facts"])
    _print_json("Verification", verification_results)

    verified_results = service.filter_verified_results(results=verification_results)
    _print_json("Verified results", verified_results)


if __name__ == "__main__":
    main()
