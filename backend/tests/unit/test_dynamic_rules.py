import pytest

from app.rules.base import Claim
from app.rules.cross_doc_value_mismatch import CrossDocValueMismatchRule
from app.rules.dynamic_rule import (
    DynamicRule,
    DynamicRuleDefinition,
    parse_rule_document,
    serialize_rule_document,
)
from app.rules.evidence_expired import EvidenceExpiredRule
from app.rules.low_confidence_extraction import LowConfidenceExtractionRule


def test_dynamic_ratio_threshold_land_area_per_intake_seat():
    spec = DynamicRuleDefinition(
        rule_type="ratio_threshold",
        numerator_key="land_area",
        denominator_key="intake_capacity",
        operator=">=",
        threshold=0.02,
        unit_label="acres/seat",
    )
    rule = DynamicRule(
        rule_code="MIN_LAND_PER_SEAT",
        name="Minimum Land Area per Intake Seat",
        description="Checks land area per seat",
        version="1.0",
        severity="High",
        spec=spec,
    )

    # 7.50 / 420 = 0.01786 < 0.02 -> fires
    claims = [
        Claim(1, 1, "AICTE.pdf", "aicte_approval", 1, "land_area", "7.50 Acres", "7.50 acres", 0.98, None, False),
        Claim(2, 1, "AICTE.pdf", "aicte_approval", 1, "intake_capacity", "420", "420", 0.98, None, False),
    ]
    findings = rule.evaluate(claims, {})
    assert len(findings) == 1
    assert findings[0].rule_code == "MIN_LAND_PER_SEAT"
    assert findings[0].severity == "High"

    # 10.00 / 420 = 0.0238 >= 0.02 -> compliant
    claims_ok = [
        Claim(1, 1, "AICTE.pdf", "aicte_approval", 1, "land_area", "10.00 Acres", "10.00 acres", 0.98, None, False),
        Claim(2, 1, "AICTE.pdf", "aicte_approval", 1, "intake_capacity", "420", "420", 0.98, None, False),
    ]
    assert rule.evaluate(claims_ok, {}) == []


def test_dynamic_numeric_threshold_with_unit_conversion():
    spec = DynamicRuleDefinition(
        rule_type="numeric_threshold",
        field_key="land_area",
        operator=">=",
        threshold=2.5,
        unit_label="Acres",
    )
    rule = DynamicRule(
        rule_code="MIN_CAMPUS_LAND",
        name="Min Campus Land",
        description="Checks minimum acres",
        version="1.0",
        severity="High",
        spec=spec,
    )

    # 4046.86 sq.meters == ~1.0 Acre < 2.5 Acres -> fires
    claims = [
        Claim(1, 1, "Land.pdf", "land_certificate", 1, "land_area", "4046.86 sq.meters", "4046.86 sq.meters", 0.95, None, False),
    ]
    findings = rule.evaluate(claims, {})
    assert len(findings) == 1


def test_dynamic_validity_window_and_required_field_rules():
    win_rule = DynamicRule(
        rule_code="MIN_VALID_WINDOW",
        name="Min Validity Window",
        description="Requires >= 365 days span and >= 90 days remaining",
        version="1.0",
        severity="Medium",
        spec=DynamicRuleDefinition(
            rule_type="validity_window",
            min_days=365,
            min_remaining_days=90,
        ),
    )

    claims = [
        Claim(1, 1, "NOC.pdf", "fire_safety_noc", 1, "issue_date", "01/01/2025", "2025-01-01", 0.95, None, False),
        Claim(2, 1, "NOC.pdf", "fire_safety_noc", 1, "valid_until", "30/06/2025", "2025-06-30", 0.95, None, False),
    ]
    # Span is 180 days (< 365) and remaining from 2025-06-01 is 29 days (< 90) -> 2 findings
    findings = win_rule.evaluate(claims, {"review_date": "2025-06-01"})
    assert len(findings) == 2

    req_rule = DynamicRule(
        rule_code="AICTE_ID_FORMAT",
        name="AICTE ID Format",
        description="Format check",
        version="1.0",
        severity="Medium",
        spec=DynamicRuleDefinition(
            rule_type="required_field",
            doc_type="aicte_approval",
            field_key="institution_id",
            regex_pattern=r"^\d+-\d+$",
        ),
    )
    bad_id = [
        Claim(3, 2, "AICTE.pdf", "aicte_approval", 1, "institution_id", "ABC/INVALID", "ABC/INVALID", 0.95, None, False),
    ]
    assert len(req_rule.evaluate(bad_id, {})) == 1
    good_id = [
        Claim(3, 2, "AICTE.pdf", "aicte_approval", 1, "institution_id", "1-98746210", "1-98746210", 0.95, None, False),
    ]
    assert req_rule.evaluate(good_id, {}) == []


