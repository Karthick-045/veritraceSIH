from __future__ import annotations

from collections import Counter
import json
from typing import TYPE_CHECKING, Any, Literal
from pydantic import BaseModel, Field

from app.core.config import settings

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


class ValueAlignmentItem(BaseModel):
    field_key: str
    current_value: str
    target_value: str
    source_document: str


class RemediationActionItem(BaseModel):
    priority: Literal["Critical", "High", "Medium", "Low"] = "Medium"
    target_document_id: int | None = None
    target_document_name: str
    recommended_action: Literal[
        "replace_document",
        "renew_certificate",
        "submit_clarification",
        "reverify_signature",
        "manual_officer_verification",
    ]
    plain_english_issue: str
    exact_fix_instructions: str
    values_to_align: list[ValueAlignmentItem] = Field(default_factory=list)
    related_finding_ids: list[int] = Field(default_factory=list)


class RemediationReportSchema(BaseModel):
    executive_summary: str
    overall_readiness: Literal[
        "ready_for_approval",
        "clarification_required",
        "reupload_required",
    ]
    action_items: list[RemediationActionItem] = Field(default_factory=list)
    applicant_deficiency_letter: str


class RemediationReportOut(RemediationReportSchema):
    case_id: int
    case_number: str
    institution_name: str
    generation_mode: Literal["llm_gemini", "deterministic_fallback"]
    findings_covered: int


_AUTHORITATIVE_DOC_PRIORITY = {
    "aicte_approval": 0,
    "land_certificate": 1,
    "fire_safety_noc": 2,
    "building_plan": 3,
    "general": 4,
}


