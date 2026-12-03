from __future__ import annotations

from dataclasses import dataclass, field
import re
from statistics import median
from typing import Any


@dataclass
class LayoutWord:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    confidence: float = 1.0
    index: int = 0

    @property
    def y_center(self) -> float:
        return (self.y0 + self.y1) / 2.0

    @property
    def height(self) -> float:
        return max(0.004, self.y1 - self.y0)

    def to_bbox(self) -> dict[str, float]:
        return {
            "x0": round(max(0.0, min(1.0, self.x0)), 4),
            "y0": round(max(0.0, min(1.0, self.y0)), 4),
            "x1": round(max(0.0, min(1.0, self.x1)), 4),
            "y1": round(max(0.0, min(1.0, self.y1)), 4),
        }


@dataclass
class LayoutCell:
    words: list[LayoutWord] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words).strip()

    @property
    def x0(self) -> float:
        return min(w.x0 for w in self.words)

    @property
    def y0(self) -> float:
        return min(w.y0 for w in self.words)

    @property
    def x1(self) -> float:
        return max(w.x1 for w in self.words)

    @property
    def y1(self) -> float:
        return max(w.y1 for w in self.words)

    @property
    def confidence(self) -> float:
        if not self.words:
            return 0.0
        return round(sum(w.confidence for w in self.words) / len(self.words), 2)

    def to_bbox(self, pad_x: float = 0.008, pad_y: float = 0.006) -> dict[str, float]:
        return {
            "x0": max(0.0, round(self.x0 - pad_x, 4)),
            "y0": max(0.0, round(self.y0 - pad_y, 4)),
            "x1": min(1.0, round(self.x1 + pad_x, 4)),
            "y1": min(1.0, round(self.y1 + pad_y, 4)),
        }


@dataclass
class LayoutRow:
    cells: list[LayoutCell] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " | ".join(c.text for c in self.cells if c.text)

    @property
    def y0(self) -> float:
        return min(c.y0 for c in self.cells)

    @property
    def y1(self) -> float:
        return max(c.y1 for c in self.cells)


@dataclass
class LayoutCandidate:
    field_key: str
    raw_value: str
    bbox: dict[str, float]
    confidence: float
    verbatim_snippet: str
    extraction_method: str = "layout_table_kv"


# Canonical label patterns for table/form key-value layout matching
LABEL_TO_FIELD_KEY: list[tuple[str, re.Pattern[str]]] = [
    (
        "institution_id",
        re.compile(
            r"^(?:permanent\s+aicte\s+id|aicte\s*(?:file|permanent|app(?:lication)?)?\s*(?:id|no\.?)|"
            r"institution\s*(?:id|code)|application\s*(?:no\.?|id)|certificate\s*(?:ref(?:erence)?\.?\s*)?no\.?|"
            r"file\s*no\.?|ref(?:erence)?\s*no\.?)$",
            re.IGNORECASE,
        ),
    ),
    (
        "institution_name",
        re.compile(
            r"^(?:name\s+of\s+(?:the\s+)?(?:institution|college|institute|trust|society)|"
            r"institution\s*name|college\s*name|institute\s*name|name\s+of\s+applicant|"
            r"applicant\s+institution|granted\s+to)$",
            re.IGNORECASE,
        ),
    ),
    (
        "academic_year",
        re.compile(
            r"^(?:academic\s*(?:year|session)|session|approval\s*year|for\s+the\s+year)$",
            re.IGNORECASE,
        ),
    ),
    (
        "issue_date",
        re.compile(
            r"^(?:date\s+of\s+issue|issue\s+date|issued\s+on|dated|date\s+of\s+approval|certificate\s+date)$",
            re.IGNORECASE,
        ),
    ),
    (
        "valid_until",
        re.compile(
            r"^(?:valid\s+until|valid\s+up\s*to|valid\s+upto|valid\s+till|expiry\s+date|"
            r"expiration\s+date|validity\s+(?:period|date|up\s*to)|expires\s+on)$",
            re.IGNORECASE,
        ),
    ),
    (
        "land_area",
        re.compile(
            r"^(?:total\s+land\s+area|land\s+area|site\s+area(?:\s*/\s*campus\s+area)?|"
            r"campus\s+area|plot\s+area|premises\s+area)$",
            re.IGNORECASE,
        ),
    ),
    (
        "intake_capacity",
        re.compile(
            r"^(?:total\s+approved\s+intake|approved\s+intake|intake\s+capacity|student\s+intake|sanctioned\s+intake)$",
            re.IGNORECASE,
        ),
    ),
]


