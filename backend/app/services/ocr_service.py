import math
from pathlib import Path
from contextlib import contextmanager
from statistics import median
from threading import Lock

import pymupdf
from PIL import Image

from backend.app.services import ocr_engine_service
from backend.app.services.document_file_service import (
    MAX_IMAGE_DIMENSION,
    MAX_IMAGE_PIXELS,
    InvalidDocument,
    check_image_size,
    load_document_image,
)


_reader = None
_reader_lock = Lock()
_inference_lock = Lock()
SPATIAL_READ_CONFIDENCE = .55
SPATIAL_MAX_EDGE = 1250


@contextmanager
def easyocr_slot():
    """Une seule inférence EasyOCR à la fois, dans le processus ET entre processus (API et worker).

    Le verrou inter-processus est un fichier du volume partagé des dépôts ; sans `fcntl` (Windows, tests) ou sans
    volume accessible, seul le verrou du processus s'applique."""
    with _inference_lock:
        try:
            import fcntl

            from backend.app.core.config import settings
            from backend.app.services.document_file_service import DEFAULT_UPLOAD_DIR

            folder = Path(settings.UPLOAD_DIR or DEFAULT_UPLOAD_DIR)
            handle = open(folder / ".easyocr.lock", "a")  # noqa: SIM115
        except (ImportError, OSError):
            yield
            return
        try:
            fcntl.flock(handle, fcntl.LOCK_EX)  # libéré aussi si le processus s'arrête
            yield
        finally:
            handle.close()


def get_ocr_reader():
    """Une seule instance, créée au premier besoin, même en accès concurrent."""
    global _reader
    with _reader_lock:
        if _reader is None:
            import easyocr

            _reader = easyocr.Reader(["fr", "en"], gpu=False)
        return _reader


_trace_state = __import__("threading").local()


def last_trace(category=None) -> dict:
    """Trace du dernier OCR texte de ce fil (moteur, raison, politique). EasyOCR par défaut si rien n'a été routé."""
    trace = getattr(_trace_state, "value", None)
    return trace or ocr_engine_service.trace("easyocr", "policy_easyocr", category or "unknown")


def recognize_routed(image: Image.Image, category: str) -> str:
    """OCR texte avec choix du moteur selon la politique et la catégorie ; repli EasyOCR tracé en cas de panne."""
    engine, reason = ocr_engine_service.choose_engine(category)
    if engine == "tesseract":
        try:
            text = ocr_engine_service.recognize_tesseract(image)
            _trace_state.value = ocr_engine_service.trace("tesseract", reason, category)
            return text
        except (ocr_engine_service.TesseractUnavailable, OSError, ValueError, __import__("subprocess").SubprocessError) as exc:
            engine, reason = "easyocr", f"tesseract_failed_fallback:{type(exc).__name__}"
    text = recognize_image(image)
    _trace_state.value = ocr_engine_service.trace(engine, reason, category)
    return text


def recognize_image(image: Image.Image) -> str:
    import numpy as np

    # Évite de multiplier les buffers d'inférence en mémoire.
    with easyocr_slot():
        results = get_ocr_reader().readtext(
            np.array(image), detail=0, paragraph=True
        )
    return "\n".join(results)


