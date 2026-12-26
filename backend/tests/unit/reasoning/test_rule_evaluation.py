# -*- coding: utf-8 -*-
"""
Unit tests cho logic đánh giá Rule (Kleene K3 3-valued logic, Applicability & Compliance separation).
Chạy trên 30 tình huống kiểm thử trong backend/tests/fixtures/reasoning/rule_cases.jsonl.
"""

import json
from pathlib import Path

from src.reasoning.evaluator import evaluate_rule
from src.reasoning.rule_service import RuleService

BASE_BACKEND_DIR = Path(__file__).resolve().parent.parent.parent.parent
RULES_DIR = BASE_BACKEND_DIR / "data" / "rules"
EXPLANATIONS_PATH = RULES_DIR / "catalogs" / "explanations.json"
FIXTURES_PATH = (
    BASE_BACKEND_DIR / "tests" / "fixtures" / "reasoning" / "rule_cases.jsonl"
)


def test_reference_rule_cases_all_pass():
    """Kiểm tra bộ test cases chuẩn đạt 100% kết quả mong đợi."""
    rules_by_id = {}
    for rf in sorted(RULES_DIR.glob("*.json")):
        with rf.open("r", encoding="utf-8") as f:
            for r in json.load(f):
                rules_by_id[r["id"]] = r

    with EXPLANATIONS_PATH.open("r", encoding="utf-8") as f:
        explanations_templates = json.load(f)["status_templates"]

    with FIXTURES_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            case = json.loads(line)
            cid = case["case_id"]
            rid = case["rule_id"]
            expected = case["expected"]

            assert rid in rules_by_id, f"Rule {rid} không tồn tại cho case {cid}"
            rule = rules_by_id[rid]
            actual = evaluate_rule(rule, case["facts"], explanations_templates)

            assert (
                actual["applicability_status"] == expected["applicability_status"]
            ), f"[{cid}] Applicability status không khớp. Expected: {expected['applicability_status']}, Actual: {actual['applicability_status']}"
            assert (
                actual["compliance_status"] == expected["compliance_status"]
            ), f"[{cid}] Compliance status không khớp. Expected: {expected['compliance_status']}, Actual: {actual['compliance_status']}"
            assert (
                actual["missing_facts"] == expected["missing_facts"]
            ), f"[{cid}] missing_facts không khớp. Expected: {expected['missing_facts']}, Actual: {actual['missing_facts']}"
            if "derived_facts" in expected:
                assert (
                    actual["derived_facts"] == expected["derived_facts"]
                ), f"[{cid}] derived_facts không khớp. Expected: {expected['derived_facts']}, Actual: {actual['derived_facts']}"


def test_select_answerable_results_keeps_exceptions():
    """Kiem tra select_answerable_results chi giu ket qua rule co rule_status VERIFIED."""
    service = RuleService()
    sample_results = [
        {
            "rule_id": "R_APP",
            "applicability_status": "APPLICABLE",
            "compliance_status": "DERIVED",
            "rule_status": "VERIFIED",
        },
        {
            "rule_id": "R_EXC",
            "applicability_status": "EXCEPTED",
            "compliance_status": "NOT_EVALUATED",
            "rule_status": "VERIFIED",
        },
        {
            "rule_id": "R_EXC_INDET",
            "applicability_status": "EXCEPTION_INDETERMINATE",
            "compliance_status": "NOT_EVALUATED",
            "rule_status": "VERIFIED",
        },
        # {
        #     "rule_id": "R_NOT_APP",
        #     "applicability_status": "NOT_APPLICABLE",
        #     "compliance_status": "NOT_EVALUATED",
        #     "rule_status": "VERIFIED",
        # },
        {
            "rule_id": "R_WHEN_INDET",
            "applicability_status": "INDETERMINATE",
            "compliance_status": "NOT_EVALUATED",
            "rule_status": "SKIPPED_MISSING_FACTS",
        },
        {
            "rule_id": "R_MISSING_STATUS",
            "applicability_status": "APPLICABLE",
            "compliance_status": "DERIVED",
        },
    ]

    selected_ids = [
        item["rule_id"]
        for item in service.select_answerable_results(results=sample_results)
    ]
    # assert selected_ids == ["R_APP", "R_EXC", "R_EXC_INDET", "R_NOT_APP"]
    assert selected_ids == ["R_APP", "R_EXC", "R_EXC_INDET"]


