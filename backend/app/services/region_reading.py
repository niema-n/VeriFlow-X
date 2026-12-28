"""CAP.OCR.06 — relecture d'une seule zone, à la pleine résolution de l'image, pour les valeurs qu'un caractère suffit à fausser.

Deux cas : un identifiant mêlant lettres et chiffres confondables (« 4SY » lu « 45Y »), et une date que d'autres dates du
document rendaient douteuse. Une seconde preuve n'est demandée que s'il y a un doute :
1. les deux moteurs ont lu la même valeur sur la page, sans lecture contraire : conservée ;
2. la zone, relue par Tesseract à deux échelles, redonne la même valeur, déjà lue avec une confiance élevée : conservée ;
3. sinon EasyOCR relit la zone. Tesseract stable : il faut l'accord. Tesseract instable (sa lecture change avec l'échelle,
   elle ne vaut rien ici) : il faut un score très élevé ET la même chaîne lue sur la page entière.
Dans les autres cas, abstention, et les lectures concurrentes sont conservées pour la personne.
"""

import logging
import re

logger = logging.getLogger(__name__)

CONFIRM_SCORE = 0.95          # score EasyOCR exigé seul (Tesseract instable)
AGREE_SCORE = 0.50            # score EasyOCR suffisant quand il confirme une lecture Tesseract stable
TRUSTED_SCORE = 0.90          # confiance de la valeur lue sur la page pour se passer du second moteur
DIGIT_LOOKALIKES = "012568"   # 0/O, 1/I, 2/Z, 5/S, 6/G, 8/B
LETTER_LOOKALIKES = "OQDIlSZGB"


def ambiguous_identifier(value: str) -> bool:
    """Vrai si une lettre et un chiffre se touchent et que l'un des deux peut se lire comme l'autre."""
    for first, second in zip(value or "", (value or "")[1:]):
        for digit, letter in ((first, second), (second, first)):
            if digit.isdigit() and letter.isalpha() and (digit in DIGIT_LOOKALIKES or letter in LETTER_LOOKALIKES):
                return True
    return False


def compact(value: str) -> str:
    return re.sub(r"\s", "", value or "").strip(".,:;'\"|_*()[]»«°")


def stable(reads: list[str]) -> str | None:
    """La valeur que Tesseract redonne à toutes les échelles, sinon None."""
    return reads[0] if reads and reads[0] and len(set(reads)) == 1 else None


def decide(tesseract: list[str], easy: str | None, easy_score: float, page_reads: set[str]) -> str | None:
    """Fonction pure : la valeur retenue après arbitrage, ou None (abstention)."""
    if not easy:
        return None
    steady = stable(tesseract)
    if steady is not None:
        return easy if steady == easy and easy_score >= AGREE_SCORE else None
    return easy if easy_score >= CONFIRM_SCORE and easy in page_reads else None


def _crop(image, box, scale: float):
    """box : coordonnées dans l'image préparée (mise à l'échelle « scale »). Rogne la zone à pleine résolution."""
    import numpy as np

    x1, y1, x2, y2 = (value / (scale or 1.0) for value in box)
    height = max(y2 - y1, 8)
    left, top = max(0, int(x1 - height / 2)), max(0, int(y1 - height / 4))
    right, bottom = min(image.width, int(x2 + height / 2)), min(image.height, int(y2 + height / 4))
    if right - left < 8 or bottom - top < 8:
        return None
    return np.array(image.crop((left, top, right, bottom)).convert("RGB"))


def read_tesseract(image, box, scale: float, parse) -> list[str]:
    import cv2

    from backend.app.services import document_representation as representation

    crop = _crop(image, box, scale)
    if crop is None:
        return []
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    reads = []
    for factor in (2, 3):
        big = cv2.resize(gray, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
        big = cv2.copyMakeBorder(big, 20, 20, 20, 20, cv2.BORDER_REPLICATE)
        words = representation.parse_tsv(representation._run_tesseract(
            representation.Image.fromarray(big), ["-l", "eng", "--psm", "7", "tsv"]))
        reads.append(parse(" ".join(word["text"] for word in words)) or "")
    return reads


def read_easyocr(image, box, scale: float, parse) -> tuple[str | None, float]:
    import cv2

    from backend.app.services import ocr_service

    crop = _crop(image, box, scale)
    if crop is None:
        return None, 0.0
    big = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    found = ocr_service.get_ocr_reader().readtext(big)
    if not found:
        return None, 0.0
    return parse(" ".join(item[1] for item in found)), round(min(float(item[2]) for item in found), 3)