def group_spatial_blocks(detections, *, scale=(1.0, 1.0)):
    """Regroupe les boîtes par ligne après projection. Les polygones source restent intacts."""
    blocks = []
    angles = []
    for polygon, text, confidence in detections:
        points = [(float(x) / scale[0], float(y) / scale[1]) for x, y in polygon]
        text = " ".join(text.split())
        confidence = float(confidence)
        if (len(points) != 4 or not text or not 0 <= confidence <= 1
                or not all(math.isfinite(axis) for point in points for axis in point)):
            continue
        left, right = points[:2]
        dx, dy = right[0] - left[0], right[1] - left[1]
        if dx > 0 and abs(dy) <= dx * .14:
            angles.append(math.atan2(dy, dx))
        blocks.append({"polygon": points, "text": text, "confidence": confidence})

    angle = median(angles) if len(angles) >= 3 else 0.0
    cosine, sine = math.cos(angle), math.sin(angle)
    for block in blocks:
        projected = [(cosine*x + sine*y, -sine*x + cosine*y) for x, y in block["polygon"]]
        xs, ys = zip(*projected)
        block["layout_box"] = [min(xs), min(ys), max(xs), max(ys)]
    # An anchor is kept fixed for the entire row, so a sequence of progressively
    # shifted boxes cannot bridge two neighbouring lines.
    def vertical(block):
        _, top, _, bottom = block["layout_box"]
        return (top + bottom) / 2, bottom - top

    rows = []
    for block in sorted(blocks, key=lambda block: vertical(block)[0]):
        middle, height = vertical(block)
        if height <= 0:
            continue
        if rows:
            anchor, anchor_height = vertical(rows[-1][0])
            if abs(middle - anchor) <= .44 * min(height, anchor_height):
                rows[-1].append(block)
                continue
        rows.append([block])
    for row in rows:
        row.sort(key=lambda block: block["layout_box"][0])
    return rows


def recognize_spatial_image(image: Image.Image, *, max_edge=None) -> tuple[str, list]:
    import numpy as np

    size = image.size
    if max_edge and max(size) > max_edge:
        resized = tuple(max(1, round(dimension * max_edge / max(size))) for dimension in size)
        with image.resize(resized, Image.Resampling.LANCZOS) as scaled:
            pixels = np.array(scaled)
        scale = (resized[0] / size[0], resized[1] / size[1])
    else:
        pixels, scale = np.array(image), (1.0, 1.0)
    with easyocr_slot():
        detections = get_ocr_reader().readtext(pixels, detail=1, paragraph=False)
    rows = group_spatial_blocks(detections, scale=scale)
    return "\n".join(" ".join(block["text"] for block in row) for row in rows), rows


def extract_page_ocr(page, *, spatial=False):
    width, height = page.rect.width, page.rect.height
    if not all(math.isfinite(v) and v > 0 for v in (width, height)):
        raise InvalidDocument("Dimensions de page PDF invalides.")
    # Limite aussi le rendu des PDF dont les pages ont une très grande surface.
    scale = min(
        2.0,
        (MAX_IMAGE_DIMENSION - 2) / max(width, height),
        math.sqrt((MAX_IMAGE_PIXELS / 2) / (width * height)),
    )
    pix = page.get_pixmap(
        matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False
    )
    check_image_size(pix.width, pix.height)
    with Image.frombytes("RGB", (pix.width, pix.height), pix.samples) as image:
        if spatial:
            text, rows = recognize_spatial_image(image)
            return text, rows, pix.height
        return recognize_routed(image, "scanned_pdf_page")


def extract_image_text(file_path: Path, *, spatial=False, max_edge=None) -> dict:
    with load_document_image(file_path) as image:
        if spatial:
            text, rows = recognize_spatial_image(image, max_edge=max_edge)
        else:
            text = recognize_image(image)
    page = {"page_number": 1, "method": "easyocr", "text": text}
    if spatial:
        page["ocr_rows"] = rows
        page["layout_height"] = image.height
    return {
        "page_count": 1,
        "text": text,
        "pages": [page],
        "method": "easyocr",
    }


def extract_scanned_pdf_text(file_path: Path) -> dict:
    pages = []
    with pymupdf.open(file_path) as document:
        for index, page in enumerate(document):
            text = extract_page_ocr(page)
            trace = last_trace("scanned_pdf_page")
            pages.append({
                "page_number": index + 1,
                "method": trace["ocr_engine"],
                "text": text,
                **ocr_engine_service.visible_trace(trace),
            })
    return {
        "page_count": len(pages),
        "text": "\n\n".join(page["text"] for page in pages),
        "pages": pages,
        "method": pages[0]["method"] if pages and len({p["method"] for p in pages}) == 1 else "mixed" if pages else "easyocr",
    }


def extract_document_ocr(file_path: Path) -> dict:
    if file_path.suffix.lower() == ".pdf":
        return extract_scanned_pdf_text(file_path)
    return extract_image_text(file_path)
