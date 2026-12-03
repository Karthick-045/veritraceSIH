from datetime import datetime, timedelta, timezone

from app.services.governance_service import (
    compute_case_sla_and_priority,
    compute_governance_metrics_from_records,
)


def test_compute_case_sla_and_priority_ranks_urgent_cases_higher():
    now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)

    # Critical case created 26h ago -> 24h SLA breached (-2.0h)
    crit = compute_case_sla_and_priority(
        case_status="processed",
        created_at=now - timedelta(hours=26),
        findings_severities=["Critical", "Medium"],
        pending_findings_count=2,
        needs_review_fields_count=1,
        now_utc=now,
    )
    assert crit["highest_severity"] == "Critical"
    assert crit["sla_status"] == "breached"
    assert crit["sla_remaining_hours"] == -2.0

    # Medium case created 10h ago -> 72h SLA on_track (+62.0h)
    med = compute_case_sla_and_priority(
        case_status="processed",
        created_at=now - timedelta(hours=10),
        findings_severities=["Medium"],
        pending_findings_count=1,
        needs_review_fields_count=0,
        now_utc=now,
    )
    assert med["sla_status"] == "on_track"
    assert crit["priority_score"] > med["priority_score"]

    # Reviewed case -> completed, priority 0
    done = compute_case_sla_and_priority(
        case_status="reviewed",
        created_at=now - timedelta(hours=80),
        findings_severities=["High"],
        pending_findings_count=0,
        needs_review_fields_count=0,
        now_utc=now,
    )
    assert done["sla_status"] == "completed"
    assert done["priority_score"] == 0


def test_compute_governance_metrics_calculates_turnaround_overrides_and_bottlenecks():
    now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
    users = [
        {"id": 1, "full_name": "Chief Scrutiny Officer", "email": "admin@veritrace.gov.in", "role": "admin"},
        {"id": 2, "full_name": "Verification Reviewer", "email": "officer@veritrace.gov.in", "role": "reviewer"},
    ]
    cases = [
        {
            "id": 10,
            "case_number": "CASE-10",
            "institution_name": "Alpha College",
            "status": "reviewed",
            "assigned_to_id": 2,
            "created_at": now - timedelta(hours=30),
        },
        {
            "id": 11,
            "case_number": "CASE-11",
            "institution_name": "Beta Institute",
            "status": "processed",
            "assigned_to_id": 2,
            "created_at": now - timedelta(hours=50),
        },
        {
            "id": 12,
            "case_number": "CASE-12",
            "institution_name": "Gamma Academy",
            "status": "pending",
            "assigned_to_id": None,
            "created_at": now - timedelta(hours=5),
        },
    ]
    findings = [
        {
            "id": 101,
            "case_id": 10,
            "rule_code": "CROSS_DOC_VALUE_MISMATCH",
            "severity": "Medium",
            "reviewer_status": "confirmed",
            "superseded": False,
            "created_at": now - timedelta(hours=20),
        },
        {
            "id": 102,
            "case_id": 10,
            "rule_code": "EVIDENCE_EXPIRED",
            "severity": "Medium",
            "reviewer_status": "dismissed",
            "superseded": False,
            "created_at": now - timedelta(hours=20),
        },
        {
            "id": 103,
            "case_id": 11,
            "rule_code": "CROSS_DOC_VALUE_MISMATCH",
            "severity": "High",
            "reviewer_status": "pending",
            "superseded": False,
            "created_at": now - timedelta(hours=49),
        },
    ]
    decisions = [
        {
            "id": 1,
            "finding_id": 101,
            "decision": "confirmed",
            "decided_by": 2,
            "created_at": now - timedelta(hours=16),  # 4h turnaround
        },
        {
            "id": 2,
            "finding_id": 102,
            "decision": "dismissed",
            "decided_by": 2,
            "created_at": now - timedelta(hours=10),  # 10h turnaround
        },
    ]
    fields = [
        {"id": 1, "case_id": 11, "review_status": "needs_review", "is_ambiguous": True}
    ]
    rules_by_code = {
        "CROSS_DOC_VALUE_MISMATCH": "Cross-Document Value Mismatch",
        "EVIDENCE_EXPIRED": "Expired Certificate / Evidence",
    }

    gov = compute_governance_metrics_from_records(
        users=users,
        cases=cases,
        findings=findings,
        decisions=decisions,
        fields=fields,
        rules_by_code=rules_by_code,
        now_utc=now,
    )

    assert gov["total_decisions"] == 2
    assert gov["overall_avg_turnaround_hours"] == 7.0
    assert gov["overall_override_rate_pct"] == 50.0
    assert gov["unassigned_cases_count"] == 1
    assert gov["high_severity_pending_count"] == 1
    assert gov["low_confidence_queue_count"] == 1
    assert gov["sla_breached_count"] == 1  # CASE-11 High (48h SLA) created 50h ago

    rev = gov["reviewer_turnarounds"][0]
    assert rev["user_id"] == 2
    assert rev["avg_turnaround_hours"] == 7.0
    assert rev["override_rate_pct"] == 50.0

    # CASE-11 is top bottleneck ahead of CASE-12 (CASE-10 is completed so excluded)
    assert [b["case_number"] for b in gov["top_bottlenecks"]] == ["CASE-11", "CASE-12"]
    assert gov["rule_trigger_frequency"][0]["rule_code"] == "CROSS_DOC_VALUE_MISMATCH"
    assert gov["rule_trigger_frequency"][0]["total_triggers"] == 2
