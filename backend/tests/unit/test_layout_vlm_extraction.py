import json
from types import SimpleNamespace

from app.services.field_extractor import FieldExtractor
from app.services.layout_parser import SpatialLayoutParser
from app.services.vlm_extractor import (
    GeminiVLMExtractor,
    convert_box_2d_to_normalized_bbox,
)


def _word(text: str, x0: float, y0: float, x1: float, y1: float, conf: float = 0.98) -> dict:
    return {
        "text": text,
        "bbox": {"x0": x0, "y0": y0, "x1": x1, "y1": y1},
        "confidence": conf,
    }


def test_spatial_layout_extracts_horizontal_and_vertical_table_cells():
    # Horizontal row: "Name of the Institution" (left col) | "Apex Institute of Engineering" (right col)
    # Vertical stacked table: Row 1 has "Issue Date" | "Valid Until"; Row 2 has "15/05/2024" | "31/05/2026"
    layout_data = [
        _word("Name", 0.08, 0.20, 0.14, 0.22),
        _word("of", 0.15, 0.20, 0.17, 0.22),
        _word("the", 0.18, 0.20, 0.21, 0.22),
        _word("Institution", 0.22, 0.20, 0.32, 0.22),
        _word("Apex", 0.45, 0.20, 0.50, 0.22),
        _word("Institute", 0.51, 0.20, 0.59, 0.22),
        _word("of", 0.60, 0.20, 0.62, 0.22),
        _word("Engineering", 0.63, 0.20, 0.75, 0.22),
        # Vertical table headers
        _word("Issue", 0.10, 0.35, 0.15, 0.37),
        _word("Date", 0.16, 0.35, 0.21, 0.37),
        _word("Valid", 0.50, 0.35, 0.55, 0.37),
        _word("Until", 0.56, 0.35, 0.61, 0.37),
        # Vertical table values directly beneath headers
        _word("15/05/2024", 0.10, 0.39, 0.22, 0.41),
        _word("31/05/2026", 0.50, 0.39, 0.62, 0.41),
    ]

    candidates = {c.field_key: c for c in SpatialLayoutParser.extract_table_kv_candidates(layout_data)}
    assert "institution_name" in candidates
    assert candidates["institution_name"].raw_value == "Apex Institute of Engineering"
    assert candidates["institution_name"].extraction_method == "layout_table_kv"
    # Bbox should cover the value column (x >= 0.44), not the label column
    assert candidates["institution_name"].bbox["x0"] >= 0.44

    assert candidates["issue_date"].raw_value == "15/05/2024"
    assert candidates["issue_date"].bbox["y0"] >= 0.38
    assert candidates["valid_until"].raw_value == "31/05/2026"
    assert candidates["valid_until"].bbox["x0"] >= 0.48


def test_exact_span_bbox_disambiguates_repeated_dates_using_context():
    # "15/05/2024" appears in the header AND in the Valid Until row — context should select the second one
    layout_data = [
        _word("Approval", 0.10, 0.10, 0.18, 0.12),
        _word("15/05/2024", 0.20, 0.10, 0.30, 0.12),
        _word("Valid", 0.10, 0.60, 0.16, 0.62),
        _word("Until", 0.17, 0.60, 0.22, 0.62),
        _word("15/05/2024", 0.45, 0.60, 0.55, 0.62),
    ]

    bbox = SpatialLayoutParser.find_exact_bbox_for_span(
        value_text="15/05/2024",
        layout_data=layout_data,
        context_text="Valid Until 15/05/2024",
    )
    assert bbox is not None
    assert bbox["y0"] >= 0.58
    assert bbox["x0"] >= 0.43


def test_convert_box_2d_to_normalized_bbox_handles_valid_and_invalid_boxes():
    assert convert_box_2d_to_normalized_bbox([200, 100, 300, 500]) == {
        "x0": 0.1,
        "y0": 0.2,
        "x1": 0.5,
        "y1": 0.3,
    }
    assert convert_box_2d_to_normalized_bbox([500, 100, 200, 500]) is None
    assert convert_box_2d_to_normalized_bbox([100, 200]) is None


def test_gemini_vlm_fallback_anchors_to_ocr_and_keeps_visual_bbox_for_stamps(tmp_path):
    img_path = tmp_path / "scanned_cert.png"
    img_path.write_bytes(b"fake-png-bytes")

    # OCR captured institution name in layout_data, but missed stamped valid_until & produced low confidence
    layout_data = [
        _word("Sunrise", 0.40, 0.22, 0.48, 0.24, conf=0.52),
        _word("Engineering", 0.49, 0.22, 0.60, 0.24, conf=0.54),
        _word("College", 0.61, 0.22, 0.69, 0.24, conf=0.51),
    ]

    vlm_payload = {
        "claims": [
            {
                "field_key": "institution_name",
                "raw_value": "Sunrise Engineering College",
                "verbatim_snippet": "Name: Sunrise Engineering College",
                "box_2d": [210, 390, 250, 700],
                "confidence": 0.94,
                "layout_region": "table_cell",
            },
            {
                "field_key": "valid_until",
                "raw_value": "03/04/2025",
                "verbatim_snippet": "STAMPED VALID UNTIL: 03/04/2025",
                "box_2d": [720, 620, 760, 840],
                "confidence": 0.89,
                "layout_region": "stamp",
            },
            {
                "field_key": "land_area",
                "raw_value": "N/A",
                "verbatim_snippet": "N/A",
                "box_2d": [400, 400, 420, 450],
                "confidence": 0.4,
                "layout_region": "table_cell",
            },
        ]
    }

    class FakeInteractions:
        def create(self, **kwargs):
            return SimpleNamespace(output_text=json.dumps(vlm_payload))

    fake_client = SimpleNamespace(interactions=FakeInteractions())
    vlm_extractor = GeminiVLMExtractor(api_key="test-key", client=fake_client)

    candidates = FieldExtractor.extract_candidates_from_page_data(
        text="Sunrise Engineering College",
        layout_data=layout_data,
        mean_confidence=0.52,
        image_path=str(img_path),
        vlm_extractor=vlm_extractor,
    )

    by_key = {c.field_key: c for c in candidates}

    # Placeholder "N/A" must be rejected
    assert "land_area" not in by_key

    # Institution name snapped to exact OCR word boxes -> vlm_gemini_anchored
    assert by_key["institution_name"].raw_value == "Sunrise Engineering College"
    assert by_key["institution_name"].extraction_method == "vlm_gemini_anchored"
    assert abs(by_key["institution_name"].bbox["x0"] - 0.392) < 0.02

    # Stamped date wasn't in OCR, so visual VLM bbox is preserved & ambiguous date routes to review
    assert by_key["valid_until"].raw_value == "03/04/2025"
    assert by_key["valid_until"].extraction_method == "vlm_gemini"
    assert by_key["valid_until"].bbox == {"x0": 0.62, "y0": 0.72, "x1": 0.84, "y1": 0.76}
    assert by_key["valid_until"].is_ambiguous is True
    assert by_key["valid_until"].normalized_value is None
    assert by_key["valid_until"].review_status == "needs_review"
