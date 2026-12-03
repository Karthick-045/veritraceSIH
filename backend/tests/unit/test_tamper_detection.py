import base64
import hashlib
import hmac
import json
from types import SimpleNamespace

from app.core.config import settings
from app.rules.document_tamper_signal import DocumentTamperSignalRule
from app.services.document_service import DocumentService


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _make_hs256_jwt(payload: dict, secret: str) -> str:
    header_b64 = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
    payload_b64 = _b64url(json.dumps(payload).encode("utf-8"))
    sig = hmac.new(
        secret.encode("utf-8"),
        f"{header_b64}.{payload_b64}".encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{header_b64}.{payload_b64}.{_b64url(sig)}"


def test_pdf_metadata_detects_suspicious_producer_and_timestamp_edit():
    fake_pdf = (
        b"%PDF-1.7\n"
        b"1 0 obj << /Producer (Adobe Photoshop 24.0) /Creator (Canva) "
        b"/CreationDate (D:20250101100000Z) /ModDate (D:20250215143000Z) >> endobj\n"
        b"trailer\n%%EOF\n"
        b"2 0 obj << /Type /Page >> endobj\n%%EOF\n"
    )

    report = DocumentService.inspect_pdf_metadata_and_signatures(fake_pdf)
    codes = {s["code"] for s in report["signals"]}

    assert "SUSPICIOUS_PDF_PRODUCER" in codes
    assert "METADATA_MODIFIED_AFTER_CREATION" in codes
    assert "INCREMENTAL_PDF_EDIT" in codes


def test_pdf_signature_detects_post_signature_bytes_and_malformed_pkcs7():
    prefix = b"%PDF-1.7\n1 0 obj << /Type /Sig /ByteRange [0 40 60 20] /Contents <DEADBEEF> >> endobj\n"
    # Total length exceeds off2 + len2 (80) -> trailing bytes appended after signature
    tampered_pdf = prefix + b"X" * 40 + b"\n%%EOF\n"

    report = DocumentService.inspect_pdf_metadata_and_signatures(tampered_pdf)
    codes = {s["code"] for s in report["signals"]}

    assert "POST_SIGNATURE_MODIFICATION" in codes
    assert "INVALID_DIGITAL_SIGNATURE" in codes


def test_pdf_claims_digital_signature_but_has_no_sig_dictionary():
    flattened_pdf = (
        b"%PDF-1.4\n"
        b"1 0 obj << /Producer (ReportLab PDF Library) /CreationDate (D:20250101100000Z) >> endobj\n"
        b"(Digitally signed by AICTE Authorized Signatory) Tj\n%%EOF\n"
    )
    report = DocumentService.inspect_pdf_metadata_and_signatures(flattened_pdf)
    codes = {s["code"] for s in report["signals"]}
    assert "MISSING_DIGITAL_SIGNATURE" in codes


def test_stored_file_sha256_and_revoked_registry_checks(tmp_path):
    doc_path = tmp_path / "cert.pdf"
    original_bytes = b"%PDF-1.4 original content\n%%EOF\n"
    doc_path.write_bytes(original_bytes)
    original_hash = DocumentService.compute_sha256(original_bytes)

    assert DocumentService.verify_stored_file_sha256(str(doc_path), original_hash)["matches"] is True

    # Simulate post-upload file tampering on disk
    doc_path.write_bytes(b"%PDF-1.4 altered content\n%%EOF\n")
    assert DocumentService.verify_stored_file_sha256(str(doc_path), original_hash)["matches"] is False

    # Revoked hash registry check
    registry_file = tmp_path / "registry.json"
    registry_file.write_text(json.dumps({"revoked_hashes": [original_hash]}), encoding="utf-8")
    reg_res = DocumentService.verify_hash_registry(
        sha256_hash=original_hash,
        doc_type="aicte_approval",
        registry_path=str(registry_file),
    )
    assert reg_res["registry_status"] == "revoked"
    assert reg_res["signals"][0]["code"] == "REVOKED_CERTIFICATE_HASH"


def test_qr_jws_verification_and_digilocker_api_checks(monkeypatch):
    secret = "unit-test-digilocker-secret"
    monkeypatch.setattr(settings, "DIGILOCKER_HMAC_SECRET", secret)

    file_bytes = b"%PDF-1.7\n1 0 obj << /Producer (AICTE Portal) >> endobj\n"
    sha256_hash = DocumentService.compute_sha256(file_bytes)

    # 1. Valid signed JWT + matching claims + DigiLocker API verified
    valid_jwt = _make_hs256_jwt(
        {
            "uri": "https://digilocker.gov.in/verify/AICTE-123",
            "sha256": sha256_hash,
            "institution_name": "Delhi Institute of Technology",
        },
        secret,
    )

    class FakeHttpOk:
        def post(self, url, json=None, headers=None):
            return SimpleNamespace(
                status_code=200,
                json=lambda: {"verified": True, "status": "valid", "sha256_hash": sha256_hash},
            )

    ok_res = DocumentService.verify_qr_and_digilocker(
        qr_payloads=[valid_jwt, "https://digilocker.gov.in/verify/AICTE-123"],
        sha256_hash=sha256_hash,
        extracted_claims={"institution_name": "Delhi Institute of Technology"},
        http_client=FakeHttpOk(),
        api_url="https://digilocker.example/verify",
    )
    assert ok_res["signals"] == []
    assert ok_res["digilocker_api_status"] == "verified"

    # 2. Tampered JWT signature + mismatched institution claim + DigiLocker revoked response
    bad_jwt = _make_hs256_jwt(
        {
            "sha256": "0" * 64,
            "institution_name": "Other College",
        },
        "wrong-secret",
    )

    class FakeHttpRevoked:
        def post(self, url, json=None, headers=None):
            return SimpleNamespace(
                status_code=200,
                json=lambda: {"verified": False, "status": "revoked", "reason": "Certificate revoked by issuer"},
            )

    bad_res = DocumentService.verify_qr_and_digilocker(
        qr_payloads=[bad_jwt],
        sha256_hash=sha256_hash,
        extracted_claims={"institution_name": "Delhi Institute of Technology"},
        http_client=FakeHttpRevoked(),
        api_url="https://digilocker.example/verify",
    )
    bad_codes = {s["code"] for s in bad_res["signals"]}
    assert "QR_SIGNATURE_INVALID" in bad_codes
    assert "QR_HASH_MISMATCH" in bad_codes
    assert "QR_CLAIM_MISMATCH" in bad_codes
    assert "DIGILOCKER_VERIFICATION_FAILED" in bad_codes


def test_document_tamper_signal_rule_fires_only_when_signals_present():
    rule = DocumentTamperSignalRule()

    # Clean / benchmark case without documents_integrity produces 0 findings
    assert rule.evaluate([], {}) == []

    findings = rule.evaluate(
        [],
        {
            "documents_integrity": [
                {
                    "document_id": 7,
                    "document_name": "forged_noc.pdf",
                    "sha256_hash": "abcd" * 16,
                    "integrity_status": "flagged",
                    "signals": [
                        {
                            "code": "POST_SIGNATURE_MODIFICATION",
                            "severity": "High",
                            "title": "PDF Modified After Digital Signature",
                            "detail": "Trailing bytes detected outside ByteRange.",
                        }
                    ],
                }
            ]
        },
    )
    assert len(findings) == 1
    assert findings[0].rule_code == "DOCUMENT_TAMPER_SIGNAL"
    assert findings[0].severity == "High"
    assert findings[0].evidence[0]["document_id"] == 7