def _normalize_token(token: str) -> str:
    return re.sub(r"^[\s.,;:()\[\]{}\"'`]+|[\s.,;:()\[\]{}\"'`]+$", "", token).lower()


def _tokenize_for_match(text: str) -> list[str]:
    return [t for t in (_normalize_token(part) for part in re.split(r"\s+", text.strip())) if t]


def _parse_words(layout_data: list[dict[str, Any]] | None) -> list[LayoutWord]:
    words: list[LayoutWord] = []
    if not layout_data:
        return words

    for idx, item in enumerate(layout_data):
        text = str(item.get("text", "")).strip()
        bbox = item.get("bbox") or {}
        if not text or not isinstance(bbox, dict):
            continue
        try:
            x0 = float(bbox["x0"])
            y0 = float(bbox["y0"])
            x1 = float(bbox["x1"])
            y1 = float(bbox["y1"])
        except (KeyError, TypeError, ValueError):
            continue
        if x1 <= x0 or y1 <= y0:
            continue
        conf = float(item.get("confidence", 0.95))
        words.append(LayoutWord(text=text, x0=x0, y0=y0, x1=x1, y1=y1, confidence=conf, index=idx))

    return words


def _merge_word_bboxes(words: list[LayoutWord], pad_x: float = 0.008, pad_y: float = 0.006) -> dict[str, float]:
    return {
        "x0": max(0.0, round(min(w.x0 for w in words) - pad_x, 4)),
        "y0": max(0.0, round(min(w.y0 for w in words) - pad_y, 4)),
        "x1": min(1.0, round(max(w.x1 for w in words) + pad_x, 4)),
        "y1": min(1.0, round(max(w.y1 for w in words) + pad_y, 4)),
    }


def _bbox_iou(a: dict[str, float], b: dict[str, float]) -> float:
    ix0 = max(float(a["x0"]), float(b["x0"]))
    iy0 = max(float(a["y0"]), float(b["y0"]))
    ix1 = min(float(a["x1"]), float(b["x1"]))
    iy1 = min(float(a["y1"]), float(b["y1"]))
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(1e-6, (float(a["x1"]) - float(a["x0"])) * (float(a["y1"]) - float(a["y0"])))
    area_b = max(1e-6, (float(b["x1"]) - float(b["x0"])) * (float(b["y1"]) - float(b["y0"])))
    return inter / (area_a + area_b - inter)


def _bbox_center_distance(a: dict[str, float], b: dict[str, float]) -> float:
    ax = (float(a["x0"]) + float(a["x1"])) / 2.0
    ay = (float(a["y0"]) + float(a["y1"])) / 2.0
    bx = (float(b["x0"]) + float(b["x1"])) / 2.0
    by = (float(b["y0"]) + float(b["y1"])) / 2.0
    return ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5


def _horizontal_overlap_ratio(a: LayoutCell, b: LayoutCell) -> float:
    overlap = min(a.x1, b.x1) - max(a.x0, b.x0)
    if overlap <= 0:
        return 0.0
    min_width = max(1e-4, min(a.x1 - a.x0, b.x1 - b.x0))
    return overlap / min_width


def _match_label_to_field_key(label_text: str) -> str | None:
    cleaned = re.sub(r"[:\-\u2013\u2014]+$", "", label_text).strip()
    if not cleaned or len(cleaned) > 65:
        return None
    for field_key, pattern in LABEL_TO_FIELD_KEY:
        if pattern.match(cleaned):
            return field_key
    return None


def _is_plausible_value_for_key(field_key: str, value: str) -> bool:
    v = value.strip()
    if not v or len(v) < 2:
        return False
    # Reject values that are actually another label
    if _match_label_to_field_key(v) is not None:
        return False
    if field_key == "intake_capacity":
        return bool(re.search(r"\b\d{1,5}\b", v))
    if field_key == "academic_year":
        return bool(re.search(r"\d{4}\s*[-/]\s*(?:\d{4}|\d{2})", v))
    if field_key in ("issue_date", "valid_until"):
        return bool(
            re.search(
                r"(?:\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}|\d{4}-\d{2}-\d{2}|"
                r"[A-Za-z]+\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+[A-Za-z]+\s+\d{4})",
                v,
            )
        )
    if field_key == "land_area":
        return bool(re.search(r"\d+(?:\.\d+)?", v))
    if field_key == "institution_id":
        return bool(re.search(r"[A-Za-z0-9]{3,}", v)) and len(v) <= 64
    return True


