from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.models import ProcessingJob
from app.schemas.schemas import ApiResponse, ProcessingJobOut
from app.services.job_queue_service import JobQueueService

router = APIRouter(prefix="/jobs", tags=["Background Jobs"])


@router.get("", response_model=ApiResponse[list[ProcessingJobOut]])
def list_processing_jobs(
    case_id: Optional[int] = Query(None),
    active_only: bool = Query(False),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    query = db.query(ProcessingJob)
    if case_id is not None:
        query = query.filter(ProcessingJob.case_id == case_id)
    if active_only:
        query = query.filter(ProcessingJob.status.in_(["queued", "processing"]))

    jobs = query.order_by(ProcessingJob.created_at.desc()).limit(limit).all()
    return ApiResponse(
        data=[ProcessingJobOut(**JobQueueService.serialize_job(db, j)) for j in jobs]
    )


@router.get("/{job_id}", response_model=ApiResponse[ProcessingJobOut])
def get_processing_job(job_id: int, db: Session = Depends(get_db)):
    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Processing job not found")
    return ApiResponse(data=ProcessingJobOut(**JobQueueService.serialize_job(db, job)))
