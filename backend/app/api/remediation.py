from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rbac import get_current_user_optional
from app.models.models import Finding, User
from app.schemas.schemas import ApiResponse
from app.services.remediation_service import RemediationReportOut, RemediationService

router = APIRouter(tags=["Remediation & Explainability"])


@router.post("/cases/{case_id}/remediation-report", response_model=ApiResponse[RemediationReportOut])
def generate_case_remediation_report(
    case_id: int,
    use_llm: bool = Query(True),
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    service = RemediationService()
    report = service.generate_case_remediation(
        db=db,
        case_id=case_id,
        use_llm=use_llm,
        user_id=current_user.id if current_user else None,
    )
    return ApiResponse(data=report)


@router.post("/findings/{finding_id}/remediation", response_model=ApiResponse[RemediationReportOut])
def generate_finding_remediation(
    finding_id: int,
    use_llm: bool = Query(True),
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    finding = db.query(Finding).filter(Finding.id == finding_id).first()
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    service = RemediationService()
    report = service.generate_case_remediation(
        db=db,
        case_id=finding.case_id,
        finding_id=finding.id,
        use_llm=use_llm,
        user_id=current_user.id if current_user else None,
    )
    return ApiResponse(data=report)
