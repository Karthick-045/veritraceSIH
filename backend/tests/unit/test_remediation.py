import json
from types import SimpleNamespace

from app.services.remediation_service import RemediationService


def _sample_bundle():
    docs = [
        {
            "id": 1,
            "original_filename": "demo_aicte_approval.pdf",
            "doc_type": "aicte_approval",
            "integrity_status": "verified",
        },
        {
            "id": 2,
            "original_filename": "demo_land_certificate.pdf",
            "doc_type": "land_certificate",
            "integrity_status": "verified",
        },
        {
            "id": 3,
            "original_filename": "demo_fire_safety.pdf",
            "doc_type": "fire_safety_noc",
            "integrity_status": "flagged",
        },
    ]
    fields = [
        {
            "id": 10,
            "document_id": 1,
            "document_name": "demo_aicte_approval.pdf",
            "doc_type": "aicte_approval",
            "field_key": "institution_name",
            "raw_value": "Delhi Institute of Technology & Management",
            "normalized_value": "delhi institute of technology management",
            "confidence": 0.98,
            "is_ambiguous": False,
        },
        {
            "id": 11,
            "document_id": 2,
            "document_name": "demo_land_certificate.pdf",
            "doc_type": "land_certificate",
            "field_key": "institution_name",
            "raw_value": "Delhi Inst. of Tech & Mgmt",
            "normalized_value": "delhi institute of technology management",
            "confidence": 0.96,
            "is_ambiguous": False,
        },
        {
            "id": 12,
            "document_id": 3,
            "document_name": "demo_fire_safety.pdf",
            "doc_type": "fire_safety_noc",
            "field_key": "institution_name",
            "raw_value": "Delhi Public College of Engineering",
            "normalized_value": "delhi public college of engineering",
            "confidence": 0.95,
            "is_ambiguous": False,
        },
    ]
    findings = [
        {
            "id": 101,
            "rule_code": "CROSS_DOC_VALUE_MISMATCH",
            "rule_version": "1.0",
            "severity": "Medium",
            "title": "Institution Name Mismatch across Documents",
            "explanation": "AICTE approval and Fire Safety NOC list different institution names.",
            "evidence_items": [
                {
                    "source_label": "source_a",
                    "document_id": 1,
                    "document_name": "demo_aicte_approval.pdf",
                    "page_number": 1,
                    "field_key": "institution_name",
                    "raw_value": "Delhi Institute of Technology & Management",
                    "normalized_value": "delhi institute of technology management",
                },
                {
                    "source_label": "source_b",
                    "document_id": 3,
                    "document_name": "demo_fire_safety.pdf",
                    "page_number": 1,
                    "field_key": "institution_name",
                    "raw_value": "Delhi Public College of Engineering",
                    "normalized_value": "delhi public college of engineering",
                },
            ],
        },
        {
            "id": 102,
            "rule_code": "EVIDENCE_EXPIRED",
            "rule_version": "1.0",
            "severity": "Medium",
            "title": "Document Validity Expired Prior to Review Date",
            "explanation": "Fire Safety NOC expired on 14/01/2024.",
            "evidence_items": [
                {
                    "source_label": "expired_validity",
                    "document_id": 3,
                    "document_name": "demo_fire_safety.pdf",
                    "page_number": 1,
                    "field_key": "valid_until",
                    "raw_value": "14/01/2024",
                    "normalized_value": "2024-01-14",
                }
            ],
        },
    ]
    return docs, fields, findings


def test_deterministic_remediation_identifies_outlier_document_and_aligned_values():
    docs, fields, findings = _sample_bundle()
    svc = RemediationService(api_key="")
    report = svc.generate_from_bundle_data(
        case_id=1,
        case_number="CASE-DEMO-01",
        institution_name="Delhi Institute of Technology & Management",
        documents=docs,
        fields=fields,
        findings=findings,
        use_llm=False,
    )

    assert report.generation_mode == "deterministic_fallback"
    assert report.overall_readiness == "reupload_required"
    assert report.findings_covered == 2
    assert len(report.action_items) == 2

    mismatch_item = next(it for it in report.action_items if 101 in it.related_finding_ids)
    assert mismatch_item.target_document_name == "demo_fire_safety.pdf"
    assert mismatch_item.recommended_action == "replace_document"
    assert mismatch_item.values_to_align[0].current_value == "Delhi Public College of Engineering"
    assert mismatch_item.values_to_align[0].target_value == "Delhi Institute of Technology & Management"
    assert "demo_fire_safety.pdf" in report.applicant_deficiency_letter


def test_remediation_returns_ready_when_no_findings():
    svc = RemediationService(api_key="")
    report = svc.generate_from_bundle_data(
        case_id=2,
        case_number="CASE-CLEAN-01",
        institution_name="Clean Institute",
        documents=[{"id": 1, "original_filename": "a.pdf", "doc_type": "aicte_approval"}],
        fields=[],
        findings=[],
        use_llm=True,
    )
    assert report.overall_readiness == "ready_for_approval"
    assert report.action_items == []


def test_gemini_llm_remediation_sanitizes_ids_and_returns_structured_report():
    docs, fields, findings = _sample_bundle()
    llm_json = {
        "executive_summary": "Replace demo_fire_safety.pdf with a renewed Fire Safety NOC bearing the registered institution name.",
        "overall_readiness": "reupload_required",
        "action_items": [
            {
                "priority": "High",
                "target_document_id": 3,
                "target_document_name": "wrong_name_ignored_when_id_matches.pdf",
                "recommended_action": "replace_document",
                "plain_english_issue": "Fire Safety NOC lists a different college name and has expired.",
                "exact_fix_instructions": "Obtain and upload a renewed Fire Safety NOC matching 'Delhi Institute of Technology & Management'.",
                "values_to_align": [
                    {
                        "field_key": "institution_name",
                        "current_value": "Delhi Public College of Engineering",
                        "target_value": "Delhi Institute of Technology & Management",
                        "source_document": "demo_aicte_approval.pdf",
                    }
                ],
                "related_finding_ids": [101, 102, 999999],
            }
        ],
        "applicant_deficiency_letter": "Dear Applicant, please replace demo_fire_safety.pdf.",
    }

    class FakeInteractions:
        def create(self, **kwargs):
            return SimpleNamespace(output_text=json.dumps(llm_json))

    fake_client = SimpleNamespace(interactions=FakeInteractions())
    svc = RemediationService(api_key="test-key", client=fake_client)

    report = svc.generate_from_bundle_data(
        case_id=1,
        case_number="CASE-DEMO-01",
        institution_name="Delhi Institute of Technology & Management",
        documents=docs,
        fields=fields,
        findings=findings,
        use_llm=True,
    )

    assert report.generation_mode == "llm_gemini"
    assert report.action_items[0].target_document_id == 3
    # Sanitized against known case documents
    assert report.action_items[0].target_document_name == "demo_fire_safety.pdf"
    # Non-existent finding ID 999999 stripped by grounding guard
    assert report.action_items[0].related_finding_ids == [101, 102]