class SpatialLayoutParser:
    """Reconstructs visual lines, table cells, and exact span bounding boxes from word boxes."""

    @staticmethod
    def group_words_into_rows(layout_data: list[dict[str, Any]] | None) -> list[LayoutRow]:
        words = _parse_words(layout_data)
        if not words:
            return []

        med_height = median(w.height for w in words)
        y_tol = max(0.008, med_height * 0.55)

        sorted_words = sorted(words, key=lambda w: (w.y_center, w.x0))
        line_groups: list[list[LayoutWord]] = []
        line_y_centers: list[float] = []

        for w in sorted_words:
            placed = False
            for i, yc in enumerate(line_y_centers):
                if abs(w.y_center - yc) <= y_tol:
                    line_groups[i].append(w)
                    line_y_centers[i] = sum(item.y_center for item in line_groups[i]) / len(line_groups[i])
                    placed = True
                    break
            if not placed:
                line_groups.append([w])
                line_y_centers.append(w.y_center)

        gap_threshold = max(0.028, med_height * 1.45)
        rows: list[LayoutRow] = []
        for group in line_groups:
            group.sort(key=lambda w: w.x0)
            cells: list[LayoutCell] = []
            current_cell_words: list[LayoutWord] = [group[0]]
            for prev_w, cur_w in zip(group, group[1:]):
                if (cur_w.x0 - prev_w.x1) > gap_threshold:
                    cells.append(LayoutCell(words=current_cell_words))
                    current_cell_words = [cur_w]
                else:
                    current_cell_words.append(cur_w)
            cells.append(LayoutCell(words=current_cell_words))
            rows.append(LayoutRow(cells=cells))

        rows.sort(key=lambda r: r.y0)
        return rows

    @staticmethod
    def render_reading_order_text(layout_data: list[dict[str, Any]] | None) -> str:
        rows = SpatialLayoutParser.group_words_into_rows(layout_data)
        return "\n".join(" : ".join(c.text for c in r.cells if c.text) for r in rows)

    @staticmethod
    def extract_table_kv_candidates(layout_data: list[dict[str, Any]] | None) -> list[LayoutCandidate]:
        rows = SpatialLayoutParser.group_words_into_rows(layout_data)
        if not rows:
            return []

        candidates: dict[str, LayoutCandidate] = {}

        # 1. Horizontal table / multi-column form key-value cells
        for row_idx, row in enumerate(rows):
            if len(row.cells) >= 2:
                for col_idx in range(len(row.cells) - 1):
                    label_cell = row.cells[col_idx]
                    field_key = _match_label_to_field_key(label_cell.text)
                    if not field_key or field_key in candidates:
                        continue

                    value_cell = row.cells[col_idx + 1]
                    value_words = list(value_cell.words)
                    value_text = value_cell.text

                    # Check wrapped continuation on the very next row inside the same right column
                    if field_key == "institution_name" and row_idx + 1 < len(rows):
                        next_row = rows[row_idx + 1]
                        if (next_row.y0 - row.y1) <= 0.022:
                            for next_cell in next_row.cells:
                                if (
                                    _horizontal_overlap_ratio(value_cell, next_cell) >= 0.35
                                    and _match_label_to_field_key(next_cell.text) is None
                                    and len(next_row.cells) == 1
                                ):
                                    value_words.extend(next_cell.words)
                                    value_text = f"{value_text} {next_cell.text}".strip()
                                    break

                    if _is_plausible_value_for_key(field_key, value_text):
                        candidates[field_key] = LayoutCandidate(
                            field_key=field_key,
                            raw_value=value_text,
                            bbox=_merge_word_bboxes(value_words),
                            confidence=round(sum(w.confidence for w in value_words) / len(value_words), 2),
                            verbatim_snippet=f"{label_cell.text} {value_text}".strip(),
                            extraction_method="layout_table_kv",
                        )

            # Single-cell inline "Label: Value" inside a row
            for cell in row.cells:
                if ":" in cell.text:
                    left, right = cell.text.split(":", 1)
                    field_key = _match_label_to_field_key(left)
                    right = right.strip()
                    if field_key and field_key not in candidates and _is_plausible_value_for_key(field_key, right):
                        # Locate exact value word subset inside the cell
                        value_words = SpatialLayoutParser._slice_cell_value_words(cell, right)
                        candidates[field_key] = LayoutCandidate(
                            field_key=field_key,
                            raw_value=right,
                            bbox=_merge_word_bboxes(value_words),
                            confidence=round(sum(w.confidence for w in value_words) / len(value_words), 2),
                            verbatim_snippet=cell.text,
                            extraction_method="layout_table_kv",
                        )

        # 2. Vertical header-above-value table cells (Label in row i, Value directly below in row i+1)
        for row_idx in range(len(rows) - 1):
            cur_row = rows[row_idx]
            next_row = rows[row_idx + 1]
            if (next_row.y0 - cur_row.y1) > 0.045:
                continue
            for label_cell in cur_row.cells:
                field_key = _match_label_to_field_key(label_cell.text)
                if not field_key or field_key in candidates:
                    continue
                for val_cell in next_row.cells:
                    if _horizontal_overlap_ratio(label_cell, val_cell) >= 0.45 and _is_plausible_value_for_key(
                        field_key, val_cell.text
                    ):
                        candidates[field_key] = LayoutCandidate(
                            field_key=field_key,
                            raw_value=val_cell.text,
                            bbox=val_cell.to_bbox(),
                            confidence=val_cell.confidence,
                            verbatim_snippet=f"{label_cell.text} {val_cell.text}".strip(),
                            extraction_method="layout_table_kv",
                        )
                        break

        return list(candidates.values())

    @staticmethod
    def _slice_cell_value_words(cell: LayoutCell, value_text: str) -> list[LayoutWord]:
        val_tokens = _tokenize_for_match(value_text)
        if not val_tokens:
            return cell.words
        cell_tokens = [_normalize_token(w.text) for w in cell.words]
        n = len(val_tokens)
        for i in range(len(cell_tokens) - n + 1):
            if cell_tokens[i : i + n] == val_tokens:
                return cell.words[i : i + n]
        # Fallback: words after the colon token
        for i, w in enumerate(cell.words):
            if ":" in w.text and i + 1 < len(cell.words):
                return cell.words[i + 1 :]
        return cell.words

    @staticmethod
    def find_exact_bbox_for_span(
        value_text: str,
        layout_data: list[dict[str, Any]] | None,
        context_text: str | None = None,
        preferred_bbox: dict[str, float] | None = None,
    ) -> dict[str, float] | None:
        """
        Finds the exact contiguous word-box span for `value_text` on the page.
        Uses context tokens and/or a preferred visual bbox (e.g., from a VLM) to
        disambiguate repeated values (such as repeated years or dates on a certificate).
        """
        words = _parse_words(layout_data)
        target_tokens = _tokenize_for_match(value_text)
        if not words or not target_tokens:
            return None

        rows = SpatialLayoutParser.group_words_into_rows(layout_data)
        ordered_words: list[LayoutWord] = []
        word_to_row_idx: dict[int, int] = {}
        for r_idx, row in enumerate(rows):
            for cell in row.cells:
                for w in cell.words:
                    word_to_row_idx[id(w)] = r_idx
                    ordered_words.append(w)

        word_tokens = [_normalize_token(w.text) for w in ordered_words]
        context_tokens = set(_tokenize_for_match(context_text or "")) - set(target_tokens)
        n = len(target_tokens)

        best_score = -1.0
        best_span: list[LayoutWord] | None = None

        for i in range(len(ordered_words)):
            # Exact contiguous window match
            if i + n <= len(ordered_words):
                window_tokens = word_tokens[i : i + n]
                match_count = sum(
                    1
                    for wt, tt in zip(window_tokens, target_tokens)
                    if wt == tt or (len(tt) >= 4 and (tt in wt or wt in tt))
                )
                if match_count == n or (n >= 2 and match_count >= max(2, int(n * 0.8))):
                    span = ordered_words[i : i + n]
                    row_span = abs(word_to_row_idx[id(span[-1])] - word_to_row_idx[id(span[0])])
                    if row_span > 2:
                        continue

                    span_bbox = _merge_word_bboxes(span)
                    score = (match_count / n) * 10.0 - row_span * 1.5

                    # Exact string equality bonus
                    if window_tokens == target_tokens:
                        score += 3.0

                    # Context proximity bonus: only check words on the same row or the row immediately above
                    if context_tokens:
                        span_row = word_to_row_idx[id(span[0])]
                        nearby = {
                            word_tokens[k]
                            for k in range(len(ordered_words))
                            if span_row - 1 <= word_to_row_idx[id(ordered_words[k])] <= span_row
                            and not (i <= k < i + n)
                        }
                        overlap = len(context_tokens.intersection(nearby))
                        score += overlap * 2.0

                    # Visual VLM bbox agreement bonus
                    if preferred_bbox:
                        iou = _bbox_iou(span_bbox, preferred_bbox)
                        dist = _bbox_center_distance(span_bbox, preferred_bbox)
                        score += iou * 8.0 - dist * 4.0

                    if score > best_score:
                        best_score = score
                        best_span = span

        # Handle merged OCR tokens (e.g. "7.50Acres" or "ID:1-98746210")
        if best_span is None:
            compact_target = "".join(target_tokens)
            for idx, w in enumerate(ordered_words):
                compact_w = re.sub(r"[^a-z0-9]", "", w.text.lower())
                if compact_target and compact_target in compact_w:
                    cand_bbox = _merge_word_bboxes([w])
                    score = 5.0
                    if preferred_bbox:
                        score += _bbox_iou(cand_bbox, preferred_bbox) * 8.0 - _bbox_center_distance(cand_bbox, preferred_bbox) * 4.0
                    if score > best_score:
                        best_score = score
                        best_span = [w]

        if not best_span:
            return None

        return _merge_word_bboxes(best_span)


