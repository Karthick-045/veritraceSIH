from typing import Any
from app.rules.base import Rule, Claim, EvaluatedFinding

_SEVERITY_RANK = {
    "Critical": 4,
    "High": 3,
    "Medium": 2,
    "Low": 1,
    "Info": 0,
}


class DocumentTamperSignalRule(Rule):
    rule_code = "DOCUMENT_TAMPER_SIGNAL"
    name = "Cryptographic & Metadata Integrity Check"
    version = "1.0"
    description = (
        "Detects PDF metadata/signature anomalies, post-signing modifications, SHA-256 hash mismatches, "
        "or QR-code/DigiLocker verification conflicts requiring officer review."
    )
    severity = "High"

    def evaluate(self, claims: list[Claim], case_context: dict[str, Any]) -> list[EvaluatedFinding]:
        docs_integrity = case_context.get("documents_integrity") or []
        findings: list[EvaluatedFinding] = []

        for doc_entry in docs_integrity:
            signals = doc_entry.get("signals") or []
            if not signals:
                continue

            doc_id = doc_entry.get("document_id")
            doc_name = doc_entry.get("document_name") or f"Doc #{doc_id}"
            sha256 = doc_entry.get("sha256_hash") or ""

            # Pick highest severity among signals on this document
            top_signal = max(signals, key=lambda s: _SEVERITY_RANK.get(s.get("severity", "Medium"), 2))
            severity = top_signal.get("severity", self.severity)
            signal_titles = "; ".join(s.get("title", s.get("code", "Integrity Signal")) for s in signals)
            signal_details = " | ".join(
                f"[{s.get('code')}] {s.get('detail')}" for s in signals
            )

            evidence = [
                {
                    "source_label": "single_source",
                    "document_id": doc_id,
                    "document_name": doc_name,
                    "page_number": 1,
                    "field_key": f"integrity:{s.get('code', 'SIGNAL')}",
                    "raw_value": s.get("detail") or s.get("title") or "",
                    "normalized_value": doc_entry.get("integrity_status", "flagged"),
                    "bbox": None,
                }
                for s in signals
            ]

            findings.append(
                EvaluatedFinding(
                    rule_code=self.rule_code,
                    rule_version=self.version,
                    severity=severity,
                    title=f"Document Integrity Anomaly in {doc_name}",
                    explanation=(
                        f"{doc_name} (SHA-256: {sha256[:12]}...) surfaced {len(signals)} cryptographic/metadata "
                        f"integrity signal(s): {signal_titles}. Details: {signal_details}"
                    ),
                    uncertainty_note=(
                        "Automated cryptographic and metadata checks detected an integrity anomaly; "
                        "officer verification against original issuer records is required."
                    ),
                    evidence=evidence,
                )
            )

        return findings
