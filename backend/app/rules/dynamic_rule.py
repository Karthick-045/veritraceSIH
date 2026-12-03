from __future__ import annotations

from datetime import datetime
import json
import re
from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator
import yaml

from app.rules.base import Claim, EvaluatedFinding, Rule

SUPPORTED_OPERATORS = (">=", "<=", ">", "<", "==", "!=")


class DynamicRuleDefinition(BaseModel):
    rule_type: Literal["ratio_threshold", "numeric_threshold", "validity_window", "required_field"]
    doc_type: str | None = Field(default=None, description="Optional document doc_type filter (e.g. aicte_approval)")

    # ratio_threshold fields (e.g. minimum land_area per intake_capacity seat)
    numerator_key: str | None = None
    denominator_key: str | None = None
    scale_factor: float = Field(default=1.0, gt=0.0, description="Multiplier applied to ratio (e.g. 4046.86 for acres->sq.m)")

    # numeric_threshold fields
    field_key: str | None = None
    operator: Literal[">=", "<=", ">", "<", "==", "!="] = ">="
    threshold: float | None = None
    unit_label: str = ""

    # validity_window fields
    start_key: str = "issue_date"
    end_key: str = "valid_until"
    min_days: int | None = None
    max_days: int | None = None
    min_remaining_days: int | None = None

    # required_field / pattern_match fields
    regex_pattern: str | None = None

    @model_validator(mode="after")
    def validate_required_fields_per_type(self) -> "DynamicRuleDefinition":
        if self.rule_type == "ratio_threshold":
            if not self.numerator_key or not self.denominator_key:
                raise ValueError("ratio_threshold requires both numerator_key and denominator_key")
            if self.threshold is None:
                raise ValueError("ratio_threshold requires threshold")
        elif self.rule_type == "numeric_threshold":
            if not self.field_key:
                raise ValueError("numeric_threshold requires field_key")
            if self.threshold is None:
                raise ValueError("numeric_threshold requires threshold")
        elif self.rule_type == "validity_window":
            if self.min_days is None and self.max_days is None and self.min_remaining_days is None:
                raise ValueError("validity_window requires at least one of min_days, max_days, or min_remaining_days")
        elif self.rule_type == "required_field":
            if not self.field_key:
                raise ValueError("required_field requires field_key")
            if self.regex_pattern:
                try:
                    re.compile(self.regex_pattern)
                except re.error as exc:
                    raise ValueError(f"Invalid regex_pattern: {exc}") from exc
        return self


def _extract_number(value: str | None, target_unit_hint: str = "") -> float | None:
    if not value:
        return None
    m = re.search(r"(-?\d+(?:\.\d+)?)", str(value).replace(",", ""))
    if not m:
        return None
    num = float(m.group(1))

    # Normalize area units when comparing acres / sq.m / sq.ft if hint specifies unit
    lower = str(value).lower()
    hint = target_unit_hint.lower()
    if "sq" in hint and "m" in hint:
        if "acre" in lower:
            num *= 4046.8564
        elif "sq.ft" in lower or "sq ft" in lower:
            num *= 0.092903
    elif "acre" in hint:
        if "sq.m" in lower or "sq m" in lower or "sqm" in lower or "sq.meters" in lower:
            num /= 4046.8564
        elif "sq.ft" in lower or "sq ft" in lower:
            num /= 43560.0
    return num


def _compare(lhs: float, op: str, rhs: float) -> bool:
    if op == ">=":
        return lhs >= rhs
    if op == "<=":
        return lhs <= rhs
    if op == ">":
        return lhs > rhs
    if op == "<":
        return lhs < rhs
    if op == "==":
        return abs(lhs - rhs) <= 1e-9
    if op == "!=":
        return abs(lhs - rhs) > 1e-9
    return False


def _parse_iso_date(val: Any) -> datetime | None:
    if isinstance(val, datetime):
        return val
    if not val:
        return None
    try:
        return datetime.strptime(str(val)[:10], "%Y-%m-%d")
    except ValueError:
        return None


def parse_rule_document(content: str, fmt: str = "yaml") -> dict[str, Any]:
    """Parses JSON or YAML rule configuration text into a validated dictionary."""
    fmt_lower = fmt.lower().strip()
    if fmt_lower == "json":
        parsed = json.loads(content)
    elif fmt_lower in ("yaml", "yml"):
        parsed = yaml.safe_load(content)
    else:
        raise ValueError(f"Unsupported format '{fmt}'. Expected 'json' or 'yaml'.")

    if not isinstance(parsed, dict):
        raise ValueError("Rule definition must parse to a JSON/YAML object.")
    return parsed


