from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import threading
from typing import TYPE_CHECKING, Any, Callable
import uuid

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from app.models.models import BulkJobItem, Document, ProcessingJob

_DEFAULT_MAX_WORKERS = 4


def compute_progress_pct(
    completed_files: int,
    failed_files: int,
    total_files: int,
    analyzing_done: bool = False,
    will_run_analysis: bool = True,
) -> float:
    if total_files <= 0:
        return 100.0
    processed = completed_files + failed_files
    # Reserve final 10% for rule-engine analysis when enabled
    extraction_weight = 90.0 if will_run_analysis else 100.0
    base = (min(processed, total_files) / total_files) * extraction_weight
    if analyzing_done or (processed >= total_files and not will_run_analysis):
        return 100.0
    return round(min(99.0, base), 1)


def run_concurrent_tasks(
    tasks: list[Any],
    worker_fn: Callable[[Any], Any],
    max_workers: int = _DEFAULT_MAX_WORKERS,
    on_item_done: Callable[[Any, Any | None, Exception | None], None] | None = None,
) -> tuple[list[Any], list[tuple[Any, Exception]]]:
    """
    Executes `worker_fn` concurrently across `tasks` using a bounded ThreadPoolExecutor
    and notifies `on_item_done` safely on each completion.
    """
    if not tasks:
        return [], []

    pool_size = max(1, min(max_workers, len(tasks)))
    results: list[Any] = []
    errors: list[tuple[Any, Exception]] = []
    callback_lock = threading.Lock()

    with ThreadPoolExecutor(max_workers=pool_size) as executor:
        future_map = {executor.submit(worker_fn, item): item for item in tasks}
        for future in as_completed(future_map):
            item = future_map[future]
            try:
                res = future.result()
                results.append(res)
                if on_item_done:
                    with callback_lock:
                        on_item_done(item, res, None)
            except Exception as exc:
                errors.append((item, exc))
                if on_item_done:
                    with callback_lock:
                        on_item_done(item, None, exc)

    return results, errors


