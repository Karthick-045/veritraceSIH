from __future__ import annotations

from dataclasses import dataclass
import re
from typing import TYPE_CHECKING, Any

from app.core.config import settings
from app.services.layout_parser import SpatialLayoutParser

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from app.models.models import Document, DocumentPage, ExtractedField
from app.services.normalization_service import NormalizationService
from app.services.vlm_extractor import (
    GeminiVLMExtractor,
    LayoutLMv3Extractor,
    TARGET_FIELD_KEYS,
)

PATTERNS = {
    "institution_name": [
        r"(?:Name of (?:the )?(?:Institution|College|Institute|Trust|Society)|Institution Name)\s*(?:[:\-]\s*|\n\s*)([^\n\r,]+(?:Institute|College|University|Academy|Technology|Engineering|Tech & Mgmt)[^\n\r]*)",
        r"(?:Institution|College|Institute)\s*(?:[:\-]\s*|\n\s*)([^\n\r]+)",
        r"(?:This is to certify that|Granted to)\s+([^\n\r,]+(?:Institute|College|Technology|Engineering)[^\n\r]*)",
    ],
    "institution_id": [
        r"(?:AICTE\s*(?:File|Permanent|App)?\s*ID|Institution\s*ID|Permanent AICTE ID|Application\s*No\.?)\s*(?:[:\-]\s*|\n\s*)([A-Za-z0-9\-_/]+)",
        r"(?:File No\.?|Ref No\.?)\s*(?:[:\-]\s*|\n\s*)([A-Za-z0-9\-_/]+)",
    ],
    "academic_year": [
        r"(?:Academic Year|Session|Period)\s*(?:[:\-]?\s*|\n\s*)(\d{4}\s*[-/]\s*(?:\d{4}|\d{2}))",
        r"(?:Academic Year\s+)(\d{4}\s*[-/]\s*(?:\d{4}|\d{2}))",
    ],
    "issue_date": [
        r"(?:Date of Issue|Issue Date|Issued on|Dated)\s*(?:[:\-]?\s*|\n\s*)([0-9]{1,2}[/\-\.][0-9]{1,2}[/\-\.][0-9]{2,4}|[A-Za-z]+ \d{1,2}, \d{4}|\d{1,2} [A-Za-z]+ \d{4})",
        r"(?:Date)\s*(?:[:\-]\s*|\n\s*)([0-9]{1,2}[/\-\.][0-9]{1,2}[/\-\.][0-9]{2,4})",
    ],
    "valid_until": [
        r"(?:Valid Until|Valid Up to|Valid Upto|Expiry Date|Validity Period|Expires on|Valid Till)\s*(?:[:\-]?\s*|\n\s*)([0-9]{1,2}[/\-\.][0-9]{1,2}[/\-\.][0-9]{2,4}|[A-Za-z]+ \d{1,2}, \d{4}|\d{1,2} [A-Za-z]+ \d{4})",
    ],
    "land_area": [
        r"(?:Total Land Area|Land Area|Site Area(?:\s*/\s*Campus Area)?|Campus Area)\s*(?:[:\-]?\s*|\n\s*)([0-9]+(?:\.[0-9]+)?\s*(?:Acres?|sq(?:\.|\s*)meters?|sq(?:\.|\s*)ft))",
        r"([0-9]+(?:\.[0-9]+)?\s*Acres?)",
    ],
    "intake_capacity": [
        r"(?:Total Approved Intake|Intake Capacity|Approved Intake|Student Intake)\s*(?:[:\-]?\s*|\n\s*)([0-9]+)",
    ],
}

CORE_FIELDS_FOR_VLM_CHECK = {
    "institution_name",
    "issue_date",
    "valid_until",
}


@dataclass
class ExtractedCandidate:
    field_key: str
    raw_value: str
    normalized_value: str | None
    confidence: float
    bbox: dict[str, float] | None
    is_ambiguous: bool
    review_status: str
    extraction_method: str
    verbatim_snippet: str