def _choose_outlier_evidence(
    evidence_items: list[dict[str, Any]],
    case_institution_name: str,
    all_fields: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """
    For a multi-document conflict, determines which document is most likely the outlier
    that needs replacement/amendment vs. the authoritative reference document.
    """
    if len(evidence_items) < 2:
        return evidence_items[0], None

    ev_a, ev_b = evidence_items[0], evidence_items[1]
    field_key = ev_a.get("field_key", "")

    # 1. If comparing institution_name, prefer the value matching the registered case institution_name
    if field_key == "institution_name" and case_institution_name:
        target_low = case_institution_name.strip().lower()
        a_match = target_low in str(ev_a.get("raw_value", "")).lower() or target_low in str(
            ev_a.get("normalized_value", "")
        ).lower()
        b_match = target_low in str(ev_b.get("raw_value", "")).lower() or target_low in str(
            ev_b.get("normalized_value", "")
        ).lower()
        if a_match and not b_match:
            return ev_b, ev_a
        if b_match and not a_match:
            return ev_a, ev_b

    # 2. Check consensus count across all extracted fields for the same field_key
    norm_counts = Counter(
        str(f.get("normalized_value") or f.get("raw_value") or "").strip().lower()
        for f in all_fields
        if f.get("field_key") == field_key and (f.get("normalized_value") or f.get("raw_value"))
    )
    val_a = str(ev_a.get("normalized_value") or ev_a.get("raw_value") or "").strip().lower()
    val_b = str(ev_b.get("normalized_value") or ev_b.get("raw_value") or "").strip().lower()
    if norm_counts[val_a] > norm_counts[val_b]:
        return ev_b, ev_a
    if norm_counts[val_b] > norm_counts[val_a]:
        return ev_a, ev_b

    # 3. Prefer authoritative document type (e.g. aicte_approval over fire_safety_noc)
    doc_type_by_id = {f.get("document_id"): f.get("doc_type", "general") for f in all_fields}
    prio_a = _AUTHORITATIVE_DOC_PRIORITY.get(doc_type_by_id.get(ev_a.get("document_id"), "general"), 4)
    prio_b = _AUTHORITATIVE_DOC_PRIORITY.get(doc_type_by_id.get(ev_b.get("document_id"), "general"), 4)
    if prio_a <= prio_b:
        return ev_b, ev_a
    return ev_a, ev_b


def _build_deterministic_action_item(
    finding: dict[str, Any],
    case_institution_name: str,
    all_fields: list[dict[str, Any]],
) -> RemediationActionItem:
    rule_code = str(finding.get("rule_code", ""))
    severity = str(finding.get("severity", "Medium"))
    priority: Literal["Critical", "High", "Medium", "Low"] = (
        severity if severity in ("Critical", "High", "Medium", "Low") else "Medium"
    )
    finding_id = finding.get("id")
    related_ids = [int(finding_id)] if finding_id is not None else []
    ev_items: list[dict[str, Any]] = finding.get("evidence_items") or []

    if not ev_items:
        return RemediationActionItem(
            priority=priority,
            target_document_id=None,
            target_document_name="Application Bundle",
            recommended_action="submit_clarification",
            plain_english_issue=finding.get("title") or "Validation discrepancy detected.",
            exact_fix_instructions=finding.get("explanation") or "Review and submit updated documentation.",
            values_to_align=[],
            related_finding_ids=related_ids,
        )

    if rule_code in ("CROSS_DOC_VALUE_MISMATCH", "ACADEMIC_YEAR_MISMATCH") and len(ev_items) >= 2:
        outlier, reference = _choose_outlier_evidence(ev_items, case_institution_name, all_fields)
        ref_doc = reference.get("document_name", "reference document") if reference else "application record"
        ref_val = (reference.get("raw_value") if reference else case_institution_name) or case_institution_name
        out_doc = outlier.get("document_name", "Conflicting Document")
        out_val = outlier.get("raw_value", "")
        field_label = str(outlier.get("field_key", "field")).replace("_", " ")

        return RemediationActionItem(
            priority=priority,
            target_document_id=outlier.get("document_id"),
            target_document_name=out_doc,
            recommended_action="replace_document",
            plain_english_issue=(
                f"The {field_label} on '{out_doc}' (Page {outlier.get('page_number', 1)}) reads '{out_val}', "
                f"which does not match '{ref_val}' cited in '{ref_doc}'."
            ),
            exact_fix_instructions=(
                f"Replace '{out_doc}' with a corrected certificate issued by the competent authority where "
                f"'{field_label}' matches '{ref_val}' (or submit an official corrigendum/amendment if '{ref_doc}' needs updating)."
            ),
            values_to_align=[
                ValueAlignmentItem(
                    field_key=str(outlier.get("field_key", "value")),
                    current_value=str(out_val),
                    target_value=str(ref_val),
                    source_document=str(ref_doc),
                )
            ],
            related_finding_ids=related_ids,
        )

    if rule_code == "EVIDENCE_EXPIRED":
        ev = ev_items[0]
        doc_name = ev.get("document_name", "Certificate")
        return RemediationActionItem(
            priority=priority,
            target_document_id=ev.get("document_id"),
            target_document_name=doc_name,
            recommended_action="renew_certificate",
            plain_english_issue=(
                f"'{doc_name}' (Page {ev.get('page_number', 1)}) expired on '{ev.get('raw_value')}' "
                f"prior to the required scrutiny validity window."
            ),
            exact_fix_instructions=(
                f"Upload a renewed '{doc_name}' whose 'Valid Until' date extends beyond the scrutiny review date."
            ),
            values_to_align=[
                ValueAlignmentItem(
                    field_key=str(ev.get("field_key", "valid_until")),
                    current_value=str(ev.get("raw_value", "")),
                    target_value="Valid beyond scrutiny review date",
                    source_document=doc_name,
                )
            ],
            related_finding_ids=related_ids,
        )

    if rule_code == "DATE_ORDER_INVALID":
        ev_a = ev_items[0]
        ev_b = ev_items[1] if len(ev_items) > 1 else ev_items[0]
        doc_name = ev_a.get("document_name", "Certificate")
        return RemediationActionItem(
            priority="High",
            target_document_id=ev_a.get("document_id"),
            target_document_name=doc_name,
            recommended_action="replace_document",
            plain_english_issue=(
                f"In '{doc_name}', the expiry date ('{ev_b.get('raw_value')}') precedes the issue date ('{ev_a.get('raw_value')}')."
            ),
            exact_fix_instructions=(
                f"Replace '{doc_name}' with a re-issued certificate containing a chronologically valid "
                f"issue date and expiry date (Valid Until >= Issue Date)."
            ),
            values_to_align=[
                ValueAlignmentItem(
                    field_key="valid_until",
                    current_value=str(ev_b.get("raw_value", "")),
                    target_value=f"Date on or after {ev_a.get('raw_value', '')}",
                    source_document=doc_name,
                )
            ],
            related_finding_ids=related_ids,
        )

    if rule_code == "LOW_CONFIDENCE_EXTRACTION":
        ev = ev_items[0]
        doc_name = ev.get("document_name", "Document")
        return RemediationActionItem(
            priority="Low",
            target_document_id=ev.get("document_id"),
            target_document_name=doc_name,
            recommended_action="manual_officer_verification",
            plain_english_issue=(
                f"In '{doc_name}' (Page {ev.get('page_number', 1)}), '{ev.get('field_key')}' value "
                f"'{ev.get('raw_value')}' has ambiguous date formatting or low scan clarity."
            ),
            exact_fix_instructions=(
                f"Officer should verify '{ev.get('raw_value')}' visually in Evidence Lens (or ask the applicant "
                f"for a clearer scan / unambiguous DD-MMM-YYYY date format on '{doc_name}')."
            ),
            values_to_align=[
                ValueAlignmentItem(
                    field_key=str(ev.get("field_key", "")),
                    current_value=str(ev.get("raw_value", "")),
                    target_value="Unambiguous verified value (e.g. DD-MMM-YYYY)",
                    source_document=doc_name,
                )
            ],
            related_finding_ids=related_ids,
        )

    if rule_code == "DOCUMENT_TAMPER_SIGNAL":
        ev = ev_items[0]
        doc_name = ev.get("document_name", "Document")
        return RemediationActionItem(
            priority=priority,
            target_document_id=ev.get("document_id"),
            target_document_name=doc_name,
            recommended_action="reverify_signature",
            plain_english_issue=(
                f"'{doc_name}' triggered a cryptographic/metadata provenance anomaly: {finding.get('title', '')}."
            ),
            exact_fix_instructions=(
                f"Request the original digitally signed PDF (exported directly from the issuing portal/DigiLocker "
                f"without post-export editing) to replace '{doc_name}'."
            ),
            values_to_align=[],
            related_finding_ids=related_ids,
        )

    # Dynamic policy rules or custom checks
    ev = ev_items[0]
    doc_name = ev.get("document_name", "Document")
    return RemediationActionItem(
        priority=priority,
        target_document_id=ev.get("document_id"),
        target_document_name=doc_name,
        recommended_action="replace_document",
        plain_english_issue=finding.get("explanation") or finding.get("title") or "Policy threshold not satisfied.",
        exact_fix_instructions=(
            f"Update or replace '{doc_name}' (or submit supporting statutory proof) so that the cited requirement "
            f"in '{finding.get('title', rule_code)}' is satisfied."
        ),
        values_to_align=[
            ValueAlignmentItem(
                field_key=str(ev.get("field_key", "claim")),
                current_value=str(ev.get("raw_value", "")),
                target_value="Must satisfy policy requirement",
                source_document=doc_name,
            )
        ],
        related_finding_ids=related_ids,
    )


def _merge_actions_by_document(items: list[RemediationActionItem]) -> list[RemediationActionItem]:
    """Groups multiple deficiencies targeting the same document when appropriate, preserving order."""
    prio_rank = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}
    sorted_items = sorted(items, key=lambda it: prio_rank.get(it.priority, 1), reverse=True)
    return sorted_items