def serialize_rule_document(rule_dict: dict[str, Any], fmt: str = "yaml") -> str:
    fmt_lower = fmt.lower().strip()
    if fmt_lower == "json":
        return json.dumps(rule_dict, indent=2)
    if fmt_lower in ("yaml", "yml"):
        return yaml.safe_dump(rule_dict, sort_keys=False, allow_unicode=True)
    raise ValueError(f"Unsupported format '{fmt}'. Expected 'json' or 'yaml'.")


class DynamicRule(Rule):
    """Evaluates officer-defined declarative rules stored as JSON/YAML in ValidationRule.parameters."""

    def __init__(
        self,
        rule_code: str,
        name: str,
        description: str,
        version: str,
        severity: str,
        spec: DynamicRuleDefinition,
    ):
        self.rule_code = rule_code
        self.name = name
        self.description = description
        self.version = version
        self.severity = severity
        self.spec = spec

    @classmethod
    def from_db_rule(cls, db_rule: Any) -> "DynamicRule | None":
        params = getattr(db_rule, "parameters", None)
        if not isinstance(params, dict) or "rule_type" not in params:
            return None
        spec = DynamicRuleDefinition.model_validate(params)
        return cls(
            rule_code=db_rule.rule_code,
            name=db_rule.name,
            description=db_rule.description,
            version=db_rule.version,
            severity=db_rule.severity,
            spec=spec,
        )

    def _filter_claims(self, claims: list[Claim], key: str) -> list[Claim]:
        filtered = [c for c in claims if c.key == key]
        if self.spec.doc_type:
            filtered = [c for c in filtered if c.doc_type == self.spec.doc_type]
        return filtered

    def evaluate(self, claims: list[Claim], case_context: dict[str, Any]) -> list[EvaluatedFinding]:
        spec = self.spec
        findings: list[EvaluatedFinding] = []

        if spec.rule_type == "ratio_threshold":
            num_claims = [c for c in self._filter_claims(claims, spec.numerator_key or "") if c.usable]
            den_claims = [c for c in self._filter_claims(claims, spec.denominator_key or "") if c.usable]
            if not num_claims or not den_claims:
                return findings

            num_c = num_claims[0]
            den_c = den_claims[0]
            num_val = _extract_number(num_c.normalized or num_c.raw, spec.unit_label)
            den_val = _extract_number(den_c.normalized or den_c.raw)
            if num_val is None or den_val is None or den_val <= 0 or spec.threshold is None:
                return findings

            ratio = (num_val / den_val) * spec.scale_factor
            if not _compare(ratio, spec.operator, spec.threshold):
                unit_suffix = f" {spec.unit_label}".rstrip() if spec.unit_label else ""
                findings.append(
                    EvaluatedFinding(
                        rule_code=self.rule_code,
                        rule_version=self.version,
                        severity=self.severity,
                        title=f"{self.name}: Threshold Not Met",
                        explanation=(
                            f"Computed {spec.numerator_key} / {spec.denominator_key} ratio is "
                            f"{ratio:.4f}{unit_suffix} ({num_c.raw} across {den_c.raw}), which does not satisfy "
                            f"policy requirement {spec.operator} {spec.threshold}{unit_suffix}."
                        ),
                        uncertainty_note="Dynamic policy threshold check; reviewer verification required.",
                        evidence=[
                            num_c.as_evidence("numerator_claim"),
                            den_c.as_evidence("denominator_claim"),
                        ],
                    )
                )

        elif spec.rule_type == "numeric_threshold":
            target_claims = [c for c in self._filter_claims(claims, spec.field_key or "") if c.usable]
            for c in target_claims:
                val = _extract_number(c.normalized or c.raw, spec.unit_label)
                if val is None or spec.threshold is None:
                    continue
                if not _compare(val, spec.operator, spec.threshold):
                    unit_suffix = f" {spec.unit_label}".rstrip() if spec.unit_label else ""
                    findings.append(
                        EvaluatedFinding(
                            rule_code=self.rule_code,
                            rule_version=self.version,
                            severity=self.severity,
                            title=f"{self.name}: Value Outside Allowed Threshold",
                            explanation=(
                                f"In {c.doc_name} (Page {c.page_number}), '{c.key}' value '{c.raw}' "
                                f"(evaluated as {val:.2f}{unit_suffix}) does not satisfy policy condition "
                                f"{spec.operator} {spec.threshold}{unit_suffix}."
                            ),
                            uncertainty_note="Dynamic policy threshold check; reviewer verification required.",
                            evidence=[c.as_evidence("threshold_claim")],
                        )
                    )

        elif spec.rule_type == "validity_window":
            start_claims = [c for c in self._filter_claims(claims, spec.start_key) if c.usable]
            end_claims = [c for c in self._filter_claims(claims, spec.end_key) if c.usable]

            # 1. Issued -> Valid Until duration window check within same document
            if spec.min_days is not None or spec.max_days is not None:
                by_doc: dict[int, dict[str, Claim]] = {}
                for c in start_claims:
                    by_doc.setdefault(c.doc_id, {})["start"] = c
                for c in end_claims:
                    by_doc.setdefault(c.doc_id, {})["end"] = c

                for pair in by_doc.values():
                    if "start" not in pair or "end" not in pair:
                        continue
                    dt_start = _parse_iso_date(pair["start"].normalized)
                    dt_end = _parse_iso_date(pair["end"].normalized)
                    if not dt_start or not dt_end:
                        continue
                    duration_days = (dt_end - dt_start).days
                    if spec.min_days is not None and duration_days < spec.min_days:
                        findings.append(
                            EvaluatedFinding(
                                rule_code=self.rule_code,
                                rule_version=self.version,
                                severity=self.severity,
                                title=f"{self.name}: Validity Duration Below Minimum",
                                explanation=(
                                    f"In {pair['end'].doc_name}, validity window from {pair['start'].raw} to "
                                    f"{pair['end'].raw} spans {duration_days} days, below minimum {spec.min_days} days."
                                ),
                                uncertainty_note="Dynamic validity window check; reviewer verification required.",
                                evidence=[
                                    pair["start"].as_evidence("window_start"),
                                    pair["end"].as_evidence("window_end"),
                                ],
                            )
                        )
                    elif spec.max_days is not None and duration_days > spec.max_days:
                        findings.append(
                            EvaluatedFinding(
                                rule_code=self.rule_code,
                                rule_version=self.version,
                                severity=self.severity,
                                title=f"{self.name}: Validity Duration Exceeds Maximum",
                                explanation=(
                                    f"In {pair['end'].doc_name}, validity window from {pair['start'].raw} to "
                                    f"{pair['end'].raw} spans {duration_days} days, exceeding maximum {spec.max_days} days."
                                ),
                                uncertainty_note="Dynamic validity window check; reviewer verification required.",
                                evidence=[
                                    pair["start"].as_evidence("window_start"),
                                    pair["end"].as_evidence("window_end"),
                                ],
                            )
                        )

            # 2. Remaining validity relative to case review_date
            if spec.min_remaining_days is not None:
                review_dt = _parse_iso_date(case_context.get("review_date"))
                if review_dt:
                    for c in end_claims:
                        dt_end = _parse_iso_date(c.normalized)
                        if not dt_end:
                            continue
                        remaining_days = (dt_end - review_dt).days
                        if remaining_days < spec.min_remaining_days:
                            findings.append(
                                EvaluatedFinding(
                                    rule_code=self.rule_code,
                                    rule_version=self.version,
                                    severity=self.severity,
                                    title=f"{self.name}: Insufficient Remaining Validity Window",
                                    explanation=(
                                        f"In {c.doc_name}, expiry '{c.raw}' leaves {remaining_days} days from "
                                        f"review date {review_dt.strftime('%Y-%m-%d')}, below required "
                                        f"{spec.min_remaining_days} days."
                                    ),
                                    uncertainty_note="Dynamic validity window check; reviewer verification required.",
                                    evidence=[c.as_evidence("remaining_validity")],
                                )
                            )

        elif spec.rule_type == "required_field":
            matching = self._filter_claims(claims, spec.field_key or "")
            if not matching:
                if claims:
                    ref_doc = claims[0]
                    findings.append(
                        EvaluatedFinding(
                            rule_code=self.rule_code,
                            rule_version=self.version,
                            severity=self.severity,
                            title=f"{self.name}: Required Claim Missing",
                            explanation=(
                                f"Required field '{spec.field_key}' was not extracted"
                                + (f" for doc_type '{spec.doc_type}'." if spec.doc_type else " in bundle.")
                            ),
                            uncertainty_note="Dynamic completeness check; reviewer verification required.",
                            evidence=[
                                {
                                    "source_label": "missing_field",
                                    "document_id": ref_doc.doc_id,
                                    "document_name": ref_doc.doc_name,
                                    "page_number": 1,
                                    "field_key": spec.field_key or "",
                                    "raw_value": "MISSING",
                                    "normalized_value": None,
                                    "bbox": None,
                                }
                            ],
                        )
                    )
            elif spec.regex_pattern:
                pat = re.compile(spec.regex_pattern)
                for c in matching:
                    if not pat.match(c.raw.strip()):
                        findings.append(
                            EvaluatedFinding(
                                rule_code=self.rule_code,
                                rule_version=self.version,
                                severity=self.severity,
                                title=f"{self.name}: Pattern Mismatch",
                                explanation=(
                                    f"In {c.doc_name}, field '{c.key}' value '{c.raw}' does not match "
                                    f"required pattern '{spec.regex_pattern}'."
                                ),
                                uncertainty_note="Dynamic format rule check; reviewer verification required.",
                                evidence=[c.as_evidence("pattern_mismatch")],
                            )
                        )

        return findings
