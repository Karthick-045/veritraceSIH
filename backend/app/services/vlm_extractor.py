from __future__ import annotations

import base64
from dataclasses import dataclass
import mimetypes
import os
from typing import Any, Literal
from pydantic import BaseModel, Field

from app.core.config import settings
from app.services.layout_parser import SpatialLayoutParser

TARGET_FIELD_KEYS = (
    "institution_name",
    "institution_id",
    "academic_year",
    "issue_date",
    "valid_until",
    "land_area",
    "intake_capacity",
)

FIELD_QUESTIONS: dict[str, str] = {
    "institution_name": "What is the name of the institution, college, or institute?",
    "institution_id": "What is the AICTE ID, institution ID, application number, or certificate reference number?",
    "academic_year": "What is the academic year or session?",
    "issue_date": "What is the date of issue or issue date of this document?",
    "valid_until": "What is the valid until date, expiry date, or validity period end date?",
    "land_area": "What is the total land area, site area, or campus area?",
    "intake_capacity": "What is the total approved intake or student intake capacity?",
}

_REJECTED_PLACEHOLDERS = {
    "",
    "n/a",
    "na",
    "none",
    "null",
    "unknown",
    "not specified",
    "not available",
    "-",
    "--",
}


@dataclass
class VLMFieldCandidate:
    field_key: str
    raw_value: str
    bbox: dict[str, float] | None
    confidence: float
    verbatim_snippet: str
    extraction_method: str


class VLMExtractedClaimSchema(BaseModel):
    field_key: Literal[
        "institution_name",
        "institution_id",
        "academic_year",
        "issue_date",
        "valid_until",
        "land_area",
        "intake_capacity",
    ]
    raw_value: str = Field(
        description="Exact verbatim value printed or stamped on the document, without normalizing or guessing."
    )
    verbatim_snippet: str = Field(
        description="Exact verbatim text snippet on the page containing the label and value."
    )
    box_2d: list[int] = Field(
        description="2D bounding box around ONLY the extracted value as [ymin, xmin, ymax, xmax] normalized to 0-1000."
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Visual legibility confidence between 0.0 and 1.0.",
    )
    layout_region: Literal["table_cell", "stamp", "header", "paragraph", "form_field"] = "table_cell"


class VLMPageExtractionSchema(BaseModel):
    claims: list[VLMExtractedClaimSchema] = Field(default_factory=list)


def convert_box_2d_to_normalized_bbox(box_2d: list[int] | list[float] | None) -> dict[str, float] | None:
    """Converts Gemini [ymin, xmin, ymax, xmax] (0..1000) to VeriTrace {x0, y0, x1, y1} (0..1)."""
    if not box_2d or len(box_2d) != 4:
        return None
    try:
        ymin, xmin, ymax, xmax = [float(v) / 1000.0 for v in box_2d]
    except (TypeError, ValueError):
        return None

    x0 = max(0.0, min(1.0, xmin))
    y0 = max(0.0, min(1.0, ymin))
    x1 = max(0.0, min(1.0, xmax))
    y1 = max(0.0, min(1.0, ymax))

    if x1 <= x0 or y1 <= y0:
        return None

    return {
        "x0": round(x0, 4),
        "y0": round(y0, 4),
        "x1": round(x1, 4),
        "y1": round(y1, 4),
    }


def _build_vlm_prompt(target_keys: list[str], ocr_text: str | None = None) -> str:
    keys_desc = "\n".join(f"- {k}: {FIELD_QUESTIONS[k]}" for k in target_keys if k in FIELD_QUESTIONS)
    ocr_hint = ""
    if ocr_text and ocr_text.strip():
        snippet = ocr_text.strip()[:2500]
        ocr_hint = (
            "\n\nSupplemental OCR text (may have table column scrambling or missing stamped text; "
            "always verify visually against the image):\n"
            f"```\n{snippet}\n```"
        )
    return (
        "You are a precision document layout extractor for institutional regulatory scrutiny.\n"
        "Inspect the provided document page image carefully—including tables, multi-column forms, "
        "headers, and official rubber stamps/seals—and extract ONLY the fields that are visibly present.\n\n"
        "Rules:\n"
        "1. Copy `raw_value` verbatim as written on the document. Never guess, invent, or reformat dates.\n"
        "2. Set `box_2d` to [ymin, xmin, ymax, xmax] normalized to 0-1000 tightly bounding ONLY the `raw_value` text.\n"
        "3. If a field is illegible, occluded by a stamp, or absent, omit it or assign low confidence (< 0.6).\n"
        "4. Extract these target fields:\n"
        f"{keys_desc}"
        f"{ocr_hint}"
    )