class FieldExtractor:
    @staticmethod
    def _find_bbox_for_snippet(
        snippet: str,
        layout_data: list[dict] | None,
        context_text: str | None = None,
    ) -> dict[str, float] | None:
        """
        Locates the exact contiguous word-box span for a given extracted snippet.
        """
        return SpatialLayoutParser.find_exact_bbox_for_span(
            value_text=snippet,
            layout_data=layout_data,
            context_text=context_text,
        )

    @staticmethod
    def extract_candidates_from_page_data(
        text: str,
        layout_data: list[dict[str, Any]] | None,
        mean_confidence: float,
        image_path: str | None = None,
        use_vlm: bool | None = None,
        vlm_extractor: GeminiVLMExtractor | None = None,
        layoutlm_extractor: Any = None,
    ) -> list[ExtractedCandidate]:
        """
        Runs the multi-stage layout-aware extraction pipeline:
          1. Spatial table & key-value cell parser (handles tables/columns without regex fragility)
          2. Regex heuristics across raw & reading-order text with exact span bbox matching
          3. Optional LayoutLMv3 Document QA for missing/low-confidence fields
          4. Vision-Language Model (Gemini VLM) fallback for scanned/stamped/complex layouts
        """
        layout = layout_data or []
        raw_text = text or ""
        reading_order_text = SpatialLayoutParser.render_reading_order_text(layout) if layout else ""
        search_corpus = [raw_text]
        if reading_order_text and reading_order_text != raw_text:
            search_corpus.append(reading_order_text)

        candidates_by_key: dict[str, ExtractedCandidate] = {}
        mode = (settings.EXTRACTION_MODE or "auto").lower()

        def _register_candidate(
            field_key: str,
            raw_val: str,
            bbox: dict[str, float] | None,
            confidence: float,
            method: str,
            verbatim: str,
        ) -> None:
            norm_val, is_ambiguous = NormalizationService.normalize_field(field_key, raw_val)
            review_status = "extracted"
            if confidence < settings.LOW_CONFIDENCE_THRESHOLD or is_ambiguous:
                review_status = "needs_review"
            candidates_by_key[field_key] = ExtractedCandidate(
                field_key=field_key,
                raw_value=raw_val,
                normalized_value=norm_val,
                confidence=round(max(0.0, min(1.0, confidence)), 2),
                bbox=bbox,
                is_ambiguous=is_ambiguous,
                review_status=review_status,
                extraction_method=method,
                verbatim_snippet=verbatim,
            )

        # Stage 1: Spatial table & key-value layout extraction (when not strictly forced to pure VLM)
        if mode != "vlm" and layout:
            for lc in SpatialLayoutParser.extract_table_kv_candidates(layout):
                conf = round(min(lc.confidence, max(mean_confidence, 0.5) * 0.96), 2) if mean_confidence > 0 else lc.confidence
                _register_candidate(
                    field_key=lc.field_key,
                    raw_val=lc.raw_value,
                    bbox=lc.bbox,
                    confidence=conf,
                    method=lc.extraction_method,
                    verbatim=lc.verbatim_snippet,
                )

        # Stage 2: Regex heuristics across raw text & reading-order lines
        if mode != "vlm":
            for field_key, regex_list in PATTERNS.items():
                if field_key in candidates_by_key:
                    continue
                matched = False
                for corpus in search_corpus:
                    if matched:
                        break
                    for regex in regex_list:
                        match = re.search(regex, corpus, re.IGNORECASE)
                        if not match:
                            continue
                        raw_val = match.group(1).strip()
                        # Quote-or-reject guard against either raw OCR text or reconstructed reading-order lines
                        if raw_val not in raw_text and raw_val not in reading_order_text:
                            continue

                        bbox = FieldExtractor._find_bbox_for_snippet(
                            raw_val,
                            layout,
                            context_text=match.group(0),
                        )
                        pattern_strength = 0.95
                        confidence = round(mean_confidence * pattern_strength, 2)
                        _register_candidate(
                            field_key=field_key,
                            raw_val=raw_val,
                            bbox=bbox,
                            confidence=confidence,
                            method="regex_heuristic",
                            verbatim=raw_val,
                        )
                        matched = True
                        break

        # Stage 3: Optional LayoutLMv3 Document QA
        missing_or_weak_keys = [
            k
            for k in TARGET_FIELD_KEYS
            if k not in candidates_by_key or candidates_by_key[k].confidence < settings.LOW_CONFIDENCE_THRESHOLD
        ]
        if missing_or_weak_keys and mode in ("auto", "layoutlmv3"):
            lm_backend = layoutlm_extractor or LayoutLMv3Extractor
            if hasattr(lm_backend, "is_available") and lm_backend.is_available():
                for lm_cand in lm_backend.extract_fields(
                    image_path=image_path,
                    layout_data=layout,
                    target_keys=missing_or_weak_keys,
                ):
                    existing = candidates_by_key.get(lm_cand.field_key)
                    if existing is None or lm_cand.confidence > existing.confidence:
                        _register_candidate(
                            field_key=lm_cand.field_key,
                            raw_val=lm_cand.raw_value,
                            bbox=lm_cand.bbox,
                            confidence=lm_cand.confidence,
                            method=lm_cand.extraction_method,
                            verbatim=lm_cand.verbatim_snippet,
                        )

        # Stage 4: Vision-Language Model (Gemini VLM) Fallback for scanned/table/stamped pages
        missing_after_layout = [
            k
            for k in TARGET_FIELD_KEYS
            if k not in candidates_by_key or candidates_by_key[k].confidence < settings.LOW_CONFIDENCE_THRESHOLD
        ]
        should_run_vlm = False
        if use_vlm is True or mode == "vlm":
            should_run_vlm = True
        elif use_vlm is None and settings.VLM_FALLBACK_ENABLED and mode == "auto":
            has_sparse_text = len(raw_text.strip()) < 40
            has_low_ocr_conf = mean_confidence < settings.LOW_CONFIDENCE_THRESHOLD
            missing_core = bool(CORE_FIELDS_FOR_VLM_CHECK.intersection(missing_after_layout))
            if has_sparse_text or has_low_ocr_conf or missing_core:
                should_run_vlm = True

        if should_run_vlm and missing_after_layout:
            vlm = vlm_extractor or GeminiVLMExtractor()
            if vlm.is_available():
                target_for_vlm = list(TARGET_FIELD_KEYS) if (use_vlm is True or mode == "vlm") else missing_after_layout
                vlm_candidates = vlm.extract_fields(
                    image_path=image_path,
                    layout_data=layout,
                    ocr_text=reading_order_text or raw_text,
                    target_keys=target_for_vlm,
                )
                for vc in vlm_candidates:
                    existing = candidates_by_key.get(vc.field_key)
                    if (
                        existing is None
                        or existing.confidence < settings.LOW_CONFIDENCE_THRESHOLD
                        or (existing.bbox is None and vc.bbox is not None)
                        or use_vlm is True
                        or mode == "vlm"
                    ):
                        _register_candidate(
                            field_key=vc.field_key,
                            raw_val=vc.raw_value,
                            bbox=vc.bbox or (existing.bbox if existing else None),
                            confidence=vc.confidence,
                            method=vc.extraction_method,
                            verbatim=vc.verbatim_snippet,
                        )

        return list(candidates_by_key.values())

    @staticmethod
    def extract_fields_from_page(
        db: Session,
        page: DocumentPage,
        doc: Document,
        use_vlm: bool | None = None,
        vlm_extractor: GeminiVLMExtractor | None = None,
    ) -> list[ExtractedField]:
        from app.models.models import ExtractedField

        candidates = FieldExtractor.extract_candidates_from_page_data(
            text=page.extracted_text or "",
            layout_data=page.layout_data or [],
            mean_confidence=page.mean_confidence,
            image_path=page.image_path,
            use_vlm=use_vlm,
            vlm_extractor=vlm_extractor,
        )

        extracted: list[ExtractedField] = []
        for cand in candidates:
            field_obj = ExtractedField(
                case_id=doc.case_id,
                document_id=doc.id,
                page_number=page.page_number,
                field_key=cand.field_key,
                raw_value=cand.raw_value,
                normalized_value=cand.normalized_value,
                confidence=cand.confidence,
                bbox=cand.bbox,
                is_ambiguous=cand.is_ambiguous,
                review_status=cand.review_status,
                extraction_method=cand.extraction_method,
                verbatim_snippet=cand.verbatim_snippet,
            )
            db.add(field_obj)
            extracted.append(field_obj)

        db.commit()
        return extracted
