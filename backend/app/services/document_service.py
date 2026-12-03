from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import re
from typing import TYPE_CHECKING, Any
import uuid

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.serialization import pkcs7
import httpx

from app.core.config import settings

if TYPE_CHECKING:
    from fastapi import UploadFile
    from sqlalchemy.orm import Session
    from app.models.models import Document

ALLOWED_MIME_TYPES = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/tiff": ".tif",
}
MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024  # 25 MB

SUSPICIOUS_PRODUCERS = (
    "photoshop",
    "canva",
    "gimp",
    "ilovepdf",
    "smallpdf",
    "sejda",
    "pdf24",
    "inkscape",
    "paint.net",
    "ms paint",
    "pixlr",
    "foxit phantompdf",
    "wps office",
)

DIGILOCKER_URI_PATTERN = re.compile(
    r"https?://(?:[a-z0-9\-]+\.)*(?:digilocker\.gov\.in|digitallocker\.gov\.in|nad\.gov\.in)/[^\s<>\"')]+",
    re.IGNORECASE,
)
JWT_PATTERN = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")


def _b64url_decode(segment: str) -> bytes:
    padded = segment + "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _parse_pdf_date(date_str: str | None) -> datetime | None:
    if not date_str:
        return None
    s = date_str.strip()
    m = re.match(r"^(?:D:)?(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?", s)
    if not m:
        return None
    try:
        year = int(m.group(1))
        month = int(m.group(2) or 1)
        day = int(m.group(3) or 1)
        hour = int(m.group(4) or 0)
        minute = int(m.group(5) or 0)
        second = int(m.group(6) or 0)
        return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
    except ValueError:
        return None


def _extract_pdf_info_dict_from_bytes(pdf_bytes: bytes) -> dict[str, str]:
    """Extracts standard PDF metadata keys directly from raw PDF bytes as a PyMuPDF-independent fallback."""
    latin_text = pdf_bytes.decode("latin-1", errors="ignore")
    meta: dict[str, str] = {}
    for key in ("Producer", "Creator", "Author", "Title", "CreationDate", "ModDate"):
        match = re.search(rf"/{key}\s*\(([^()\\]*(?:\\.[^()\\]*)*)\)", latin_text)
        if match:
            meta[key.lower()] = match.group(1).replace(r"\(", "(").replace(r"\)", ")").strip()

    # Check XMP metadata tags if present
    for xmp_key, out_key in (
        ("pdf:Producer", "producer"),
        ("xmp:CreatorTool", "creator"),
        ("xmp:CreateDate", "creationdate"),
        ("xmp:ModifyDate", "moddate"),
    ):
        if out_key not in meta:
            xm = re.search(rf"<{xmp_key}>([^<]+)</{xmp_key}>", latin_text)
            if xm:
                meta[out_key] = xm.group(1).strip()
    return meta


def _extract_pdf_signatures_from_bytes(pdf_bytes: bytes) -> list[dict[str, Any]]:
    latin_text = pdf_bytes.decode("latin-1", errors="ignore")
    sigs: list[dict[str, Any]] = []
    # Match /ByteRange [a b c d] alongside nearby /Contents <hex>
    for br_match in re.finditer(r"/ByteRange\s*\[\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*\]", latin_text):
        off1, len1, off2, len2 = (int(br_match.group(i)) for i in range(1, 5))
        window_start = max(0, br_match.start() - 600)
        window_end = min(len(latin_text), br_match.end() + 20000)
        window = latin_text[window_start:window_end]
        contents_match = re.search(r"/Contents\s*<([0-9A-Fa-f\s]+)>", window)
        contents_hex = re.sub(r"\s+", "", contents_match.group(1)) if contents_match else ""
        sigs.append(
            {
                "byte_range": [off1, len1, off2, len2],
                "contents_hex": contents_hex,
                "covers_entire_file": off1 == 0 and (off1 + len1 < off2) and (off2 + len2 == len(pdf_bytes)),
                "trailing_bytes": max(0, len(pdf_bytes) - (off2 + len2)),
            }
        )
    return sigs


