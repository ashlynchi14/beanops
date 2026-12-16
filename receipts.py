"""Receipt photos: on-device text recognition and an amount SUGGESTION.

Design rule: OCR never decides an amount. It only pre-fills a suggestion that
the employee must confirm or correct before the expense is recorded. If OCR is
unavailable (not macOS, package missing) or finds nothing, the employee types
the amount manually. Either way the confirmed amount goes through
reconcile.to_money like any other input.

OCR engine: Apple's Vision framework (the same on-device engine behind Live
Text), called through pyobjc. Free, offline, nothing leaves the Mac.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

MAX_IMAGE_BYTES = 10 * 1024 * 1024
ALLOWED_TYPES = ("png", "jpg", "jpeg", "heic", "webp")


@dataclass(frozen=True)
class OcrResult:
    available: bool  # False → engine missing; fall back to manual entry
    lines: tuple[str, ...]
    suggested_amount: Decimal | None
    reason: str  # Spanish, shown to the employee: why this suggestion / why none
    error: str | None = None


def receipt_ref(image: bytes) -> str:
    """Stable short reference for a receipt photo (same photo → same ref)."""
    return "R-" + hashlib.sha256(image).hexdigest()[:8].upper()


# ----------------------------------------------------------------- engine ---

def ocr_available() -> bool:
    try:
        import Vision  # noqa: F401  (pyobjc-framework-Vision, macOS only)
        return True
    except Exception:
        return False


def recognize_lines(image: bytes) -> list[str]:
    """Run Apple Vision text recognition on image bytes. Returns text rows top-to-bottom."""
    import Vision
    from Foundation import NSData

    data = NSData.dataWithBytes_length_(image, len(image))
    handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(data, None)
    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    request.setRecognitionLanguages_(["es-MX", "es-ES", "en-US"])
    request.setUsesLanguageCorrection_(False)  # correction "fixes" numbers into words
    ok, err = handler.performRequests_error_([request], None)
    if not ok:
        raise RuntimeError(f"Vision no pudo leer la imagen: {err}")
    w, h = _image_size(image)
    boxes = []
    for obs in request.results() or []:
        candidates = obs.topCandidates_(1)
        if not candidates:
            continue
        tl, tr, bl = obs.topLeft(), obs.topRight(), obs.bottomLeft()
        # Normalized, origin bottom-left → pixels, origin top-left.
        pts = [(p.x * w, (1 - p.y) * h) for p in (tl, tr, bl)]
        boxes.append(TextBox(str(candidates[0].string()), *pts[0], *pts[1], *pts[2]))
    return group_rows(boxes)


def _image_size(image: bytes) -> tuple[int, int]:
    from io import BytesIO

    from PIL import Image
    with Image.open(BytesIO(image)) as im:
        return im.size


@dataclass(frozen=True)
class TextBox:
    """One recognized text fragment with its top-left, top-right and bottom-left corners (pixels)."""
    text: str
    tlx: float
    tly: float
    trx: float
    try_: float
    blx: float
    bly: float


def group_rows(boxes: list[TextBox]) -> list[str]:
    """Join fragments that sit on the same printed row, even when the photo is tilted.

    Vision often returns 'TOTAL' and '$185.00' as separate boxes. On a tilted
    photo their raw heights differ, so we measure the tilt from the boxes'
    own top edges (median angle), rotate every box centre back by that angle,
    then group centres that are within half a text height of each other.
    """
    import math
    import statistics

    if not boxes:
        return []
    angles = [math.atan2(b.try_ - b.tly, b.trx - b.tlx) for b in boxes if b.trx - b.tlx > 1]
    angle = statistics.median(angles) if angles else 0.0
    cos, sin = math.cos(-angle), math.sin(-angle)
    heights = [math.hypot(b.blx - b.tlx, b.bly - b.tly) for b in boxes]
    tol = 0.5 * (statistics.median(heights) or 1.0)
    placed = []
    for b, hgt in zip(boxes, heights):
        cx = (b.tlx + b.trx) / 2 + (b.blx - b.tlx) / 2
        cy = (b.tly + b.try_) / 2 + (b.bly - b.tly) / 2
        placed.append((cx * sin + cy * cos, cx * cos - cy * sin, b.text))  # (row coordinate, column, text)
    placed.sort()
    rows: list[list[tuple[float, float, str]]] = []
    for item in placed:
        if rows and abs(item[0] - statistics.fmean(r[0] for r in rows[-1])) <= tol:
            rows[-1].append(item)
        else:
            rows.append([item])
    return [" ".join(t for _, _, t in sorted(r, key=lambda i: i[1])) for r in rows]


# ------------------------------------------------------ amount suggestion ---

# 1,234.50 | 1234.50 | 185.00 | 185 ; optional $ ; Mexican format (comma thousands, dot cents)
_AMOUNT = re.compile(r"\$?\s*(\d{1,3}(?:,\d{3})+|\d+)(?:[.,](\d{2}))?(?!\d)")
# "TOTA[L1I|]": low-resolution OCR often reads the final L as I, 1 or |.
_TOTAL = re.compile(r"\b(?:t[o0]ta[l1i|]|importe\s+t[o0]ta[l1i|]|a\s+pagar)(?![a-z])", re.I)
_NOT_TOTAL = re.compile(r"\b(?:sub\s*-?\s*t[o0]ta[l1i|]|iva|ieps|descuento|cambio|efectivo|pago\s+con|propina|"
                        r"tarjeta|recibido|art[ií]culos|items?)\b", re.I)


def _amounts(line: str) -> list[Decimal]:
    out = []
    for whole, cents in _AMOUNT.findall(line):
        if not cents and "$" not in line:
            continue  # bare integers are usually quantities, folios or dates
        try:
            value = Decimal(whole.replace(",", "") + "." + (cents or "00"))
        except InvalidOperation:
            continue
        if Decimal("0") < value < Decimal("100000"):
            out.append(value)
    return out


def suggest_amount(lines: list[str]) -> tuple[Decimal | None, str]:
    """Pick the receipt total, or return None. Conservative: when unsure, suggest nothing."""
    for i, line in enumerate(lines):
        if _TOTAL.search(line) and not _NOT_TOTAL.search(line):
            here = _amounts(line)
            if not here and i + 1 < len(lines):  # "TOTAL" on one line, amount on the next
                here = _amounts(lines[i + 1])
            if here:
                return here[-1], f"Se leyó «{line.strip()}» en el recibo."
    return None, "No se encontró una línea de TOTAL legible; capture el monto a mano."


def read_receipt(image: bytes) -> OcrResult:
    if not ocr_available():
        return OcrResult(False, (), None, "El lector de recibos no está disponible en este equipo; capture el monto a mano.")
    if len(image) > MAX_IMAGE_BYTES:
        return OcrResult(True, (), None, "La foto es demasiado grande (máx. 10 MB); capture el monto a mano.")
    try:
        lines = recognize_lines(image)
    except Exception as exc:  # unreadable image, unsupported format: fall back, never guess
        return OcrResult(True, (), None, "No se pudo leer la foto; capture el monto a mano.", error=type(exc).__name__)
    amount, reason = suggest_amount(lines)
    return OcrResult(True, tuple(lines), amount, reason)
