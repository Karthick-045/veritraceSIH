from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rbac import get_current_user_optional, require_admin
from app.models.models import ApplicationCase, AuditEvent, Document, ExtractedField, Finding, User
from app.schemas.schemas import ApiResponse, CaseCreate, CaseOut, CaseUpdate, UserOut
from app.services.governance_service import compute_case_sla_and_priority

router = APIRouter(prefix="/cases", tags=["Cases"])


def _build_case_out(db: Session, c: ApplicationCase, user_map: dict[int, User] | None = None) -> CaseOut:
    doc_count = db.query(Document).filter(Document.case_id == c.id).count()
    active_findings = db.query(Finding).filter(Finding.case_id == c.id, Finding.superseded == False).all()
    finding_count = len(active_findings)
    pending_count = sum(1 for f in active_findings if f.reviewer_status == "pending")
    needs_review_count = (
        db.query(ExtractedField)
        .filter(
            ExtractedField.case_id == c.id,
            (ExtractedField.review_status == "needs_review") | (ExtractedField.is_ambiguous == True),
        )
        .count()
    )

    sla_info = compute_case_sla_and_priority(
        case_status=c.status,
        created_at=c.created_at,
        findings_severities=[f.severity for f in active_findings],
        pending_findings_count=pending_count,
        needs_review_fields_count=needs_review_count,
    )

    assignee = None
    if c.assigned_to_id is not None:
        if user_map is not None:
            assignee = user_map.get(c.assigned_to_id)
        else:
            assignee = db.query(User).filter(User.id == c.assigned_to_id).first()

    return CaseOut(
        id=c.id,
        case_number=c.case_number,
        title=c.title,
        institution_name=c.institution_name,
        status=c.status,
        review_date=c.review_date,
        assigned_to_id=c.assigned_to_id,
        assigned_to_name=assignee.full_name if assignee else None,
        assigned_to_email=assignee.email if assignee else None,
        created_at=c.created_at,
        updated_at=c.updated_at,
        document_count=doc_count,
        finding_count=finding_count,
        pending_findings_count=pending_count,
        needs_review_fields_count=needs_review_count,
        highest_severity=sla_info["highest_severity"],
        sla_deadline_at=sla_info["sla_deadline_at"],
        sla_remaining_hours=sla_info["sla_remaining_hours"],
        sla_status=sla_info["sla_status"],
        priority_score=sla_info["priority_score"],
    )


@router.get("", response_model=ApiResponse[list[CaseOut]])
def list_cases(
    assigned_to_me: bool = Query(False),
    sort_by: str = Query("created_desc", pattern="^(created_desc|priority|sla_urgency)$"),
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    query = db.query(ApplicationCase)
    if assigned_to_me:
        if not current_user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required to filter assigned queue",
            )
        query = query.filter(ApplicationCase.assigned_to_id == current_user.id)

    cases = query.order_by(ApplicationCase.created_at.desc()).all()
    user_map = {u.id: u for u in db.query(User).all()}
    out = [_build_case_out(db, c, user_map=user_map) for c in cases]

    if sort_by == "priority":
        out.sort(
            key=lambda item: (
                item.priority_score,
                -(item.sla_remaining_hours if item.sla_remaining_hours is not None else 9999.0),
            ),
            reverse=True,
        )
    elif sort_by == "sla_urgency":
        out.sort(
            key=lambda item: (
                1 if item.sla_status == "completed" else 0,
                item.sla_remaining_hours if item.sla_remaining_hours is not None else 9999.0,
            )
        )

    return ApiResponse(data=out)


@router.get("/reviewers", response_model=ApiResponse[list[UserOut]])
def list_assignable_users(
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    users = db.query(User).order_by(User.id.asc()).all()
    return ApiResponse(data=[UserOut.model_validate(u) for u in users])


@router.post("", response_model=ApiResponse[CaseOut], status_code=status.HTTP_201_CREATED)
def create_case(
    payload: CaseCreate,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    existing = db.query(ApplicationCase).filter(ApplicationCase.case_number == payload.case_number.strip()).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Case with number '{payload.case_number}' already exists.",
        )

    case = ApplicationCase(
        case_number=payload.case_number.strip(),
        title=payload.title.strip(),
        institution_name=payload.institution_name.strip(),
        status="pending",
        review_date=payload.review_date,
        assigned_to_id=current_user.id if current_user else None,
    )
    db.add(case)
    db.commit()
    db.refresh(case)

    audit = AuditEvent(
        case_id=case.id,
        user_id=current_user.id if current_user else None,
        event_type="CASE_CREATED",
        payload={
            "case_number": case.case_number,
            "title": case.title,
            "institution_name": case.institution_name,
        },
    )
    db.add(audit)
    db.commit()

    return ApiResponse(data=_build_case_out(db, case))


@router.get("/{id}", response_model=ApiResponse[CaseOut])
def get_case(id: int, db: Session = Depends(get_db)):
    case = db.query(ApplicationCase).filter(ApplicationCase.id == id).first()
    if not case:
        raise HTTPException(status_code=404, detail=f"Case with ID {id} not found")
    return ApiResponse(data=_build_case_out(db, case))


@router.patch("/{id}", response_model=ApiResponse[CaseOut])
def update_case(
    id: int,
    payload: CaseUpdate,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    case = db.query(ApplicationCase).filter(ApplicationCase.id == id).first()
    if not case:
        raise HTTPException(status_code=404, detail=f"Case with ID {id} not found")

    if payload.title is not None:
        case.title = payload.title.strip()
    if payload.institution_name is not None:
        case.institution_name = payload.institution_name.strip()
    if payload.status is not None:
        case.status = payload.status
    if payload.review_date is not None:
        case.review_date = payload.review_date

    # Explicit assignment / unassignment support (if assigned_to_id field was supplied)
    if "assigned_to_id" in payload.model_fields_set:
        if current_user is not None and current_user.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Chief Scrutiny Officers (Admin) can reassign cases.",
            )
        old_assignee = case.assigned_to_id
        case.assigned_to_id = payload.assigned_to_id
        if old_assignee != payload.assigned_to_id:
            db.add(
                AuditEvent(
                    case_id=case.id,
                    user_id=current_user.id if current_user else None,
                    event_type="CASE_ASSIGNED",
                    payload={
                        "old_assigned_to_id": old_assignee,
                        "new_assigned_to_id": payload.assigned_to_id,
                    },
                )
            )

    db.commit()
    db.refresh(case)
    return ApiResponse(data=_build_case_out(db, case))
