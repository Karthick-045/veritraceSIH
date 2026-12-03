import os
import re
from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import Document, DocumentPage, AuditEvent
from app.services.layout_parser import SuryaOCRAdapter

try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None

try:
    from pdfminer.high_level import extract_pages as pdfminer_extract_pages
    from pdfminer.layout import LTChar, LTContainer, LTTextLine
except Exception:
    pdfminer_extract_pages = None
    LTChar = None
    LTContainer = None
    LTTextLine = None

try:
    import pytesseract
except ImportError:
    pytesseract = None


class ExtractionService:
    @staticmethod
    def _run_tesseract(pil_img: Image.Image) -> tuple[str, float, list[dict]]:
        if not pytesseract:
            return "", 0.0, []
        try:
            ocr_data = pytesseract.image_to_data(pil_img, output_type=pytesseract.Output.DICT)
            img_w, img_h = pil_img.size
            img_w = max(1, img_w)
            img_h = max(1, img_h)

            layout_data = []
            ocr_words = []
            total_conf = 0.0
            conf_count = 0

            for i in range(len(ocr_data["text"])):
                t = ocr_data["text"][i].strip()
                if not t:
                    continue
                ocr_words.append(t)
                raw_conf = ocr_data["conf"][i]
                c = float(raw_conf) / 100.0 if str(raw_conf) != "-1" else 0.5
                c = max(0.0, min(1.0, c))
                total_conf += c
                conf_count += 1
                l, top, w, h = (
                    ocr_data["left"][i],
                    ocr_data["top"][i],
                    ocr_data["width"][i],
                    ocr_data["height"][i],
                )
                layout_data.append(
                    {
                        "text": t,
                        "bbox": {
                            "x0": round(max(0.0, min(1.0, l / img_w)), 4),
                            "y0": round(max(0.0, min(1.0, top / img_h)), 4),
                            "x1": round(max(0.0, min(1.0, (l + w) / img_w)), 4),
                            "y1": round(max(0.0, min(1.0, (top + h) / img_h)), 4),
                        },
                        "confidence": round(c, 2),
                    }
                )

            full_text = " ".join(ocr_words)
            confidence = round(total_conf / conf_count, 2) if conf_count > 0 else 0.0
            return full_text, confidence, layout_data
        except Exception:
            return "", 0.0, []

    @staticmethod
    def _run_ocr_on_image(image_path: str) -> tuple[str, float, list[dict], str]:
        backend_pref = (settings.LAYOUT_OCR_BACKEND or "auto").lower()

        # Prefer Surya OCR if explicitly requested or auto-available on scanned images
        if backend_pref in ("surya", "auto") and SuryaOCRAdapter.is_available():
            try:
                text, conf, layout_data = SuryaOCRAdapter.extract_page(image_path)
                if text.strip():
                    return text, conf, layout_data, "Surya-OCR"
            except Exception:
                if backend_pref == "surya":
                    return "", 0.0, [], "Surya-OCR"

        try:
            pil_img = Image.open(image_path)
            text, conf, layout_data = ExtractionService._run_tesseract(pil_img)
            engine = "Tesseract-OCR" if text.strip() else "Image-NoOCR"
            return text, conf, layout_data, engine
        except Exception:
            return "", 0.0, [], "Image-NoOCR"

    @staticmethod
    def _extract_pdf_with_pdfminer(
        db: Session,
        document: Document,
        file_path: str,
        doc_dir: str,
    ) -> list[DocumentPage]:
        if pdfminer_extract_pages is None:
            raise RuntimeError("Neither PyMuPDF (fitz) nor pdfminer.six is available.")

        pages_out: list[DocumentPage] = []

        def _collect_text_lines(obj):
            if LTTextLine is not None and isinstance(obj, LTTextLine):
                yield obj
            elif LTContainer is not None and isinstance(obj, LTContainer):
                for child in obj:
                    yield from _collect_text_lines(child)

        for page_idx, page_layout in enumerate(pdfminer_extract_pages(file_path)):
            page_num = page_idx + 1
            page_width = float(getattr(page_layout, "width", 612.0) or 612.0)
            page_height = float(getattr(page_layout, "height", 792.0) or 792.0)

            layout_data: list[dict] = []
            lines_text: list[str] = []

            for line in _collect_text_lines(page_layout):
                line_str = line.get_text().strip()
                if not line_str:
                    continue
                lines_text.append(line_str)

                # Build word boxes from character items when available, or split line bbox proportionally
                chars = [c for c in line if LTChar is not None and isinstance(c, LTChar)]
                if chars:
                    cur_chars = []
                    for ch in chars:
                        txt = ch.get_text()
                        if txt.isspace():
                            if cur_chars:
                                word_txt = "".join(c.get_text() for c in cur_chars).strip()
                                if word_txt:
                                    x0 = min(c.bbox[0] for c in cur_chars)
                                    y0_b = min(c.bbox[1] for c in cur_chars)
                                    x1 = max(c.bbox[2] for c in cur_chars)
                                    y1_b = max(c.bbox[3] for c in cur_chars)
                                    layout_data.append({
                                        "text": word_txt,
                                        "bbox": {
                                            "x0": round(max(0.0, min(1.0, x0 / page_width)), 4),
                                            "y0": round(max(0.0, min(1.0, 1.0 - (y1_b / page_height))), 4),
                                            "x1": round(max(0.0, min(1.0, x1 / page_width)), 4),
                                            "y1": round(max(0.0, min(1.0, 1.0 - (y0_b / page_height))), 4),
                                        },
                                        "confidence": 0.96,
                                    })
                                cur_chars = []
                        else:
                            cur_chars.append(ch)
                    if cur_chars:
                        word_txt = "".join(c.get_text() for c in cur_chars).strip()
                        if word_txt:
                            x0 = min(c.bbox[0] for c in cur_chars)
                            y0_b = min(c.bbox[1] for c in cur_chars)
                            x1 = max(c.bbox[2] for c in cur_chars)
                            y1_b = max(c.bbox[3] for c in cur_chars)
                            layout_data.append({
                                "text": word_txt,
                                "bbox": {
                                    "x0": round(max(0.0, min(1.0, x0 / page_width)), 4),
                                    "y0": round(max(0.0, min(1.0, 1.0 - (y1_b / page_height))), 4),
                                    "x1": round(max(0.0, min(1.0, x1 / page_width)), 4),
                                    "y1": round(max(0.0, min(1.0, 1.0 - (y0_b / page_height))), 4),
                                },
                                "confidence": 0.96,
                            })
                else:
                    words = re.split(r"\s+", line_str)
                    lx0, ly0_b, lx1, ly1_b = line.bbox
                    total_chars = max(1, sum(len(w) for w in words))
                    cursor = lx0
                    lw = max(1.0, lx1 - lx0)
                    for w in words:
                        ww = lw * (len(w) / total_chars)
                        layout_data.append({
                            "text": w,
                            "bbox": {
                                "x0": round(max(0.0, min(1.0, cursor / page_width)), 4),
                                "y0": round(max(0.0, min(1.0, 1.0 - (ly1_b / page_height))), 4),
                                "x1": round(max(0.0, min(1.0, (cursor + ww) / page_width)), 4),
                                "y1": round(max(0.0, min(1.0, 1.0 - (ly0_b / page_height))), 4),
                            },
                            "confidence": 0.95,
                        })
                        cursor += ww

            # Render layout-faithful PNG preview so EvidenceLens highlights align 1:1
            img_w = 1100
            img_h = max(400, int(round(img_w * (page_height / page_width))))
            img = Image.new("RGB", (img_w, img_h), color=(255, 255, 255))
            draw = ImageDraw.Draw(img)
            for item in layout_data:
                b = item["bbox"]
                px = int(b["x0"] * img_w)
                py = int(b["y0"] * img_h)
                draw.text((px, py), item["text"], fill=(15, 23, 42))

            image_filename = f"doc_{document.id}_page_{page_num}.png"
            image_path = os.path.join(doc_dir, image_filename)
            img.save(image_path)

            full_text = "\n".join(lines_text)
            engine = "pdfminer.six"
            confidence = 0.96 if len(full_text.strip()) >= 20 else 0.0

            if len(full_text.strip()) < 20 or settings.LAYOUT_OCR_BACKEND == "surya":
                ocr_text, ocr_conf, ocr_layout, ocr_engine = ExtractionService._run_ocr_on_image(image_path)
                if ocr_text.strip() and (len(ocr_text.strip()) > len(full_text.strip()) or settings.LAYOUT_OCR_BACKEND == "surya"):
                    full_text = ocr_text
                    confidence = ocr_conf
                    layout_data = ocr_layout
                    engine = ocr_engine

            doc_page = DocumentPage(
                document_id=document.id,
                page_number=page_num,
                extracted_text=full_text,
                ocr_engine=engine,
                mean_confidence=confidence,
                layout_data=layout_data,
                image_path=image_path,
            )
            db.add(doc_page)
            pages_out.append(doc_page)

        return pages_out

    @staticmethod
    def _extract_pdf_with_pymupdf(
        db: Session,
        document: Document,
        file_path: str,
        doc_dir: str,
    ) -> list[DocumentPage]:
        pages_out: list[DocumentPage] = []
        pdf_doc = fitz.open(file_path)
        try:
            for page_idx in range(len(pdf_doc)):
                page_num = page_idx + 1
                page = pdf_doc[page_idx]
                rect = page.rect
                page_width = rect.width or 1.0
                page_height = rect.height or 1.0

                # Render page image for Evidence Lens & layout/VLM analysis
                pix = page.get_pixmap(dpi=150)
                image_filename = f"doc_{document.id}_page_{page_num}.png"
                image_path = os.path.join(doc_dir, image_filename)
                pix.save(image_path)

                # Extract words with bounding boxes: (x0, y0, x1, y1, word, block_no, line_no, word_no)
                words = page.get_text("words")
                layout_data = []

                for w in words:
                    x0, y0, x1, y1, text = w[0], w[1], w[2], w[3], w[4]
                    norm_bbox = {
                        "x0": round(max(0.0, min(1.0, x0 / page_width)), 4),
                        "y0": round(max(0.0, min(1.0, y0 / page_height)), 4),
                        "x1": round(max(0.0, min(1.0, x1 / page_width)), 4),
                        "y1": round(max(0.0, min(1.0, y1 / page_height)), 4),
                    }
                    layout_data.append(
                        {
                            "text": text,
                            "bbox": norm_bbox,
                            "confidence": 0.98,
                        }
                    )

                full_text = page.get_text()
                engine = "PyMuPDF"
                confidence = 0.98 if len(full_text.strip()) >= 20 else 0.0

                # If PyMuPDF returned sparse text (scanned PDF) or Surya is explicitly selected, run OCR
                if len(full_text.strip()) < 20 or settings.LAYOUT_OCR_BACKEND == "surya":
                    ocr_text, ocr_conf, ocr_layout, ocr_engine = ExtractionService._run_ocr_on_image(image_path)
                    if ocr_text.strip() and (len(ocr_text.strip()) > len(full_text.strip()) or settings.LAYOUT_OCR_BACKEND == "surya"):
                        full_text = ocr_text
                        confidence = ocr_conf
                        layout_data = ocr_layout
                        engine = ocr_engine

                doc_page = DocumentPage(
                    document_id=document.id,
                    page_number=page_num,
                    extracted_text=full_text,
                    ocr_engine=engine,
                    mean_confidence=confidence,
                    layout_data=layout_data,
                    image_path=image_path,
                )
                db.add(doc_page)
                pages_out.append(doc_page)
        finally:
            pdf_doc.close()

        return pages_out

    @staticmethod
    def extract_document(db: Session, document: Document, user_id: int | None = None) -> list[DocumentPage]:
        file_path = document.file_path
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Document file {file_path} not found")

        # Clear existing pages if reprocessing
        db.query(DocumentPage).filter(DocumentPage.document_id == document.id).delete()
        db.commit()

        pages_out = []
        doc_dir = os.path.dirname(file_path)

        if document.original_filename.lower().endswith(".pdf"):
            if fitz is None:
                pages_out = ExtractionService._extract_pdf_with_pdfminer(
                    db=db,
                    document=document,
                    file_path=file_path,
                    doc_dir=doc_dir,
                )
            else:
                pages_out = ExtractionService._extract_pdf_with_pymupdf(
                    db=db,
                    document=document,
                    file_path=file_path,
                    doc_dir=doc_dir,
                )
        else:
            # Direct image file (scanned PNG/JPG/TIFF)
            image_path = file_path
            full_text, confidence, layout_data, engine = ExtractionService._run_ocr_on_image(image_path)

            doc_page = DocumentPage(
                document_id=document.id,
                page_number=1,
                extracted_text=full_text,
                ocr_engine=engine,
                mean_confidence=confidence,
                layout_data=layout_data,
                image_path=image_path,
            )
            db.add(doc_page)
            pages_out.append(doc_page)

        document.status = "extracted"
        db.commit()

        # Audit event
        audit = AuditEvent(
            case_id=document.case_id,
            user_id=user_id,
            event_type="OCR_EXTRACTED",
            payload={
                "document_id": document.id,
                "pages_count": len(pages_out),
                "engine": pages_out[0].ocr_engine if pages_out else "None",
                "mean_confidence": pages_out[0].mean_confidence if pages_out else 0.0,
            },
        )
        db.add(audit)
        db.commit()

        return pages_out