def _compose_deficiency_letter(
    case_number: str,
    institution_name: str,
    action_items: list[RemediationActionItem],
) -> str:
    if not action_items:
        return (
            f"Reference: Application Case {case_number} ({institution_name})\n\n"
            "All checked documents and extracted claims currently align with the enabled validation policies. "
            "No deficiency remediation is required at this stage."
        )

    lines = [
        "To,",
        "The Authorized Representative,",
        f"{institution_name}",
        f"Reference: Documentary Clarification & Alignment Notice — Case {case_number}",
        "",
        "During automated scrutiny of your submitted application bundle, the following potential discrepancies "
        "or documentary deficiencies were identified for clarification and alignment:",
        "",
    ]
    for idx, item in enumerate(action_items, start=1):
        lines.append(f"{idx}. [{item.priority}] Document: {item.target_document_name}")
        lines.append(f"   • Issue: {item.plain_english_issue}")
        lines.append(f"   • Required Action: {item.exact_fix_instructions}")
        for align in item.values_to_align:
            lines.append(
                f"     - Align '{align.field_key}': current '{align.current_value}' → expected '{align.target_value}'"
            )
        lines.append("")

    lines.extend(
        [
            "Please upload the updated/aligned documents or submit an official clarification within 7 working days.",
            "Note: This notice is generated for verification support and requires scrutiny officer review.",
            "",
            "Office of Verification Scrutiny",
        ]
    )
    return "\n".join(lines)


