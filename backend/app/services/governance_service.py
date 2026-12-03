from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

SEVERITY_RANK = {
    "Critical": 5,
    "High": 4,
    "Medium": 3,
    "Low": 2,
    "Info": 1,
}

SEVERITY_SLA_HOURS = {
    "Critical": 24,
    "High": 48,
    "Medium": 72,
    "Low": 120,
    "Info": 120,
}

SEVERITY_PRIORITY_WEIGHT = {
    "Critical": 500,
    "High": 300,
    "Medium": 150,
    "Low": 60,
    "Info": 30,
}


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_case_sla_and_priority(
    case_status: str,
    created_at: datetime,
    findings_severities: list[str],
    pending_findings_count: int,
    needs_review_fields_count: int,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    now = _as_utc(now_utc or datetime.now(timezone.utc))
    created = _as_utc(created_at)

    highest_severity: str | None = None
    if findings_severities:
        highest_severity = max(findings_severities, key=lambda s: SEVERITY_RANK.get(s, 0))

    sla_hours = SEVERITY_SLA_HOURS.get(highest_severity or "", 120)
    sla_deadline = created + timedelta(hours=sla_hours)
    remaining_hours = round((sla_deadline - now).total_seconds() / 3600.0, 1)

    is_done = case_status == "reviewed" or (len(findings_severities) > 0 and pending_findings_count == 0)
    if is_done:
        sla_status = "completed"
    elif remaining_hours < 0:
        sla_status = "breached"
    elif remaining_hours <= 12.0:
        sla_status = "at_risk"
    else:
        sla_status = "on_track"

    if is_done:
        priority_score = 0
    else:
        sev_weight = SEVERITY_PRIORITY_WEIGHT.get(highest_severity or "", 20)
        urgency_bonus = 200 if sla_status == "breached" else (100 if sla_status == "at_risk" else 0)
        priority_score = (
            sev_weight
            + (pending_findings_count * 25)
            + (needs_review_fields_count * 15)
            + urgency_bonus
        )

    return {
        "highest_severity": highest_severity,
        "sla_deadline_at": sla_deadline,
        "sla_remaining_hours": remaining_hours,
        "sla_status": sla_status,
        "priority_score": priority_score,
    }


def compute_governance_metrics_from_records(
    users: list[dict[str, Any]],
    cases: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    decisions: list[dict[str, Any]],
    fields: list[dict[str, Any]],
    rules_by_code: dict[str, str],
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    now = _as_utc(now_utc or datetime.now(timezone.utc))

    # Index findings by id and case_id
    finding_by_id = {f["id"]: f for f in findings}
    findings_by_case: dict[int, list[dict[str, Any]]] = {}
    for f in findings:
        if not f.get("superseded", False):
            findings_by_case.setdefault(f["case_id"], []).append(f)

    needs_review_by_case: Counter[int] = Counter()
    for fld in fields:
        if fld.get("review_status") == "needs_review" or fld.get("is_ambiguous"):
            needs_review_by_case[fld["case_id"]] += 1

    # Turnaround & override stats per reviewer
    all_turnarounds: list[float] = []
    reviewer_decisions: dict[int, list[dict[str, Any]]] = {}
    for d in decisions:
        reviewer_decisions.setdefault(d["decided_by"], []).append(d)
        parent_finding = finding_by_id.get(d["finding_id"])
        if parent_finding and parent_finding.get("created_at") and d.get("created_at"):
            dt_hours = max(
                0.0,
                (_as_utc(d["created_at"]) - _as_utc(parent_finding["created_at"])).total_seconds() / 3600.0,
            )
            all_turnarounds.append(dt_hours)

    user_by_id = {u["id"]: u for u in users}
    assigned_count_by_user: Counter[int] = Counter()
    reviewed_count_by_user: Counter[int] = Counter()
    for c in cases:
        uid = c.get("assigned_to_id")
        if uid is not None:
            assigned_count_by_user[uid] += 1
            if c.get("status") == "reviewed":
                reviewed_count_by_user[uid] += 1

    reviewer_turnarounds: list[dict[str, Any]] = []
    for u in users:
        uid = u["id"]
        u_decs = reviewer_decisions.get(uid, [])
        if u.get("role") != "reviewer" and assigned_count_by_user[uid] == 0 and not u_decs:
            continue
        confirmed_cnt = sum(1 for d in u_decs if d.get("decision") == "confirmed")
        dismissed_cnt = sum(1 for d in u_decs if d.get("decision") in ("dismissed", "resolved"))
        u_turnarounds: list[float] = []
        for d in u_decs:
            pf = finding_by_id.get(d["finding_id"])
            if pf and pf.get("created_at") and d.get("created_at"):
                u_turnarounds.append(
                    max(
                        0.0,
                        (_as_utc(d["created_at"]) - _as_utc(pf["created_at"])).total_seconds() / 3600.0,
                    )
                )
        avg_t = round(sum(u_turnarounds) / len(u_turnarounds), 2) if u_turnarounds else None
        override_pct = round((dismissed_cnt / len(u_decs)) * 100.0, 1) if u_decs else 0.0
        reviewer_turnarounds.append(
            {
                "user_id": uid,
                "full_name": u["full_name"],
                "email": u["email"],
                "role": u["role"],
                "assigned_cases": assigned_count_by_user[uid],
                "reviewed_cases": reviewed_count_by_user[uid],
                "decisions_count": len(u_decs),
                "confirmed_count": confirmed_cnt,
                "dismissed_count": dismissed_cnt,
                "avg_turnaround_hours": avg_t,
                "override_rate_pct": override_pct,
            }
        )

    total_decisions = len(decisions)
    overall_dismissed = sum(1 for d in decisions if d.get("decision") in ("dismissed", "resolved"))
    overall_override_pct = round((overall_dismissed / total_decisions) * 100.0, 1) if total_decisions else 0.0
    overall_avg_turnaround = round(sum(all_turnarounds) / len(all_turnarounds), 2) if all_turnarounds else None

    # Rule trigger frequency & override rates
    active_findings = [f for f in findings if not f.get("superseded", False)]
    by_rule: dict[str, list[dict[str, Any]]] = {}
    for f in active_findings:
        by_rule.setdefault(f["rule_code"], []).append(f)

    rule_trigger_frequency: list[dict[str, Any]] = []
    for r_code, r_findings in by_rule.items():
        pending_c = sum(1 for f in r_findings if f.get("reviewer_status") == "pending")
        conf_c = sum(1 for f in r_findings if f.get("reviewer_status") == "confirmed")
        dism_c = sum(1 for f in r_findings if f.get("reviewer_status") in ("dismissed", "resolved"))
        reviewed_total = conf_c + dism_c
        ovr_pct = round((dism_c / reviewed_total) * 100.0, 1) if reviewed_total else 0.0
        top_sev = max(
            (f.get("severity", "Medium") for f in r_findings),
            key=lambda s: SEVERITY_RANK.get(s, 0),
        )
        rule_trigger_frequency.append(
            {
                "rule_code": r_code,
                "rule_name": rules_by_code.get(r_code, r_code.replace("_", " ").title()),
                "total_triggers": len(r_findings),
                "pending_count": pending_c,
                "confirmed_count": conf_c,
                "dismissed_count": dism_c,
                "override_rate_pct": ovr_pct,
                "highest_severity": top_sev,
            }
        )
    rule_trigger_frequency.sort(key=lambda x: x["total_triggers"], reverse=True)

    # Case SLA & bottleneck metrics
    status_breakdown: Counter[str] = Counter()
    unassigned_cases = 0
    sla_at_risk = 0
    sla_breached = 0
    bottleneck_candidates: list[dict[str, Any]] = []

    for c in cases:
        status_breakdown[c["status"]] += 1
        if c.get("assigned_to_id") is None:
            unassigned_cases += 1

        c_findings = findings_by_case.get(c["id"], [])
        pending_cnt = sum(1 for f in c_findings if f.get("reviewer_status") == "pending")
        sla_info = compute_case_sla_and_priority(
            case_status=c["status"],
            created_at=c["created_at"],
            findings_severities=[f.get("severity", "Medium") for f in c_findings],
            pending_findings_count=pending_cnt,
            needs_review_fields_count=needs_review_by_case[c["id"]],
            now_utc=now,
        )
        if sla_info["sla_status"] == "at_risk":
            sla_at_risk += 1
        elif sla_info["sla_status"] == "breached":
            sla_breached += 1

        age_hours = round(max(0.0, (now - _as_utc(c["created_at"])).total_seconds() / 3600.0), 1)
        if sla_info["sla_status"] != "completed" and (
            pending_cnt > 0
            or c.get("assigned_to_id") is None
            or sla_info["sla_status"] in ("at_risk", "breached")
            or needs_review_by_case[c["id"]] > 0
        ):
            reasons = []
            if c.get("assigned_to_id") is None:
                reasons.append("Unassigned")
            if sla_info["sla_status"] == "breached":
                reasons.append("SLA breached")
            elif sla_info["sla_status"] == "at_risk":
                reasons.append("SLA at risk")
            if pending_cnt > 0:
                reasons.append(f"{pending_cnt} pending finding(s)")
            if needs_review_by_case[c["id"]] > 0:
                reasons.append(f"{needs_review_by_case[c['id']]} low-conf/ambiguous field(s)")

            assignee = user_by_id.get(c.get("assigned_to_id"))
            bottleneck_candidates.append(
                {
                    "case_id": c["id"],
                    "case_number": c["case_number"],
                    "institution_name": c["institution_name"],
                    "status": c["status"],
                    "assigned_to_name": assignee["full_name"] if assignee else None,
                    "pending_findings_count": pending_cnt,
                    "highest_severity": sla_info["highest_severity"],
                    "age_hours": age_hours,
                    "sla_status": sla_info["sla_status"],
                    "sla_remaining_hours": sla_info["sla_remaining_hours"],
                    "bottleneck_reason": ", ".join(reasons),
                    "_priority_score": sla_info["priority_score"],
                }
            )

    bottleneck_candidates.sort(key=lambda x: (x["_priority_score"], x["age_hours"]), reverse=True)
    for b in bottleneck_candidates:
        b.pop("_priority_score", None)

    high_sev_pending = sum(
        1
        for f in active_findings
        if f.get("reviewer_status") == "pending" and f.get("severity") in ("Critical", "High")
    )

    return {
        "total_decisions": total_decisions,
        "overall_avg_turnaround_hours": overall_avg_turnaround,
        "overall_override_rate_pct": overall_override_pct,
        "unassigned_cases_count": unassigned_cases,
        "high_severity_pending_count": high_sev_pending,
        "low_confidence_queue_count": sum(needs_review_by_case.values()),
        "sla_at_risk_count": sla_at_risk,
        "sla_breached_count": sla_breached,
        "status_breakdown": dict(status_breakdown),
        "reviewer_turnarounds": reviewer_turnarounds,
        "rule_trigger_frequency": rule_trigger_frequency,
        "top_bottlenecks": bottleneck_candidates[:8],
    }


class GovernanceService:
    @staticmethod
    def get_governance_dashboard(db: Session) -> dict[str, Any]:
        from app.models.models import (
            ApplicationCase,
            ExtractedField,
            Finding,
            ReviewDecision,
            User,
            ValidationRule,
        )

        users = [
            {
                "id": u.id,
                "full_name": u.full_name,
                "email": u.email,
                "role": u.role,
            }
            for u in db.query(User).all()
        ]
        cases = [
            {
                "id": c.id,
                "case_number": c.case_number,
                "institution_name": c.institution_name,
                "status": c.status,
                "assigned_to_id": c.assigned_to_id,
                "created_at": c.created_at,
            }
            for c in db.query(ApplicationCase).all()
        ]
        findings = [
            {
                "id": f.id,
                "case_id": f.case_id,
                "rule_code": f.rule_code,
                "severity": f.severity,
                "reviewer_status": f.reviewer_status,
                "superseded": f.superseded,
                "created_at": f.created_at,
            }
            for f in db.query(Finding).all()
        ]
        decisions = [
            {
                "id": d.id,
                "finding_id": d.finding_id,
                "decision": d.decision,
                "decided_by": d.decided_by,
                "created_at": d.created_at,
            }
            for d in db.query(ReviewDecision).all()
        ]
        fields = [
            {
                "id": f.id,
                "case_id": f.case_id,
                "review_status": f.review_status,
                "is_ambiguous": f.is_ambiguous,
            }
            for f in db.query(ExtractedField).all()
        ]
        rules_by_code = {r.rule_code: r.name for r in db.query(ValidationRule).all()}

        return compute_governance_metrics_from_records(
            users=users,
            cases=cases,
            findings=findings,
            decisions=decisions,
            fields=fields,
            rules_by_code=rules_by_code,
        )
