import time
import hashlib
import json
from datetime import datetime, timezone
from typing import Any
from sqlalchemy.orm import Session
from app.models.models import (
    ApplicationCase, Document, ExtractedField,
    ValidationRule, AnalysisRun, Finding, FindingEvidence, AuditEvent
)
from app.rules.base import Claim, EvaluatedFinding, Rule
from app.rules.dynamic_rule import DynamicRule
from app.rules.registry import RULE_REGISTRY

class RuleEngine:
    @staticmethod
    def build_claims(docs: list[Document], fields: list[ExtractedField]) -> list[Claim]:
        doc_map = {d.id: d for d in docs}
        claims: list[Claim] = []
        for field in fields:
            document = doc_map.get(field.document_id)
            claims.append(Claim(
                field_id=field.id,
                doc_id=field.document_id,
                doc_name=document.original_filename if document else f"Doc #{field.document_id}",
                doc_type=document.doc_type if document else "unknown",
                page_number=field.page_number,
                key=field.field_key,
                raw=field.raw_value,
                normalized=field.normalized_value,
                confidence=field.confidence,
                bbox=field.bbox,
                is_ambiguous=field.is_ambiguous
            ))
        return claims

    @staticmethod
    def build_dynamic_rules(db_rules: list[ValidationRule]) -> dict[str, Rule]:
        dynamic_rules: dict[str, Rule] = {}
        for db_rule in db_rules:
            if db_rule.rule_code in RULE_REGISTRY:
                continue
            try:
                dyn = DynamicRule.from_db_rule(db_rule)
                if dyn is not None:
                    dynamic_rules[db_rule.rule_code] = dyn
            except Exception:
                continue
        return dynamic_rules

    @staticmethod
    def evaluate_claims(
        claims: list[Claim],
        case_context: dict,
        rule_codes: list[str] | set[str],
        dynamic_rules: dict[str, Rule] | None = None,
    ) -> list[EvaluatedFinding]:
        findings: list[EvaluatedFinding] = []
        custom_map = dynamic_rules or {}
        for rule_code in sorted(rule_codes):
            rule_instance = RULE_REGISTRY.get(rule_code) or custom_map.get(rule_code)
            if rule_instance:
                findings.extend(rule_instance.evaluate(claims, case_context))
        return findings

    @staticmethod
    def compute_input_hash(
        docs: list[Document],
        fields: list[ExtractedField],
        rule_versions: dict[str, str],
        rule_parameters: dict[str, Any] | None = None,
    ) -> str:
        tokens = []
        for d in sorted(docs, key=lambda x: x.id):
            tokens.append(f"doc:{d.id}:{d.sha256_hash}:{getattr(d, 'integrity_status', 'pending')}")
        for f in sorted(fields, key=lambda x: x.id):
            tokens.append(f"field:{f.id}:{f.field_key}:{f.raw_value}:{f.normalized_value}:{f.confidence}")
        params_map = rule_parameters or {}
        for r_code in sorted(rule_versions.keys()):
            param_sig = json.dumps(params_map.get(r_code) or {}, sort_keys=True)
            tokens.append(f"rule:{r_code}:{rule_versions[r_code]}:{param_sig}")
        raw_str = "|".join(tokens)
        return hashlib.sha256(raw_str.encode("utf-8")).hexdigest()

    @staticmethod
    def execute_analysis(db: Session, case_id: int, user_id: int | None = None) -> AnalysisRun:
        start_time = time.time()
        case = db.query(ApplicationCase).filter(ApplicationCase.id == case_id).first()
        if not case:
            raise ValueError(f"Case {case_id} not found")

        docs = db.query(Document).filter(Document.case_id == case_id).all()
        fields = db.query(ExtractedField).filter(ExtractedField.case_id == case_id).all()

        # Get active rules from DB or fallback to registry
        db_rules = db.query(ValidationRule).filter(ValidationRule.is_active == True).all()
        if db_rules:
            active_rule_codes = {r.rule_code: r.version for r in db_rules}
            rule_parameters = {r.rule_code: r.parameters for r in db_rules if r.parameters}
            dynamic_rules = RuleEngine.build_dynamic_rules(db_rules)
        else:
            active_rule_codes = {code: r.version for code, r in RULE_REGISTRY.items()}
            rule_parameters = {}
            dynamic_rules = {}

        input_hash = RuleEngine.compute_input_hash(docs, fields, active_rule_codes, rule_parameters=rule_parameters)

        # Idempotency check: if identical input hash already ran, return it
        existing_run = db.query(AnalysisRun).filter(
            AnalysisRun.case_id == case_id,
            AnalysisRun.input_hash == input_hash
        ).first()

        if existing_run and existing_run.status == "completed":
            return existing_run

        # Mark prior open findings as superseded so duplicate findings do not accumulate
        db.query(Finding).filter(
            Finding.case_id == case_id,
            Finding.reviewer_status == "pending"
        ).update({"superseded": True}, synchronize_session=False)

        # Create new AnalysisRun
        analysis_run = AnalysisRun(
            case_id=case_id,
            input_hash=input_hash,
            rule_versions=active_rule_codes,
            status="running",
            started_at=datetime.now(timezone.utc)
        )
        db.add(analysis_run)
        db.commit()
        db.refresh(analysis_run)

        claims = RuleEngine.build_claims(docs, fields)

        documents_integrity = []
        for d in docs:
            report = getattr(d, "integrity_report", None) or {}
            documents_integrity.append({
                "document_id": d.id,
                "document_name": d.original_filename,
                "sha256_hash": d.sha256_hash,
                "integrity_status": getattr(d, "integrity_status", "pending"),
                "signals": report.get("signals", []),
            })

        case_context = {
            "case_id": case.id,
            "case_number": case.case_number,
            "institution_name": case.institution_name,
            "review_date": case.review_date,
            "documents_integrity": documents_integrity,
            "rule_parameters": rule_parameters,
        }

        # Run each enabled rule (built-in + dynamic officer-defined rules)
        all_findings = []
        for res in RuleEngine.evaluate_claims(claims, case_context, active_rule_codes.keys(), dynamic_rules=dynamic_rules):
            finding = Finding(
                    case_id=case_id,
                    analysis_run_id=analysis_run.id,
                    rule_code=res.rule_code,
                    rule_version=res.rule_version,
                    severity=res.severity,
                    title=res.title,
                    explanation=res.explanation,
                    uncertainty_note=res.uncertainty_note,
                    system_status="open",
                    reviewer_status="pending",
                    superseded=False
            )
            db.add(finding)
            db.flush()

            for ev in res.evidence:
                f_evidence = FindingEvidence(
                    finding_id=finding.id,
                    source_label=ev.get("source_label", "evidence"),
                    document_id=ev.get("document_id"),
                    page_number=ev.get("page_number", 1),
                    field_id=ev.get("field_id"),
                    field_key=ev.get("field_key", ""),
                    raw_value=ev.get("raw_value", ""),
                    normalized_value=ev.get("normalized_value"),
                    bbox=ev.get("bbox"),
                    document_name=ev.get("document_name")
                )
                db.add(f_evidence)

            all_findings.append(finding)

        duration_ms = int((time.time() - start_time) * 1000)
        analysis_run.status = "completed"
        analysis_run.finished_at = datetime.now(timezone.utc)
        analysis_run.duration_ms = duration_ms

        case.status = "processed"
        db.commit()

        # Audit event
        audit = AuditEvent(
            case_id=case_id,
            user_id=user_id,
            event_type="ANALYSIS_EXECUTED",
            payload={
                "run_id": analysis_run.id,
                "input_hash": input_hash,
                "findings_count": len(all_findings),
                "duration_ms": duration_ms
            }
        )
        db.add(audit)
        db.commit()

        return analysis_run