class RemediationService:
    """Translates automated rule violations into plain-English institutional deficiency & remediation reports."""

    def __init__(self, api_key: str | None = None, model: str | None = None, client: Any = None):
        self.api_key = api_key if api_key is not None else settings.GEMINI_API_KEY
        self.model = model or settings.GEMINI_VLM_MODEL
        self._client = client

    def is_llm_available(self) -> bool:
        if self._client is not None:
            return True
        if not self.api_key:
            return False
        try:
            from google import genai  # noqa: F401
            return True
        except ImportError:
            return False

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def generate_from_bundle_data(
        self,
        case_id: int,
        case_number: str,
        institution_name: str,
        documents: list[dict[str, Any]],
        fields: list[dict[str, Any]],
        findings: list[dict[str, Any]],
        use_llm: bool = True,
    ) -> RemediationReportOut:
        """
        Pure-data remediation generator. Uses Gemini LLM when enabled and available,
        grounded strictly to the provided case documents/findings, with deterministic fallback.
        """
        if not findings:
            letter = _compose_deficiency_letter(case_number, institution_name, [])
            return RemediationReportOut(
                case_id=case_id,
                case_number=case_number,
                institution_name=institution_name,
                generation_mode="deterministic_fallback",
                findings_covered=0,
                executive_summary=(
                    f"No active inconsistencies or policy violations were detected for {institution_name} "
                    f"({case_number}) across the {len(documents)} checked document(s)."
                ),
                overall_readiness="ready_for_approval",
                action_items=[],
                applicant_deficiency_letter=letter,
            )

        if use_llm and self.is_llm_available():
            llm_report = self._generate_via_gemini(
                case_id=case_id,
                case_number=case_number,
                institution_name=institution_name,
                documents=documents,
                fields=fields,
                findings=findings,
            )
            if llm_report is not None:
                return llm_report

        # Deterministic plain-English translation fallback
        items = [
            _build_deterministic_action_item(f, institution_name, fields)
            for f in findings
        ]
        merged = _merge_actions_by_document(items)
        has_replace = any(
            it.recommended_action in ("replace_document", "renew_certificate", "reverify_signature")
            for it in merged
        )
        readiness: Literal["ready_for_approval", "clarification_required", "reupload_required"] = (
            "reupload_required" if has_replace else "clarification_required"
        )
        doc_names = list(dict.fromkeys(it.target_document_name for it in merged))
        summary = (
            f"Found {len(findings)} active check item(s) across {len(doc_names)} document(s) "
            f"({', '.join(doc_names)}) for {institution_name}. "
            + (
                "Replacement or renewal of the flagged certificate(s) is recommended so extracted values align."
                if has_replace
                else "Officer verification or documentary clarification is recommended before final approval."
            )
        )
        letter = _compose_deficiency_letter(case_number, institution_name, merged)

        return RemediationReportOut(
            case_id=case_id,
            case_number=case_number,
            institution_name=institution_name,
            generation_mode="deterministic_fallback",
            findings_covered=len(findings),
            executive_summary=summary,
            overall_readiness=readiness,
            action_items=merged,
            applicant_deficiency_letter=letter,
        )

    def _generate_via_gemini(
        self,
        case_id: int,
        case_number: str,
        institution_name: str,
        documents: list[dict[str, Any]],
        fields: list[dict[str, Any]],
        findings: list[dict[str, Any]],
    ) -> RemediationReportOut | None:
        valid_doc_ids = {d.get("id"): d.get("original_filename") for d in documents}
        valid_finding_ids = {f.get("id") for f in findings if f.get("id") is not None}

        bundle_payload = {
            "case_number": case_number,
            "institution_name": institution_name,
            "documents": [
                {
                    "id": d.get("id"),
                    "filename": d.get("original_filename"),
                    "doc_type": d.get("doc_type"),
                    "integrity_status": d.get("integrity_status"),
                }
                for d in documents
            ],
            "extracted_fields": [
                {
                    "document_id": f.get("document_id"),
                    "document_name": f.get("document_name"),
                    "field_key": f.get("field_key"),
                    "raw_value": f.get("raw_value"),
                    "normalized_value": f.get("normalized_value"),
                    "confidence": f.get("confidence"),
                    "is_ambiguous": f.get("is_ambiguous"),
                }
                for f in fields
            ],
            "findings": findings,
        }

        prompt = (
            "You are VeriTrace's institutional scrutiny explainability assistant.\n"
            "Translate the structured rule findings below into a plain-English Deficiency & Remediation Report.\n\n"
            "Strict Guidelines:\n"
            "1. Be polite, objective, and non-accusatory — NEVER use words like 'fraud', 'fake', or 'forged'.\n"
            "2. Ground every statement ONLY in the JSON facts below. Never invent document names, IDs, or values.\n"
            "3. Tell the institution EXACTLY which document (`target_document_name` and `target_document_id`) "
            "must be replaced, renewed, or clarified, and WHICH values must align (`values_to_align`).\n"
            "4. When multiple documents agree on a value (or match the registered `institution_name`), identify "
            "the outlier document as the one to replace/amend.\n"
            "5. Produce a ready-to-send `applicant_deficiency_letter`.\n\n"
            f"Case Bundle Data:\n```json\n{json.dumps(bundle_payload, indent=2)}\n```"
        )

        try:
            client = self._get_client()
            interaction = client.interactions.create(
                model=self.model,
                input=prompt,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": RemediationReportSchema.model_json_schema(),
                },
                store=False,
            )
            output_text = getattr(interaction, "output_text", None)
            if not output_text:
                return None
            parsed = RemediationReportSchema.model_validate_json(output_text)

            # Grounding validation: sanitize IDs and ensure document names match known case docs
            sanitized_items: list[RemediationActionItem] = []
            for item in parsed.action_items:
                doc_id = item.target_document_id if item.target_document_id in valid_doc_ids else None
                doc_name = (
                    valid_doc_ids[doc_id]
                    if doc_id is not None
                    else item.target_document_name
                )
                rel_ids = [fid for fid in item.related_finding_ids if fid in valid_finding_ids]
                sanitized_items.append(
                    RemediationActionItem(
                        priority=item.priority,
                        target_document_id=doc_id,
                        target_document_name=doc_name,
                        recommended_action=item.recommended_action,
                        plain_english_issue=item.plain_english_issue,
                        exact_fix_instructions=item.exact_fix_instructions,
                        values_to_align=item.values_to_align,
                        related_finding_ids=rel_ids,
                    )
                )

            return RemediationReportOut(
                case_id=case_id,
                case_number=case_number,
                institution_name=institution_name,
                generation_mode="llm_gemini",
                findings_covered=len(findings),
                executive_summary=parsed.executive_summary,
                overall_readiness=parsed.overall_readiness,
                action_items=sanitized_items,
                applicant_deficiency_letter=parsed.applicant_deficiency_letter,
            )
        except Exception:
            return None

    def generate_case_remediation(
        self,
        db: Session,
        case_id: int,
        finding_id: int | None = None,
        use_llm: bool = True,
        user_id: int | None = None,
    ) -> RemediationReportOut:
        from fastapi import HTTPException
        from app.models.models import ApplicationCase, AuditEvent, Document, ExtractedField, Finding

        case = db.query(ApplicationCase).filter(ApplicationCase.id == case_id).first()
        if not case:
            raise HTTPException(status_code=404, detail=f"Case with ID {case_id} not found")

        docs = db.query(Document).filter(Document.case_id == case_id).all()
        doc_map = {d.id: d for d in docs}
        fields = db.query(ExtractedField).filter(ExtractedField.case_id == case_id).all()

        findings_q = db.query(Finding).filter(
            Finding.case_id == case_id,
            Finding.superseded == False,
        )
        if finding_id is not None:
            findings_q = findings_q.filter(Finding.id == finding_id)
        findings = findings_q.order_by(Finding.id.asc()).all()

        docs_data = [
            {
                "id": d.id,
                "original_filename": d.original_filename,
                "doc_type": d.doc_type,
                "integrity_status": getattr(d, "integrity_status", "pending"),
            }
            for d in docs
        ]
        fields_data = [
            {
                "id": f.id,
                "document_id": f.document_id,
                "document_name": doc_map[f.document_id].original_filename if f.document_id in doc_map else "Document",
                "doc_type": doc_map[f.document_id].doc_type if f.document_id in doc_map else "general",
                "field_key": f.field_key,
                "raw_value": f.raw_value,
                "normalized_value": f.normalized_value,
                "confidence": f.confidence,
                "is_ambiguous": f.is_ambiguous,
            }
            for f in fields
        ]
        findings_data = [
            {
                "id": f.id,
                "rule_code": f.rule_code,
                "rule_version": f.rule_version,
                "severity": f.severity,
                "title": f.title,
                "explanation": f.explanation,
                "evidence_items": [
                    {
                        "source_label": ev.source_label,
                        "document_id": ev.document_id,
                        "document_name": ev.document_name
                        or (doc_map[ev.document_id].original_filename if ev.document_id in doc_map else "Document"),
                        "page_number": ev.page_number,
                        "field_key": ev.field_key,
                        "raw_value": ev.raw_value,
                        "normalized_value": ev.normalized_value,
                    }
                    for ev in f.evidence_items
                ],
            }
            for f in findings
        ]

        report = self.generate_from_bundle_data(
            case_id=case.id,
            case_number=case.case_number,
            institution_name=case.institution_name,
            documents=docs_data,
            fields=fields_data,
            findings=findings_data,
            use_llm=use_llm,
        )

        db.add(
            AuditEvent(
                case_id=case.id,
                user_id=user_id,
                event_type="REMEDIATION_GENERATED",
                payload={
                    "finding_id": finding_id,
                    "generation_mode": report.generation_mode,
                    "findings_covered": report.findings_covered,
                    "overall_readiness": report.overall_readiness,
                },
            )
        )
        db.commit()
        return report