class SuryaOCRAdapter:
    """Optional Surya OCR adapter for layout-aware text detection & recognition."""

    _predictors: tuple[Any, Any] | None = None

    @staticmethod
    def is_available() -> bool:
        try:
            import surya  # noqa: F401
            return True
        except ImportError:
            return False

    @classmethod
    def _get_predictors(cls) -> tuple[Any, Any]:
        if cls._predictors is None:
            from surya.detection import DetectionPredictor
            from surya.recognition import RecognitionPredictor

            cls._predictors = (DetectionPredictor(), RecognitionPredictor())
        return cls._predictors

    @classmethod
    def extract_page(cls, image_path: str) -> tuple[str, float, list[dict[str, Any]]]:
        from PIL import Image

        det_predictor, rec_predictor = cls._get_predictors()
        pil_img = Image.open(image_path).convert("RGB")
        img_w, img_h = pil_img.size
        img_w = max(1, img_w)
        img_h = max(1, img_h)

        predictions = rec_predictor([pil_img], det_predictor=det_predictor)
        if not predictions:
            return "", 0.0, []

        page_pred = predictions[0]
        layout_data: list[dict[str, Any]] = []
        lines_text: list[str] = []
        confs: list[float] = []

        for line in getattr(page_pred, "text_lines", []):
            line_text = (getattr(line, "text", "") or "").strip()
            bbox = getattr(line, "bbox", None)
            conf = float(getattr(line, "confidence", 0.9) or 0.9)
            if not line_text or not bbox or len(bbox) != 4:
                continue

            lines_text.append(line_text)
            confs.append(conf)
            x0, y0, x1, y1 = [float(v) for v in bbox]
            words = line_text.split()
            if not words:
                continue

            # Distribute line bbox horizontally across words proportionally by character length
            total_chars = max(1, sum(len(w) for w in words))
            cursor_x = x0
            line_width = max(1.0, x1 - x0)
            for w in words:
                w_width = line_width * (len(w) / total_chars)
                layout_data.append(
                    {
                        "text": w,
                        "bbox": {
                            "x0": round(max(0.0, min(1.0, cursor_x / img_w)), 4),
                            "y0": round(max(0.0, min(1.0, y0 / img_h)), 4),
                            "x1": round(max(0.0, min(1.0, (cursor_x + w_width) / img_w)), 4),
                            "y1": round(max(0.0, min(1.0, y1 / img_h)), 4),
                        },
                        "confidence": round(conf, 2),
                    }
                )
                cursor_x += w_width

        full_text = "\n".join(lines_text)
        mean_conf = round(sum(confs) / len(confs), 2) if confs else 0.0
        return full_text, mean_conf, layout_data