class DocumentService:
    @staticmethod
    def compute_sha256(content: bytes) -> str:
        return hashlib.sha256(content).hexdigest()

    @staticmethod
    def verify_stored_file_sha256(file_path: str, expected_sha256: str) -> dict[str, Any]:
        if not file_path or not os.path.exists(file_path):
            return {"matches": False, "actual_sha256": None, "error": "File missing on disk"}
        with open(file_path, "rb") as f:
            actual = DocumentService.compute_sha256(f.read())
        return {
            "matches": actual == expected_sha256,
            "actual_sha256": actual,
            "expected_sha256": expected_sha256,
        }

    @staticmethod
    def inspect_pdf_metadata_and_signatures(pdf_bytes: bytes) -> dict[str, Any]:
        """
        Inspects PDF metadata, incremental updates (%%EOF counts), and /ByteRange + PKCS#7 signatures.
        Works on raw PDF bytes and enriches with PyMuPDF metadata when available.
        """
        signals: list[dict[str, Any]] = []
        meta = _extract_pdf_info_dict_from_bytes(pdf_bytes)

        # Enrich with PyMuPDF if available on host
        fitz_sig_count = 0
        try:
            import fitz

            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            try:
                if doc.metadata:
                    for k, v in doc.metadata.items():
                        if v and k.lower() not in meta:
                            meta[k.lower()] = str(v).strip()
                for page in doc:
                    for widget in page.widgets() or []:
                        if getattr(widget, "field_type_string", "") == "Signature":
                            fitz_sig_count += 1
            finally:
                doc.close()
        except Exception:
            pass

        producer = (meta.get("producer") or "").strip()
        creator = (meta.get("creator") or "").strip()
        combined_tools = f"{producer} {creator}".lower()

        if any(tool in combined_tools for tool in SUSPICIOUS_PRODUCERS):
            signals.append(
                {
                    "code": "SUSPICIOUS_PDF_PRODUCER",
                    "severity": "High",
                    "title": "Certificate Generated or Edited with Non-Authoritative Tooling",
                    "detail": (
                        f"PDF metadata reports Producer='{producer or 'unknown'}', "
                        f"Creator='{creator or 'unknown'}', which matches consumer image/PDF editing software."
                    ),
                }
            )
        elif not producer and not creator:
            signals.append(
                {
                    "code": "METADATA_STRIPPED",
                    "severity": "Low",
                    "title": "PDF Producer & Creator Metadata Absent",
                    "detail": "Document lacks Producer and Creator metadata fields typically populated by institutional issuance systems.",
                }
            )

        created_dt = _parse_pdf_date(meta.get("creationdate"))
        modified_dt = _parse_pdf_date(meta.get("moddate"))
        now_utc = datetime.now(timezone.utc)
        if created_dt and created_dt > now_utc:
            signals.append(
                {
                    "code": "METADATA_FUTURE_DATE",
                    "severity": "Medium",
                    "title": "PDF Creation Timestamp Is in the Future",
                    "detail": f"CreationDate '{meta.get('creationdate')}' is later than the current UTC time.",
                }
            )
        if created_dt and modified_dt:
            delta_sec = (modified_dt - created_dt).total_seconds()
            if delta_sec < -60:
                signals.append(
                    {
                        "code": "METADATA_TIMESTAMP_PARADOX",
                        "severity": "Medium",
                        "title": "PDF Modification Date Precedes Creation Date",
                        "detail": f"ModDate ({meta.get('moddate')}) precedes CreationDate ({meta.get('creationdate')}).",
                    }
                )
            elif delta_sec > 300:
                signals.append(
                    {
                        "code": "METADATA_MODIFIED_AFTER_CREATION",
                        "severity": "Medium",
                        "title": "PDF Modified After Initial Creation",
                        "detail": (
                            f"ModDate ({meta.get('moddate')}) is {int(delta_sec // 60)} minutes after "
                            f"CreationDate ({meta.get('creationdate')})."
                        ),
                    }
                )

        # Signature & incremental update checks
        latin_text = pdf_bytes.decode("latin-1", errors="ignore")
        eof_count = len(re.findall(r"%%EOF", latin_text))
        signatures = _extract_pdf_signatures_from_bytes(pdf_bytes)
        sig_verified_count = 0

        for idx, sig in enumerate(signatures):
            if not sig["covers_entire_file"]:
                signals.append(
                    {
                        "code": "POST_SIGNATURE_MODIFICATION",
                        "severity": "High",
                        "title": "PDF Modified After Digital Signature",
                        "detail": (
                            f"Signature #{idx + 1} ByteRange {sig['byte_range']} leaves "
                            f"{sig['trailing_bytes']} trailing bytes outside the signed digest."
                        ),
                    }
                )

            contents_hex = sig["contents_hex"].rstrip("0")
            if contents_hex:
                if len(contents_hex) % 2 == 1:
                    contents_hex += "0"
                try:
                    der_bytes = bytes.fromhex(contents_hex)
                    certs = pkcs7.load_der_pkcs7_certificates(der_bytes)
                    if not certs:
                        raise ValueError("No signer certificates embedded in PKCS#7 container")
                    sig_verified_count += 1
                    sig["signer_subjects"] = [c.subject.rfc4514_string() for c in certs]
                    for cert in certs:
                        if cert.not_valid_after_utc < now_utc:
                            signals.append(
                                {
                                    "code": "EXPIRED_SIGNER_CERTIFICATE",
                                    "severity": "Medium",
                                    "title": "Digital Signature Certificate Expired",
                                    "detail": (
                                        f"Signer certificate '{cert.subject.rfc4514_string()}' "
                                        f"expired on {cert.not_valid_after_utc.isoformat()}."
                                    ),
                                }
                            )
                except Exception as exc:
                    signals.append(
                        {
                            "code": "INVALID_DIGITAL_SIGNATURE",
                            "severity": "High",
                            "title": "Malformed or Unparseable PDF Digital Signature",
                            "detail": f"Signature #{idx + 1} PKCS#7 payload failed cryptographic parsing: {exc}",
                        }
                    )

        if eof_count > 1 and not signatures:
            signals.append(
                {
                    "code": "INCREMENTAL_PDF_EDIT",
                    "severity": "Medium",
                    "title": "Multiple Incremental PDF Revisions Detected",
                    "detail": f"Detected {eof_count} '%%EOF' revision trailers without a wrapping digital signature.",
                }
            )

        claims_digital_sig = bool(
            re.search(r"digitally\s+signed|e-signed|dsc\s+verified", latin_text, re.IGNORECASE)
        )
        if claims_digital_sig and not signatures and fitz_sig_count == 0:
            signals.append(
                {
                    "code": "MISSING_DIGITAL_SIGNATURE",
                    "severity": "Medium",
                    "title": "Claimed Digital Signature Missing from PDF Structure",
                    "detail": "Document text references a digital signature, but no PDF /ByteRange signature dictionary was found.",
                }
            )

        return {
            "metadata": meta,
            "eof_count": eof_count,
            "signature_count": max(len(signatures), fitz_sig_count),
            "parsed_pkcs7_count": sig_verified_count,
            "signatures": [
                {
                    "byte_range": s["byte_range"],
                    "covers_entire_file": s["covers_entire_file"],
                    "trailing_bytes": s["trailing_bytes"],
                    "signer_subjects": s.get("signer_subjects", []),
                }
                for s in signatures
            ],
            "signals": signals,
        }

    @staticmethod
    def extract_qr_payloads(
        file_bytes: bytes,
        is_pdf: bool = True,
        page_image_paths: list[str] | None = None,
    ) -> list[str]:
        """Extracts QR payloads from page images (if cv2/pyzbar installed) and PDF URIs/tokens."""
        payloads: list[str] = []

        def _add(val: str | None) -> None:
            if val:
                cleaned = val.strip()
                if cleaned and cleaned not in payloads:
                    payloads.append(cleaned)

        # 1. Image-based QR decoding (OpenCV or pyzbar if available)
        for img_path in page_image_paths or []:
            if not img_path or not os.path.exists(img_path):
                continue
            try:
                import cv2

                img = cv2.imread(img_path)
                if img is not None:
                    detector = cv2.QRCodeDetector()
                    data, _, _ = detector.detectAndDecode(img)
                    _add(data)
            except ImportError:
                pass
            except Exception:
                pass

            try:
                from PIL import Image
                from pyzbar.pyzbar import decode as pyzbar_decode

                for qr in pyzbar_decode(Image.open(img_path)):
                    _add(qr.data.decode("utf-8", errors="ignore"))
            except ImportError:
                pass
            except Exception:
                pass

        # 2. PDF annotations / URIs / embedded JWT or DigiLocker links
        if is_pdf:
            try:
                import fitz

                doc = fitz.open(stream=file_bytes, filetype="pdf")
                try:
                    for page in doc:
                        for link in page.get_links() or []:
                            _add(link.get("uri"))
                finally:
                    doc.close()
            except Exception:
                pass

            latin_text = file_bytes.decode("latin-1", errors="ignore")
            for uri_match in DIGILOCKER_URI_PATTERN.findall(latin_text):
                _add(uri_match)
            for uri_ann in re.findall(r"/URI\s*\(([^)]+)\)", latin_text):
                _add(uri_ann)
            for jwt_match in JWT_PATTERN.findall(latin_text):
                _add(jwt_match)

        return payloads

    @staticmethod
    def _verify_signed_qr_token(token: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        """
        Verifies a JWT or JSON-signed QR payload offline using configured HMAC or PEM public key.
        Returns (decoded_claims_or_None, signals).
        """
        signals: list[dict[str, Any]] = []
        token = token.strip()

        # Compact JWS / JWT format: header.payload.sig
        if JWT_PATTERN.match(token):
            try:
                h_b64, p_b64, s_b64 = token.split(".", 2)
                header = json.loads(_b64url_decode(h_b64).decode("utf-8"))
                claims = json.loads(_b64url_decode(p_b64).decode("utf-8"))
                signing_input = f"{h_b64}.{p_b64}".encode("ascii")
                sig_bytes = _b64url_decode(s_b64)
                alg = str(header.get("alg", "")).upper()

                if alg == "HS256" and settings.DIGILOCKER_HMAC_SECRET:
                    expected_sig = hmac.new(
                        settings.DIGILOCKER_HMAC_SECRET.encode("utf-8"),
                        signing_input,
                        hashlib.sha256,
                    ).digest()
                    if not hmac.compare_digest(sig_bytes, expected_sig):
                        signals.append(
                            {
                                "code": "QR_SIGNATURE_INVALID",
                                "severity": "High",
                                "title": "QR Code Cryptographic Signature Verification Failed",
                                "detail": "Embedded QR JWS HS256 signature does not match the trusted signing secret.",
                            }
                        )
                    else:
                        claims["_sig_verified"] = True
                elif alg in ("RS256", "ES256") and settings.DIGILOCKER_PUBLIC_KEY_PEM:
                    pub_key = serialization.load_pem_public_key(
                        settings.DIGILOCKER_PUBLIC_KEY_PEM.encode("utf-8")
                    )
                    try:
                        if isinstance(pub_key, rsa.RSAPublicKey) and alg == "RS256":
                            pub_key.verify(sig_bytes, signing_input, padding.PKCS1v15(), hashes.SHA256())
                        elif isinstance(pub_key, ec.EllipticCurvePublicKey) and alg == "ES256":
                            pub_key.verify(sig_bytes, signing_input, ec.ECDSA(hashes.SHA256()))
                        claims["_sig_verified"] = True
                    except InvalidSignature:
                        signals.append(
                            {
                                "code": "QR_SIGNATURE_INVALID",
                                "severity": "High",
                                "title": "QR Code Asymmetric Signature Verification Failed",
                                "detail": f"Embedded QR {alg} signature failed verification against configured issuer public key.",
                            }
                        )
                return claims, signals
            except Exception as exc:
                signals.append(
                    {
                        "code": "QR_PAYLOAD_MALFORMED",
                        "severity": "Medium",
                        "title": "Malformed Signed QR Token",
                        "detail": f"Unable to decode signed QR token: {exc}",
                    }
                )
                return None, signals

        # JSON QR payload
        if token.startswith("{"):
            try:
                claims = json.loads(token)
                if isinstance(claims, dict):
                    return claims, signals
            except Exception:
                pass

        return None, signals

    @staticmethod
    def verify_qr_and_digilocker(
        qr_payloads: list[str],
        sha256_hash: str,
        extracted_claims: dict[str, str] | None = None,
        http_client: Any = None,
        api_url: str | None = None,
    ) -> dict[str, Any]:
        """
        Verifies QR payloads (offline JWS/JSON signature & claim consistency) and optionally
        calls the DigiLocker verification API endpoint when configured.
        """
        signals: list[dict[str, Any]] = []
        decoded_claims_list: list[dict[str, Any]] = []
        digilocker_uris = [p for p in qr_payloads if DIGILOCKER_URI_PATTERN.search(p)]

        for payload in qr_payloads:
            claims, token_signals = DocumentService._verify_signed_qr_token(payload)
            signals.extend(token_signals)
            if claims:
                decoded_claims_list.append(claims)
                qr_hash = claims.get("sha256") or claims.get("doc_sha256")
                if qr_hash and str(qr_hash).lower() != sha256_hash.lower():
                    signals.append(
                        {
                            "code": "QR_HASH_MISMATCH",
                            "severity": "Critical",
                            "title": "Document SHA-256 Differs from QR Credential Digest",
                            "detail": f"QR payload specifies SHA-256 '{qr_hash}', whereas uploaded file computes '{sha256_hash}'.",
                        }
                    )

                if extracted_claims:
                    for key in ("institution_name", "institution_id", "valid_until", "academic_year"):
                        qr_val = claims.get(key)
                        doc_val = extracted_claims.get(key)
                        if qr_val and doc_val and str(qr_val).strip().lower() != str(doc_val).strip().lower():
                            signals.append(
                                {
                                    "code": "QR_CLAIM_MISMATCH",
                                    "severity": "High",
                                    "title": f"QR Credential '{key}' Conflicts with Document Text",
                                    "detail": f"QR payload records '{qr_val}', while document body states '{doc_val}'.",
                                }
                            )

        # Online DigiLocker API verification if configured or client injected
        target_url = api_url if api_url is not None else settings.DIGILOCKER_VERIFY_API_URL
        api_status = "not_configured"
        api_response_data: dict[str, Any] | None = None

        if target_url and (qr_payloads or sha256_hash):
            headers = {"Content-Type": "application/json"}
            if settings.DIGILOCKER_API_KEY:
                headers["Authorization"] = f"Bearer {settings.DIGILOCKER_API_KEY}"
            request_body = {
                "sha256_hash": sha256_hash,
                "qr_payloads": qr_payloads,
                "digilocker_uris": digilocker_uris,
            }
            try:
                if http_client is not None:
                    resp = http_client.post(target_url, json=request_body, headers=headers)
                else:
                    with httpx.Client(timeout=8.0) as client:
                        resp = client.post(target_url, json=request_body, headers=headers)

                if resp.status_code == 200:
                    body = resp.json()
                    api_response_data = body if isinstance(body, dict) else {"raw": body}
                    verified = bool(api_response_data.get("verified", False))
                    remote_status = str(api_response_data.get("status", "")).lower()
                    if verified and remote_status not in ("revoked", "invalid", "tampered"):
                        api_status = "verified"
                        remote_hash = api_response_data.get("sha256_hash")
                        if remote_hash and str(remote_hash).lower() != sha256_hash.lower():
                            api_status = "failed"
                            signals.append(
                                {
                                    "code": "DIGILOCKER_HASH_MISMATCH",
                                    "severity": "Critical",
                                    "title": "DigiLocker Record Hash Mismatch",
                                    "detail": (
                                        f"DigiLocker returned hash '{remote_hash}', which does not match "
                                        f"uploaded file SHA-256 '{sha256_hash}'."
                                    ),
                                }
                            )
                    else:
                        api_status = "failed"
                        signals.append(
                            {
                                "code": "DIGILOCKER_VERIFICATION_FAILED",
                                "severity": "High",
                                "title": "DigiLocker Verification Did Not Confirm Certificate",
                                "detail": str(
                                    api_response_data.get("reason")
                                    or api_response_data.get("message")
                                    or f"DigiLocker status: {remote_status or 'unverified'}"
                                ),
                            }
                        )
                else:
                    api_status = "error"
                    signals.append(
                        {
                            "code": "DIGILOCKER_API_REJECTED",
                            "severity": "Medium",
                            "title": "DigiLocker Endpoint Rejected Verification Request",
                            "detail": f"DigiLocker verification endpoint returned HTTP {resp.status_code}.",
                        }
                    )
            except Exception as exc:
                api_status = "offline_error"
                api_response_data = {"error": str(exc)}

        return {
            "qr_count": len(qr_payloads),
            "qr_payloads": qr_payloads,
            "digilocker_uris": digilocker_uris,
            "decoded_claims": decoded_claims_list,
            "digilocker_api_status": api_status,
            "digilocker_response": api_response_data,
            "signals": signals,
        }

    @staticmethod
    def verify_hash_registry(
        sha256_hash: str,
        doc_type: str,
        case_id: int | None = None,
        db: Session | None = None,
        registry_path: str | None = None,
    ) -> dict[str, Any]:
        signals: list[dict[str, Any]] = []
        reg_status = "unregistered"
        path = registry_path if registry_path is not None else settings.TRUSTED_HASH_REGISTRY_PATH

        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    reg = json.load(f)
                revoked = {str(h).lower() for h in reg.get("revoked_hashes", [])}
                trusted = {str(h).lower() for h in reg.get("trusted_hashes", [])}
                if sha256_hash.lower() in revoked:
                    reg_status = "revoked"
                    signals.append(
                        {
                            "code": "REVOKED_CERTIFICATE_HASH",
                            "severity": "Critical",
                            "title": "Document Matches Revoked / Tampered Hash Registry",
                            "detail": f"SHA-256 '{sha256_hash[:16]}...' is listed in the revoked certificate hash registry.",
                        }
                    )
                elif sha256_hash.lower() in trusted:
                    reg_status = "trusted"
            except Exception:
                reg_status = "registry_error"

        duplicate_case_ids: list[int] = []
        if db is not None:
            from app.models.models import Document

            dups = (
                db.query(Document)
                .filter(Document.sha256_hash == sha256_hash)
                .all()
            )
            duplicate_case_ids = sorted({d.case_id for d in dups if case_id is None or d.case_id != case_id})
            if duplicate_case_ids:
                signals.append(
                    {
                        "code": "CROSS_CASE_DUPLICATE_HASH",
                        "severity": "Medium",
                        "title": "Identical File Hash Submitted Across Separate Cases",
                        "detail": (
                            f"Exact SHA-256 '{sha256_hash[:16]}...' already appears in case ID(s): "
                            f"{duplicate_case_ids}."
                        ),
                    }
                )

        return {
            "registry_status": reg_status,
            "duplicate_case_ids": duplicate_case_ids,
            "signals": signals,
        }

    @staticmethod
    def analyze_bytes_integrity(
        content: bytes,
        filename: str,
        doc_type: str = "general",
        case_id: int | None = None,
        db: Session | None = None,
        page_image_paths: list[str] | None = None,
        extracted_claims: dict[str, str] | None = None,
        http_client: Any = None,
        digilocker_api_url: str | None = None,
        registry_path: str | None = None,
    ) -> dict[str, Any]:
        """Pure-data cryptographic, PDF metadata/signature, QR, and DigiLocker verification."""
        sha256_hash = DocumentService.compute_sha256(content)
        is_pdf = filename.lower().endswith(".pdf") or content.startswith(b"%PDF")

        pdf_report = (
            DocumentService.inspect_pdf_metadata_and_signatures(content)
            if is_pdf
            else {"metadata": {}, "eof_count": 0, "signature_count": 0, "parsed_pkcs7_count": 0, "signatures": [], "signals": []}
        )
        qr_payloads = DocumentService.extract_qr_payloads(
            content,
            is_pdf=is_pdf,
            page_image_paths=page_image_paths,
        )
        qr_report = DocumentService.verify_qr_and_digilocker(
            qr_payloads=qr_payloads,
            sha256_hash=sha256_hash,
            extracted_claims=extracted_claims,
            http_client=http_client,
            api_url=digilocker_api_url,
        )
        registry_report = DocumentService.verify_hash_registry(
            sha256_hash=sha256_hash,
            doc_type=doc_type,
            case_id=case_id,
            db=db,
            registry_path=registry_path,
        )

        signals = [
            *pdf_report["signals"],
            *qr_report["signals"],
            *registry_report["signals"],
        ]

        if signals:
            integrity_status = "flagged"
        elif (
            pdf_report["parsed_pkcs7_count"] > 0
            or qr_report["digilocker_api_status"] == "verified"
            or any(c.get("_sig_verified") for c in qr_report["decoded_claims"])
            or registry_report["registry_status"] == "trusted"
        ):
            integrity_status = "verified"
        else:
            integrity_status = "unverified"

        return {
            "sha256_hash": sha256_hash,
            "integrity_status": integrity_status,
            "pdf_metadata": pdf_report,
            "qr_digilocker": qr_report,
            "hash_registry": registry_report,
            "signals": signals,
        }

    @staticmethod
    def verify_document_integrity(
        db: Session,
        document: Document,
        user_id: int | None = None,
        http_client: Any = None,
    ) -> dict[str, Any]:
        from app.models.models import AuditEvent, DocumentPage, ExtractedField

        if not document.file_path or not os.path.exists(document.file_path):
            report = {
                "sha256_hash": document.sha256_hash,
                "storage_hash_match": False,
                "integrity_status": "flagged",
                "signals": [
                    {
                        "code": "STORAGE_FILE_MISSING",
                        "severity": "Critical",
                        "title": "Document File Missing from Storage",
                        "detail": "Uploaded document bytes could not be found on disk for cryptographic verification.",
                    }
                ],
            }
            document.integrity_status = "flagged"
            document.integrity_report = report
            db.commit()
            return report

        with open(document.file_path, "rb") as f:
            content = f.read()

        pages = db.query(DocumentPage).filter(DocumentPage.document_id == document.id).all()
        page_image_paths = [p.image_path for p in pages if p.image_path]
        fields = db.query(ExtractedField).filter(ExtractedField.document_id == document.id).all()
        extracted_claims = {f.field_key: f.raw_value for f in fields if f.raw_value}

        report = DocumentService.analyze_bytes_integrity(
            content=content,
            filename=document.original_filename,
            doc_type=document.doc_type,
            case_id=document.case_id,
            db=db,
            page_image_paths=page_image_paths,
            extracted_claims=extracted_claims,
            http_client=http_client,
        )

        storage_hash_match = report["sha256_hash"] == document.sha256_hash
        report["storage_hash_match"] = storage_hash_match
        if not storage_hash_match:
            report["integrity_status"] = "flagged"
            report["signals"].append(
                {
                    "code": "STORAGE_SHA256_MISMATCH",
                    "severity": "Critical",
                    "title": "Stored File SHA-256 Differs from Upload Checksum",
                    "detail": (
                        f"Stored file SHA-256 '{report['sha256_hash']}' no longer matches "
                        f"upload-time checksum '{document.sha256_hash}'."
                    ),
                }
            )

        document.integrity_status = report["integrity_status"]
        document.integrity_report = report
        db.add(
            AuditEvent(
                case_id=document.case_id,
                user_id=user_id,
                event_type="INTEGRITY_CHECKED",
                payload={
                    "document_id": document.id,
                    "sha256": report["sha256_hash"],
                    "integrity_status": report["integrity_status"],
                    "signal_codes": [s["code"] for s in report["signals"]],
                },
            )
        )
        db.commit()
        db.refresh(document)
        return report

    @staticmethod
    def save_and_create_document(
        db: Session,
        case_id: int,
        file: UploadFile,
        doc_type: str = "general",
        user_id: int | None = None,
    ) -> Document:
        from fastapi import HTTPException
        from app.models.models import ApplicationCase, AuditEvent, Document

        case = db.query(ApplicationCase).filter(ApplicationCase.id == case_id).first()
        if not case:
            raise HTTPException(status_code=404, detail=f"Case with ID {case_id} not found")

        content = file.file.read()
        file_size = len(content)
        if file_size > MAX_FILE_SIZE_BYTES:
            raise HTTPException(status_code=400, detail="File exceeds maximum allowed size of 25MB")

        mime_type = file.content_type or "application/octet-stream"
        sha256_hash = DocumentService.compute_sha256(content)

        # Generate unique storage filename in private storage
        ext = os.path.splitext(file.filename or "")[1] or ".bin"
        stored_filename = f"{uuid.uuid4().hex}{ext}"
        case_storage_dir = os.path.join(settings.STORAGE_DIR, f"case_{case_id}")
        os.makedirs(case_storage_dir, exist_ok=True)
        file_path = os.path.join(case_storage_dir, stored_filename)

        with open(file_path, "wb") as f:
            f.write(content)

        # Initial byte-level cryptographic, PDF metadata/signature & hash registry check
        initial_report = DocumentService.analyze_bytes_integrity(
            content=content,
            filename=file.filename or "unknown",
            doc_type=doc_type,
            case_id=case_id,
            db=db,
        )
        initial_report["storage_hash_match"] = True

        doc = Document(
            case_id=case_id,
            doc_type=doc_type,
            file_path=file_path,
            original_filename=file.filename or "unknown",
            mime_type=mime_type,
            file_size_bytes=file_size,
            sha256_hash=sha256_hash,
            status="uploaded",
            integrity_status=initial_report["integrity_status"],
            integrity_report=initial_report,
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)

        # Audit event
        audit = AuditEvent(
            case_id=case_id,
            user_id=user_id,
            event_type="DOC_UPLOADED",
            payload={
                "document_id": doc.id,
                "filename": doc.original_filename,
                "doc_type": doc_type,
                "sha256": sha256_hash,
                "size_bytes": file_size,
                "integrity_status": initial_report["integrity_status"],
                "integrity_signals": [s["code"] for s in initial_report["signals"]],
            },
        )
        db.add(audit)
        db.commit()

        return doc