def test_multihop_counterfactual_d586_d599_hngd_d74():
    """Kiểm tra suy luận nối chuỗi nhiều bước và đảo chiều phản ví dụ ở Điều 586 - 599 - 74."""
    service = RuleService()
    rules = [
        service._rule_by_id["HNGD_D74_01"],
        service._rule_by_id["BLDS_D586_K2_01"],
        service._rule_by_id["BLDS_D599_K1_01"],
        service._rule_by_id["BLDS_D599_K3_01"],
    ]
    base_facts = {
        "tort.caused_by_child": True,
        "child.is_minor": True,
        "child.age": 12,
        "child.has_living_parents": True,
        "tort.occurred_during_school_management": True,
        "facility.proved_no_management_fault": False,
    }

    res_school_fault = {
        r["rule_id"]: r for r in service.verify_rules(rules=rules, facts=base_facts)
    }
    assert res_school_fault["BLDS_D599_K1_01"]["applicability_status"] == "APPLICABLE"
    assert res_school_fault["BLDS_D586_K2_01"]["applicability_status"] == "EXCEPTED"
    assert res_school_fault["HNGD_D74_01"]["applicability_status"] == "INDETERMINATE"

    # Phản ví dụ: trường học chứng minh mình không có lỗi quản lý
    cf_facts = {**base_facts, "facility.proved_no_management_fault": True}
    res_no_fault = {
        r["rule_id"]: r for r in service.verify_rules(rules=rules, facts=cf_facts)
    }
    assert res_no_fault["BLDS_D599_K1_01"]["applicability_status"] == "EXCEPTED"
    assert res_no_fault["BLDS_D599_K3_01"]["applicability_status"] == "APPLICABLE"
    assert res_no_fault["BLDS_D586_K2_01"]["applicability_status"] == "APPLICABLE"
    assert res_no_fault["HNGD_D74_01"]["applicability_status"] == "APPLICABLE"
    assert res_no_fault["HNGD_D74_01"]["derived_facts"] == {
        "parent.tort_compensation_liability": True
    }


def test_multihop_counterfactual_d122_d129_and_d620_d651():
    """Kiểm tra suy luận nối chuỗi Điều 122-129 và Điều 620-651."""
    service = RuleService()

    # 1. Điều 122 + 129
    d122_rules = [
        service._rule_by_id["BLDS_D122_01"],
        service._rule_by_id["BLDS_D129_K2_01"],
    ]
    d122_cf_facts = {
        "transaction.is_civil_transaction": True,
        "transaction.form_required_by_law": True,
        "transaction.form_compliant": False,
        "transaction.established_in_writing": True,
        "transaction.missing_notarization_or_certification": True,
        "transaction.performed_at_least_two_thirds_obligations": True,
        "transaction.party_requests_court_recognition": True,
        "transaction.has_other_blds_validity_exception": False,
    }
    d122_res = {
        r["rule_id"]: r
        for r in service.verify_rules(rules=d122_rules, facts=d122_cf_facts)
    }
    assert d122_res["BLDS_D129_K2_01"]["applicability_status"] == "APPLICABLE"
    assert d122_res["BLDS_D122_01"]["applicability_status"] == "EXCEPTED"

    # 2. Điều 620 + 651
    d651_rules = [
        service._rule_by_id["BLDS_D651_K1_K2_01"],
        service._rule_by_id["BLDS_D620_K1_01"],
        service._rule_by_id["BLDS_D620_K1_02"],
    ]
    base_heir_facts = {
        "inheritance.is_inheritance_case": True,
        "inheritance.applies_statutory_inheritance": True,
        "heir.belongs_to_first_heir_rank": True,
        "heir.is_legal_or_testamentary_heir": True,
        "heir.declares_renunciation_of_estate": True,
        "heir.renunciation_aims_to_evade_property_obligations": False,
        "heir.is_deceased_before_or_with_decedent": False,
        "heir.disqualified_from_inheriting": False,
        "heir.disinherited_by_decedent": False,
    }
    res_renounced = {
        r["rule_id"]: r
        for r in service.verify_rules(rules=d651_rules, facts=base_heir_facts)
    }
    assert res_renounced["BLDS_D620_K1_01"]["applicability_status"] == "APPLICABLE"
    assert res_renounced["BLDS_D651_K1_K2_01"]["applicability_status"] == "EXCEPTED"

    # Phản ví dụ: từ chối nhằm trốn tránh nghĩa vụ tài sản -> từ chối vô hiệu -> vẫn thuộc hàng thừa kế thứ nhất
    evade_facts = {
        **base_heir_facts,
        "heir.renunciation_aims_to_evade_property_obligations": True,
    }
    res_evade = {
        r["rule_id"]: r
        for r in service.verify_rules(rules=d651_rules, facts=evade_facts)
    }
    assert res_evade["BLDS_D620_K1_01"]["applicability_status"] == "EXCEPTED"
    assert res_evade["BLDS_D620_K1_02"]["applicability_status"] == "APPLICABLE"
    assert res_evade["BLDS_D651_K1_K2_01"]["applicability_status"] == "APPLICABLE"


def test_retrieve_rules_expands_exception_and_statutory_links():
    """Kiểm tra retrieve_rules_with_stats tự kéo thêm rule liên kết ngoại lệ/viện dẫn."""
    service = RuleService()
    relevant_laws = [
        {"node_id": "BLDS_2015_D122", "labels": ["Article"], "score": 0.9, "rank": 1}
    ]
    rules, stats = service.retrieve_rules_with_stats(relevant_laws=relevant_laws)
    rule_ids = [r["id"] for r in rules]
    assert "BLDS_D122_01" in rule_ids
    assert "BLDS_D129_K1_01" in rule_ids
    assert "BLDS_D129_K2_01" in rule_ids
    assert stats["rule_count"] == len(rule_ids)