def test_yaml_and_json_rule_roundtrip_and_validation():
    yaml_text = """
rule_code: MIN_LAND_PER_SEAT
name: Minimum Land Area per Seat
description: Ensures campus acreage per intake seat
version: "1.0"
severity: High
parameters:
  rule_type: ratio_threshold
  numerator_key: land_area
  denominator_key: intake_capacity
  operator: ">="
  threshold: 0.02
"""
    parsed = parse_rule_document(yaml_text, "yaml")
    spec = DynamicRuleDefinition.model_validate(parsed["parameters"])
    assert spec.threshold == 0.02

    as_json = serialize_rule_document(parsed, "json")
    reparsed = parse_rule_document(as_json, "json")
    assert reparsed["rule_code"] == "MIN_LAND_PER_SEAT"

    with pytest.raises(ValueError):
        DynamicRuleDefinition(rule_type="ratio_threshold", numerator_key="land_area")


def test_builtin_rules_honor_dynamic_rule_parameters():
    # 1. EvidenceExpiredRule with min_remaining_days=60
    exp_rule = EvidenceExpiredRule()
    valid_claim = [
        Claim(1, 1, "Cert.pdf", "general", 1, "valid_until", "15/06/2025", "2025-06-15", 0.95, None, False)
    ]
    # Not expired by default (min_remaining_days=0)
    assert exp_rule.evaluate(valid_claim, {"review_date": "2025-06-01"}) == []
    # Fires when officer sets min_remaining_days=60
    assert len(
        exp_rule.evaluate(
            valid_claim,
            {
                "review_date": "2025-06-01",
                "rule_parameters": {"EVIDENCE_EXPIRED": {"min_remaining_days": 60}},
            },
        )
    ) == 1

    # 2. LowConfidenceExtractionRule with custom min_confidence=0.80
    lc_rule = LowConfidenceExtractionRule()
    c = [Claim(1, 1, "Doc.pdf", "general", 1, "institution_name", "ABC Inst", "abc inst", 0.72, None, False)]
    assert lc_rule.evaluate(c, {}) == []
    assert len(
        lc_rule.evaluate(c, {"rule_parameters": {"LOW_CONFIDENCE_EXTRACTION": {"min_confidence": 0.80}}})
    ) == 1

    # 3. CrossDocValueMismatchRule with lowered fuzzy_match_threshold=50.0
    cd_rule = CrossDocValueMismatchRule()
    name_claims = [
        Claim(1, 1, "A.pdf", "general", 1, "institution_name", "Delhi Institute of Technology", "delhi institute of technology", 0.95, None, False),
        Claim(2, 2, "B.pdf", "general", 1, "institution_name", "Delhi College of Technology", "delhi college of technology", 0.95, None, False),
    ]
    assert len(cd_rule.evaluate(name_claims, {})) == 1
    assert (
        cd_rule.evaluate(
            name_claims,
            {"rule_parameters": {"CROSS_DOC_VALUE_MISMATCH": {"fuzzy_match_threshold": 50.0}}},
        )
        == []
    )
