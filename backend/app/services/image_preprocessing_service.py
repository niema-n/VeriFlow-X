"""Prétraitement OCR optionnel : rendu PDF à 150 DPI, redressement et amélioration quand nécessaire.

Module additif : aucune route et aucun service existant ne l'appelle par défaut. Le comportement validé de
``ocr_service`` (rendu à l'échelle 2,0, sans redressement) reste donc inchangé ; ce module sert d'option
mesurée (voir docs/v3/P1-7-a-10-sujet4-ocr.md). Dépendances : numpy, OpenCV, Pillow, PyMuPDF (déjà requis).
"""

import math

import numpy as np
from PIL import Image

from backend.app.services.document_file_service import MAX_IMAGE_DIMENSION, MAX_IMAGE_PIXELS, check_image_size

TARGET_DPI = 150
POINTS_PER_INCH = 72.0
MAX_SKEW_DEGREES = 15.0
MIN_SKEW_TO_CORRECT = 0.5      # en dessous, la rotation dégrade plus qu'elle n'aide
MIN_SKEW_CONFIDENCE = 1.15     # rapport entre le meilleur score de projection et celui de l'image non tournée
LOW_CONTRAST = 100.0           # écart encre/papier (classes d'Otsu) ; mesuré 143-255 sur les 28 pages du banc P1.8
LOW_SHARPNESS = 1000.0         # variance du laplacien près de l'encre ; mesuré 7 900-37 600, une page floue à 140


def render_scale(width_pt: float, height_pt: float, dpi: int = TARGET_DPI) -> float:
    """Échelle PyMuPDF pour ``dpi``, plafonnée comme ``ocr_service`` (dimension et surface maximales)."""
    if not all(math.isfinite(v) and v > 0 for v in (width_pt, height_pt)):
        raise ValueError("Dimensions de page invalides.")
    return min(
        dpi / POINTS_PER_INCH,
        (MAX_IMAGE_DIMENSION - 2) / max(width_pt, height_pt),
        math.sqrt((MAX_IMAGE_PIXELS / 2) / (width_pt * height_pt)),
    )


def render_pdf_page(page, dpi: int = TARGET_DPI) -> Image.Image:
    """Rend une page PyMuPDF en RGB à ``dpi`` (150 par défaut)."""
    import pymupdf

    scale = render_scale(page.rect.width, page.rect.height, dpi)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
    check_image_size(pix.width, pix.height)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _binary_ink(gray: np.ndarray) -> np.ndarray:
    import cv2

    scale = 800.0 / max(gray.shape)
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else gray
    _, ink = cv2.threshold(cv2.GaussianBlur(small, (3, 3), 0), 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return ink


def estimate_skew(gray: np.ndarray, max_angle: float = MAX_SKEW_DEGREES) -> tuple[float, float]:
    """Inclinaison du texte en degrés (positif = page tournée dans le sens horaire) et confiance.

    Profil de projection horizontale : la variance des sommes par ligne est maximale quand les lignes de texte
    sont horizontales. La confiance compare ce maximum au score sans rotation.
    """
    import cv2

    ink = _binary_ink(gray)
    if ink.sum() == 0:
        return 0.0, 1.0
    height, width = ink.shape
    centre = (width / 2, height / 2)

    def score(angle: float) -> float:
        matrix = cv2.getRotationMatrix2D(centre, angle, 1.0)
        rotated = cv2.warpAffine(ink, matrix, (width, height), flags=cv2.INTER_NEAREST)
        return float(np.var(rotated.sum(axis=1) / 255.0))

    coarse = np.arange(-max_angle, max_angle + 1e-9, 1.0)
    best = max(coarse, key=score)
    fine = np.arange(best - 1.0, best + 1.0 + 1e-9, 0.1)
    best = max(fine, key=score)
    base = score(0.0)
    confidence = score(best) / base if base > 0 else 1.0
    # La rotation trouvée corrige la page : anti-horaire de ``best`` pour une page inclinée dans le sens horaire.
    return float(best), float(confidence)


def deskew(image: Image.Image, angle: float) -> Image.Image:
    """Redresse l'image de ``angle`` degrés (valeur renvoyée par ``estimate_skew``), fond blanc."""
    import cv2

    pixels = np.array(image.convert("RGB"))
    height, width = pixels.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
    rotated = cv2.warpAffine(pixels, matrix, (width, height), flags=cv2.INTER_CUBIC,
                             borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))
    return Image.fromarray(rotated)


