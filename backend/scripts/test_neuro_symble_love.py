""" "

cd backend

python scripts/test_neuro_symble_love.py
"""

import json
import os
import sys
from pathlib import Path

import psutil

from src.reasoning.rule_service import RuleService
from src.utils.file_util import FileUtil

# Thêm thư mục backend vào sys.path để import src
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

mock_rule_kinds = [
    {
        "name": "REQUIREMENT",
        "founded": True,
    },
    {
        "name": "SYMBLE_LOVE_RULE_KIND",
        "founded": False,
    },
]

mock_rule_effects = [
    {
        "name": "COMPLIANCE_CHECK",
        "founded": True,
    },
    {
        "name": "SYMBLE_LOVE_EFFECT",
        "founded": False,
    },
]

mock_rule_predicates = [
    {
        "name": "asset.ownership",
        "founded": True,
    },
    {
        "name": "asset.ownership_SYMBLE_LOVE",
        "founded": False,
    },
]


def main():
    process = psutil.Process(os.getpid())

    rul_service = RuleService()
    print(f"RAM process: {process.memory_info().rss / 1024**3:.2f} GB")
    print()

    # ============
    # TEST RULE RETRIEVAL SERVICE
    # ============
    print("Testing rule retrieval service...")
    for rule_kind in mock_rule_kinds:
        try:
            retrieved_rule_kind = rul_service.find_by_rule_kind(rule_kind["name"])
            print(f"Rule kind '{rule_kind['name']}' found: {retrieved_rule_kind}")
        except Exception as e:
            if rule_kind["founded"]:
                print(
                    f"Error: Rule kind '{rule_kind['name']}' should be found but was not."
                )

    for rule_effect in mock_rule_effects:
        try:
            retrieved_rule_effect = rul_service.find_by_rule_effect(rule_effect["name"])
            print(f"Rule effect '{rule_effect['name']}' found: {retrieved_rule_effect}")
        except Exception as e:
            if rule_effect["founded"]:
                print(
                    f"Error: Rule effect '{rule_effect['name']}' should be found but was not."
                )

    for rule_predicate in mock_rule_predicates:
        try:
            retrieved_rule_predicate = rul_service.find_by_rule_predicate(
                rule_predicate["name"]
            )
            print(
                f"Rule predicate '{rule_predicate['name']}' found: {retrieved_rule_predicate}"
            )
        except Exception as e:
            if rule_predicate["founded"]:
                print(
                    f"Error: Rule predicate '{rule_predicate['name']}' should be found but was not."
                )

    # ============
    # TEST RULE RETRIEVAL SERVICE
    # ============
    print("\nTest rule retrieval with relevant laws from test_retrieval_result.json")
    relevant_laws = FileUtil.load_json_file(
        file_path=BACKEND_DIR / "scripts" / "test_retrieval_result.json"
    )["relevant_laws"]

    rules = rul_service.retrieve_rules(relevant_laws=relevant_laws)

    print(f"Retrieved {len(rules)} rules.")
    print(f"RAM process: {process.memory_info().rss / 1024**3:.2f} GB")
    print()


if __name__ == "__main__":
    main()