class LayoutLMv3Extractor:
    """Optional local LayoutLMv3 / Document-QA extractor using HuggingFace transformers."""

    _pipeline: Any = None

    @staticmethod
    def is_available() -> bool:
        if not settings.ENABLE_LAYOUTLM:
            return False
        try:
            import transformers  # noqa: F401
            return True
        except ImportError:
            return False

    @classmethod
    def _get_pipeline(cls) -> Any:
        if cls._pipeline is None:
            from transformers import pipeline

            cls._pipeline = pipeline(
                "document-question-answering",
                model=settings.LAYOUTLM_MODEL,
            )
        return cls._pipeline

    @classmethod
    def extract_fields(
        cls,
        image_path: str | None,
        layout_data: list[dict[str, Any]] | None,
        target_keys: list[str] | None = None,
    ) -> list[VLMFieldCandidate]:
        if not image_path or not os.path.exists(image_path) or not cls.is_available():
            return []

        from PIL import Image

        keys = target_keys or list(TARGET_FIELD_KEYS)
        qa_pipe = cls._get_pipeline()
        pil_img = Image.open(image_path).convert("RGB")

        # Prepare optional word_boxes in LayoutLM 0..1000 space when OCR layout exists
        word_boxes: list[tuple[str, list[int]]] = []
        for item in layout_data or []:
            t = str(item.get("text", "")).strip()
            b = item.get("bbox") or {}
            if t and all(k in b for k in ("x0", "y0", "x1", "y1")):
                word_boxes.append(
                    (
                        t,
                        [
                            int(max(0, min(1000, round(float(b["x0"]) * 1000)))),
                            int(max(0, min(1000, round(float(b["y0"]) * 1000)))),
                            int(max(0, min(1000, round(float(b["x1"]) * 1000)))),
                            int(max(0, min(1000, round(float(b["y1"]) * 1000)))),
                        ],
                    )
                )

        results: list[VLMFieldCandidate] = []
        for field_key in keys:
            question = FIELD_QUESTIONS.get(field_key)
            if not question:
                continue
            try:
                kwargs: dict[str, Any] = {"image": pil_img, "question": question}
                if word_boxes:
                    kwargs["word_boxes"] = word_boxes
                preds = qa_pipe(**kwargs)
            except Exception:
                continue

            if not preds:
                continue
            top = preds[0] if isinstance(preds, list) else preds
            answer = str(top.get("answer", "")).strip()
            score = round(float(top.get("score", 0.0)), 2)
            if not answer or answer.lower() in _REJECTED_PLACEHOLDERS or score < 0.25:
                continue

            bbox = SpatialLayoutParser.find_exact_bbox_for_span(
                answer,
                layout_data,
                context_text=question,
            )
            results.append(
                VLMFieldCandidate(
                    field_key=field_key,
                    raw_value=answer,
                    bbox=bbox,
                    confidence=score,
                    verbatim_snippet=answer,
                    extraction_method="layoutlmv3",
                )
            )
        return results


class GeminiVLMExtractor:
    """Vision-Language Model fallback via official google-genai Interactions API."""

    def __init__(self, api_key: str | None = None, model: str | None = None, client: Any = None):
        self.api_key = api_key if api_key is not None else settings.GEMINI_API_KEY
        self.model = model or settings.GEMINI_VLM_MODEL
        self._client = client

    def is_available(self) -> bool:
        if self._client is not None:
            return True
        if not self.api_key:
            return False
        try:
            from google import genai  # noqa: F401
            return True
        except ImportError:
            return False

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def extract_fields(
        self,
        image_path: str | None,
        layout_data: list[dict[str, Any]] | None = None,
        ocr_text: str | None = None,
        target_keys: list[str] | None = None,
    ) -> list[VLMFieldCandidate]:
        if not image_path or not os.path.exists(image_path) or not self.is_available():
            return []

        keys = target_keys or list(TARGET_FIELD_KEYS)
        mime_type, _ = mimetypes.guess_type(image_path)
        if not mime_type or not mime_type.startswith("image/"):
            mime_type = "image/png"

        with open(image_path, "rb") as img_file:
            img_b64 = base64.b64encode(img_file.read()).decode("ascii")

        prompt = _build_vlm_prompt(keys, ocr_text=ocr_text)
        client = self._get_client()

        try:
            interaction = client.interactions.create(
                model=self.model,
                input=[
                    {"type": "text", "text": prompt},
                    {
                        "type": "image",
                        "data": img_b64,
                        "mime_type": mime_type,
                        "resolution": "high",
                    },
                ],
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": VLMPageExtractionSchema.model_json_schema(),
                },
                store=False,
            )
            output_text = getattr(interaction, "output_text", None)
            if not output_text:
                return []
            parsed = VLMPageExtractionSchema.model_validate_json(output_text)
        except Exception:
            return []

        candidates: list[VLMFieldCandidate] = []
        seen_keys: set[str] = set()
        for claim in parsed.claims:
            if claim.field_key not in keys or claim.field_key in seen_keys:
                continue
            raw_val = claim.raw_value.strip()
            if not raw_val or raw_val.lower() in _REJECTED_PLACEHOLDERS:
                continue

            vlm_bbox = convert_box_2d_to_normalized_bbox(claim.box_2d)
            snapped_bbox = SpatialLayoutParser.find_exact_bbox_for_span(
                raw_val,
                layout_data,
                context_text=claim.verbatim_snippet,
                preferred_bbox=vlm_bbox,
            )

            final_bbox = snapped_bbox or vlm_bbox
            method = "vlm_gemini_anchored" if snapped_bbox else "vlm_gemini"
            seen_keys.add(claim.field_key)
            candidates.append(
                VLMFieldCandidate(
                    field_key=claim.field_key,
                    raw_value=raw_val,
                    bbox=final_bbox,
                    confidence=round(max(0.0, min(1.0, float(claim.confidence))), 2),
                    verbatim_snippet=claim.verbatim_snippet.strip() or raw_val,
                    extraction_method=method,
                )
            )

        return candidates