def quality_metrics(gray: np.ndarray) -> dict:
    """Contraste encre/papier et netteté autour de l'encre. Une page blanche à texte clairsemé a un écart-type de gris
    faible mais n'est pas pour autant peu contrastée : l'écart-type global était un mauvais critère (voir P1.8)."""
    import cv2

    threshold, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    dark, light = gray[gray <= threshold], gray[gray > threshold]
    contrast = float(light.mean() - dark.mean()) if dark.size and light.size else 0.0
    ink = cv2.dilate((gray <= threshold).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F)[ink].var()) if ink.any() else 0.0
    return {"contrast": contrast, "sharpness": sharpness}


def enhance(image: Image.Image) -> Image.Image:
    """CLAHE sur la luminance puis masque flou léger. Pas de binarisation : EasyOCR et Tesseract gèrent le fond."""
    import cv2

    bgr = cv2.cvtColor(np.array(image.convert("RGB")), cv2.COLOR_RGB2BGR)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    lab[..., 0] = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(lab[..., 0])
    out = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    blurred = cv2.GaussianBlur(out, (0, 0), 1.2)
    out = cv2.addWeighted(out, 1.5, blurred, -0.5, 0)
    return Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB))


def preprocess(image: Image.Image, *, do_deskew: bool = True, do_enhance: bool = True) -> tuple[Image.Image, dict]:
    """Applique le redressement et l'amélioration seulement quand ils sont justifiés. Retourne l'image et un rapport."""
    import cv2

    gray = cv2.cvtColor(np.array(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    report = {"deskewed": False, "enhanced": False, **quality_metrics(gray)}
    angle, confidence = (estimate_skew(gray) if do_deskew else (0.0, 1.0))
    report.update({"skew_degrees": angle, "skew_confidence": confidence})
    out = image
    if do_deskew and MIN_SKEW_TO_CORRECT <= abs(angle) <= MAX_SKEW_DEGREES and confidence >= MIN_SKEW_CONFIDENCE:
        out = deskew(out, angle)
        report["deskewed"] = True
    if do_enhance and (report["contrast"] < LOW_CONTRAST or report["sharpness"] < LOW_SHARPNESS):
        out = enhance(out)
        report["enhanced"] = True
    return out, report


def denoise(image: Image.Image) -> Image.Image:
    """Réduction de bruit non locale (fastNlMeans) sur la luminance, avec un seuil modéré pour ne pas effacer les traits fins."""
    import cv2

    gray = cv2.cvtColor(np.array(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    return Image.fromarray(cv2.fastNlMeansDenoising(gray, None, h=10, templateWindowSize=7, searchWindowSize=21)).convert("RGB")


def binarize_adaptive(image: Image.Image) -> Image.Image:
    """Binarisation adaptative gaussienne (fenêtre impaire proportionnelle à la largeur). Option mesurée, jamais activée par défaut."""
    import cv2

    gray = cv2.cvtColor(np.array(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    block = max(15, (image.width // 40) | 1)
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, 15)
    return Image.fromarray(binary).convert("RGB")


def noise_level(gray: np.ndarray) -> float:
    """Estimation robuste de l'écart-type du bruit (MAD du laplacien, Immerkaer simplifié) ; ≈ 0-2 sur un rendu PDF propre."""
    import cv2

    lap = cv2.Laplacian(gray.astype(np.float32), cv2.CV_32F)
    return float(np.median(np.abs(lap - np.median(lap))) * 1.4826 / 2.2)