class JobQueueService:
    """Manages asynchronous bulk-upload processing jobs with concurrent workers and DB status tracking."""

    @staticmethod
    def create_bulk_job(
        db: Session,
        case_id: int,
        documents: list[Document],
        run_analysis: bool = True,
        use_vlm: bool | None = None,
        user_id: int | None = None,
    ) -> ProcessingJob:
        from app.models.models import AuditEvent, BulkJobItem, ProcessingJob

        job = ProcessingJob(
            job_key=uuid.uuid4().hex[:12].upper(),
            case_id=case_id,
            status="queued",
            current_stage="queued",
            total_files=len(documents),
            completed_files=0,
            failed_files=0,
            progress_pct=0.0,
            run_analysis=run_analysis,
            use_vlm=use_vlm,
            created_by=user_id,
        )
        db.add(job)
        db.flush()

        for doc in documents:
            db.add(
                BulkJobItem(
                    job_id=job.id,
                    document_id=doc.id,
                    filename=doc.original_filename,
                    doc_type=doc.doc_type,
                    status="queued",
                    stage_detail="Queued for layout extraction",
                )
            )

        db.add(
            AuditEvent(
                case_id=case_id,
                user_id=user_id,
                event_type="BULK_JOB_QUEUED",
                payload={
                    "job_id": job.id,
                    "job_key": job.job_key,
                    "total_files": len(documents),
                    "run_analysis": run_analysis,
                },
            )
        )
        db.commit()
        db.refresh(job)
        return job

    @staticmethod
    def serialize_job(db: Session, job: ProcessingJob) -> dict[str, Any]:
        from app.models.models import ApplicationCase

        case = db.query(ApplicationCase).filter(ApplicationCase.id == job.case_id).first()
        return {
            "id": job.id,
            "job_key": job.job_key,
            "case_id": job.case_id,
            "case_number": case.case_number if case else None,
            "institution_name": case.institution_name if case else None,
            "status": job.status,
            "current_stage": job.current_stage,
            "total_files": job.total_files,
            "completed_files": job.completed_files,
            "failed_files": job.failed_files,
            "progress_pct": job.progress_pct,
            "run_analysis": job.run_analysis,
            "use_vlm": job.use_vlm,
            "error_message": job.error_message,
            "created_at": job.created_at,
            "started_at": job.started_at,
            "finished_at": job.finished_at,
            "items": [
                {
                    "id": item.id,
                    "document_id": item.document_id,
                    "filename": item.filename,
                    "doc_type": item.doc_type,
                    "status": item.status,
                    "stage_detail": item.stage_detail,
                    "error_message": item.error_message,
                    "started_at": item.started_at,
                    "finished_at": item.finished_at,
                }
                for item in sorted(job.items, key=lambda x: x.id)
            ],
        }

    @staticmethod
    def process_bulk_job(
        job_id: int,
        session_factory: Callable[[], Session] | None = None,
        max_workers: int = _DEFAULT_MAX_WORKERS,
    ) -> None:
        """
        Executes a bulk ingestion job asynchronously in a FastAPI BackgroundTask:
        1. Runs layout-aware OCR, field extraction, and cryptographic tamper checks concurrently.
        2. Updates per-document item status and overall progress percentage in real time.
        3. Triggers the deterministic RuleEngine once bundle extraction finishes.
        """
        from app.core.database import SessionLocal
        from app.models.models import AuditEvent, BulkJobItem, Document, ProcessingJob
        from app.services.document_service import DocumentService
        from app.services.extraction_service import ExtractionService
        from app.services.field_extractor import FieldExtractor
        from app.services.rule_engine import RuleEngine

        mk_session = session_factory or SessionLocal
        db_lock = threading.Lock()

        db = mk_session()
        try:
            job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
            if not job:
                return

            job.status = "processing"
            job.current_stage = "extracting"
            job.started_at = datetime.now(timezone.utc)
            db.commit()

            item_specs = [
                (item.id, item.document_id)
                for item in db.query(BulkJobItem).filter(BulkJobItem.job_id == job_id).all()
            ]
            use_vlm = job.use_vlm
            run_analysis = job.run_analysis
            case_id = job.case_id
            user_id = job.created_by
            total_files = job.total_files
        finally:
            db.close()

        def _process_single_item(spec: tuple[int, int | None]) -> tuple[int, bool, str | None]:
            item_id, doc_id = spec
            worker_db = mk_session()
            try:
                with db_lock:
                    item_row = worker_db.query(BulkJobItem).filter(BulkJobItem.id == item_id).first()
                    if item_row:
                        item_row.status = "extracting"
                        item_row.stage_detail = "Running Layout OCR & Field Extraction"
                        item_row.started_at = datetime.now(timezone.utc)
                        worker_db.commit()

                if not doc_id:
                    raise ValueError("Missing document reference for bulk item")

                with db_lock:
                    doc = worker_db.query(Document).filter(Document.id == doc_id).first()
                    if not doc:
                        raise ValueError(f"Document #{doc_id} not found")

                    pages = ExtractionService.extract_document(db=worker_db, document=doc, user_id=user_id)
                    for page in pages:
                        FieldExtractor.extract_fields_from_page(
                            db=worker_db,
                            page=page,
                            doc=doc,
                            use_vlm=use_vlm,
                        )
                    DocumentService.verify_document_integrity(
                        db=worker_db,
                        document=doc,
                        user_id=user_id,
                    )

                return item_id, True, None
            except Exception as exc:
                return item_id, False, str(exc)
            finally:
                worker_db.close()

        def _on_item_done(spec: tuple[int, int | None], res: Any, exc: Exception | None) -> None:
            item_id, _ = spec
            ok = bool(res[1]) if (res is not None and exc is None) else False
            err_msg = str(exc) if exc is not None else (res[2] if res is not None else "Unknown error")

            with db_lock:
                prog_db = mk_session()
                try:
                    item_row = prog_db.query(BulkJobItem).filter(BulkJobItem.id == item_id).first()
                    job_row = prog_db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
                    if item_row:
                        item_row.status = "completed" if ok else "failed"
                        item_row.stage_detail = "Extracted & Verified" if ok else "Failed"
                        item_row.error_message = None if ok else err_msg
                        item_row.finished_at = datetime.now(timezone.utc)
                    if job_row:
                        if ok:
                            job_row.completed_files += 1
                        else:
                            job_row.failed_files += 1
                        job_row.progress_pct = compute_progress_pct(
                            completed_files=job_row.completed_files,
                            failed_files=job_row.failed_files,
                            total_files=total_files,
                            analyzing_done=False,
                            will_run_analysis=run_analysis,
                        )
                    prog_db.commit()
                finally:
                    prog_db.close()

        run_concurrent_tasks(
            tasks=item_specs,
            worker_fn=_process_single_item,
            max_workers=max_workers,
            on_item_done=_on_item_done,
        )

        # Final stage: run RuleEngine across the newly extracted bundle and finalize status
        final_db = mk_session()
        try:
            job = final_db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
            if not job:
                return

            if run_analysis and job.completed_files > 0:
                job.current_stage = "analyzing"
                final_db.commit()
                try:
                    RuleEngine.execute_analysis(db=final_db, case_id=case_id, user_id=user_id)
                except Exception as exc:
                    job.error_message = f"Rule analysis warning: {exc}"

            if job.failed_files == 0:
                job.status = "completed"
            elif job.completed_files > 0:
                job.status = "completed_with_errors"
            else:
                job.status = "failed"

            job.current_stage = "completed" if job.status != "failed" else "failed"
            job.progress_pct = 100.0
            job.finished_at = datetime.now(timezone.utc)

            final_db.add(
                AuditEvent(
                    case_id=case_id,
                    user_id=user_id,
                    event_type="BULK_JOB_COMPLETED",
                    payload={
                        "job_id": job.id,
                        "job_key": job.job_key,
                        "status": job.status,
                        "completed_files": job.completed_files,
                        "failed_files": job.failed_files,
                    },
                )
            )
            final_db.commit()
        finally:
            final_db.close()
