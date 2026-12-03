import json
import os
from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, File, Form, Query, Response, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.rbac import get_current_user_optional
from app.models.models import Document, DocumentPage, ExtractedField, FindingEvidence, User
from app.schemas.schemas import DocumentOut, DocumentPageOut, ProcessingJobOut, ApiResponse
from app.services.document_service import DocumentService
from app.services.extraction_service import ExtractionService
from app.services.field_extractor import FieldExtractor
from app.services.job_queue_service import JobQueueService

router = APIRouter(tags=["Documents"])

@router.post("/cases/{case_id}/documents", response_model=ApiResponse[DocumentOut])
def upload_document(
    case_id: int,
    file: UploadFile = File(...),
    doc_type: str = Form("general"),
    use_vlm: Optional[bool] = Form(None),
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional)
):
    user_id = current_user.id if current_user else None
    # 1. Save document
    doc = DocumentService.save_and_create_document(
        db=db,
        case_id=case_id,
        file=file,
        doc_type=doc_type,
        user_id=user_id
    )

    # 2. Extract text, layout, and page images
    pages = ExtractionService.extract_document(db=db, document=doc, user_id=user_id)

    # 3. Extract fields from each page (Layout-aware + VLM fallback)
    for p in pages:
        FieldExtractor.extract_fields_from_page(db=db, page=p, doc=doc, use_vlm=use_vlm)

    # 4. Run full cryptographic, PDF signature/metadata, QR & DigiLocker verification
    DocumentService.verify_document_integrity(db=db, document=doc, user_id=user_id)

    return ApiResponse(data=DocumentOut.model_validate(doc))


@router.post(
    "/cases/{case_id}/documents/bulk",
    response_model=ApiResponse[ProcessingJobOut],
    status_code=status.HTTP_202_ACCEPTED,
)
def bulk_upload_documents(
    case_id: int,
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    doc_type: str = Form("general"),
    doc_types: Optional[str] = Form(None),
    use_vlm: Optional[bool] = Form(None),
    run_analysis: bool = Form(True),
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    if not files:
        raise HTTPException(status_code=400, detail="At least one file is required for bulk upload")

    parsed_doc_types: list[str] = []
    if doc_types:
        try:
            loaded = json.loads(doc_types)
            if isinstance(loaded, list):
                parsed_doc_types = [str(x) for x in loaded]
        except Exception:
            parsed_doc_types = [t.strip() for t in doc_types.split(",") if t.strip()]

    user_id = current_user.id if current_user else None
    saved_docs: list[Document] = []
    for idx, f in enumerate(files):
        dtype = parsed_doc_types[idx] if idx < len(parsed_doc_types) else doc_type
        doc = DocumentService.save_and_create_document(
            db=db,
            case_id=case_id,
            file=f,
            doc_type=dtype,
            user_id=user_id,
        )
        saved_docs.append(doc)

    job = JobQueueService.create_bulk_job(
        db=db,
        case_id=case_id,
        documents=saved_docs,
        run_analysis=run_analysis,
        use_vlm=use_vlm,
        user_id=user_id,
    )
    background_tasks.add_task(JobQueueService.process_bulk_job, job.id)
    return ApiResponse(data=ProcessingJobOut(**JobQueueService.serialize_job(db, job)))

@router.get("/cases/{case_id}/documents", response_model=ApiResponse[list[DocumentOut]])
def list_case_documents(case_id: int, db: Session = Depends(get_db)):
    docs = db.query(Document).filter(Document.case_id == case_id).all()
    return ApiResponse(data=[DocumentOut.model_validate(d) for d in docs])

@router.get("/documents/{document_id}/pages/{page_num}", response_model=ApiResponse[DocumentPageOut])
def get_document_page(document_id: int, page_num: int, db: Session = Depends(get_db)):
    page = db.query(DocumentPage).filter(
        DocumentPage.document_id == document_id,
        DocumentPage.page_number == page_num
    ).first()
    if not page:
        raise HTTPException(status_code=404, detail="Page not found")

    has_img = bool(page.image_path and os.path.exists(page.image_path))
    out = DocumentPageOut(
        page_number=page.page_number,
        extracted_text=page.extracted_text,
        ocr_engine=page.ocr_engine,
        mean_confidence=page.mean_confidence,
        layout_data=page.layout_data,
        has_image=has_img
    )
    return ApiResponse(data=out)

@router.get("/documents/{document_id}/pages/{page_num}/image")
def get_document_page_image(document_id: int, page_num: int, db: Session = Depends(get_db)):
    page = db.query(DocumentPage).filter(
        DocumentPage.document_id == document_id,
        DocumentPage.page_number == page_num
    ).first()
    if not page or not page.image_path or not os.path.exists(page.image_path):
        raise HTTPException(status_code=404, detail="Page image not found")

    with open(page.image_path, "rb") as f:
        img_bytes = f.read()

    return Response(content=img_bytes, media_type="image/png")

@router.post("/documents/{document_id}/reprocess", response_model=ApiResponse[DocumentOut])
def reprocess_document(
    document_id: int,
    use_vlm: Optional[bool] = Query(None),
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    # Replace stale automated fields cleanly without breaking historical FindingEvidence snapshots
    stale_field_ids = [
        f.id
        for f in db.query(ExtractedField)
        .filter(ExtractedField.document_id == doc.id, ExtractedField.review_status != "corrected")
        .all()
    ]
    if stale_field_ids:
        db.query(FindingEvidence).filter(FindingEvidence.field_id.in_(stale_field_ids)).update(
            {"field_id": None}, synchronize_session=False
        )
        db.query(ExtractedField).filter(ExtractedField.id.in_(stale_field_ids)).delete(
            synchronize_session=False
        )
        db.commit()

    pages = ExtractionService.extract_document(db=db, document=doc, user_id=current_user.id if current_user else None)
    for p in pages:
        FieldExtractor.extract_fields_from_page(db=db, page=p, doc=doc, use_vlm=use_vlm)

    DocumentService.verify_document_integrity(
        db=db,
        document=doc,
        user_id=current_user.id if current_user else None,
    )

    return ApiResponse(data=DocumentOut.model_validate(doc))


@router.post("/documents/{document_id}/verify-integrity", response_model=ApiResponse[DocumentOut])
def verify_document_integrity(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    DocumentService.verify_document_integrity(
        db=db,
        document=doc,
        user_id=current_user.id if current_user else None,
    )
    return ApiResponse(data=DocumentOut.model_validate(doc))
