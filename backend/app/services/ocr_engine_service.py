"""Choix configurable et traçable du moteur OCR (P1.11).

Politique ``OCR_ENGINE_POLICY`` : ``easyocr`` (comportement historique), ``tesseract`` (forcé, repli EasyOCR en cas de
panne) ou ``hybrid`` (défaut : Tesseract seulement pour les catégories qualifiées, EasyOCR ailleurs). PyMuPDF reste
prioritaire pour les PDF natifs : ce module n'intervient que lorsqu'un OCR est de toute façon nécessaire.

Catégories qualifiées (benchmark P1.8, docs/v3/P1-7-a-10-sujet4-ocr.md) :
- ``scanned_pdf_page`` : page PDF rastérisée, texte imprimé : Tesseract (CER 0,17 contre 0,32, 0,7 s contre 12-25 s) ;
- ``image`` : photos et scans : non qualifiée (aucune vérité texte mesurée), EasyOCR reste le moteur.
Chaque décision renvoie une trace (moteur, raison, politique, version) enregistrée avec le résultat.
"""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

POLICIES = ("easyocr", "tesseract", "hybrid")
QUALIFIED = {"scanned_pdf_page": "tesseract", "image": "easyocr"}
DEFAULT_POLICY = "hybrid"
DEFAULT_LANGS = "fra+eng"
DEFAULT_PSM = "6"
TIMEOUT_SECONDS = 120
_version_cache = {}


class TesseractUnavailable(RuntimeError):
    pass


def policy() -> str:
    value = os.environ.get("OCR_ENGINE_POLICY", DEFAULT_POLICY).strip().lower()
    if value not in POLICIES:
        raise ValueError(f"OCR_ENGINE_POLICY invalide : {value!r} (attendu : {', '.join(POLICIES)})")
    return value


def tesseract_command() -> str | None:
    configured = os.environ.get("TESSERACT_CMD")
    if configured:
        return configured if shutil.which(configured) or Path(configured).is_file() else None
    return shutil.which("tesseract")


def tesseract_version() -> str | None:
    command = tesseract_command()
    if command is None:
        return None
    if command not in _version_cache:
        try:
            out = subprocess.run([command, "--version"], capture_output=True, text=True, timeout=15)
            _version_cache[command] = (out.stdout or out.stderr).splitlines()[0].strip()
        except (OSError, subprocess.SubprocessError, IndexError):
            _version_cache[command] = None
    return _version_cache[command]


def choose_engine(category: str) -> tuple[str, str]:
    """Moteur et raison pour une catégorie ; EasyOCR si Tesseract est demandé mais absent."""
    active = policy()
    if active == "easyocr":
        return "easyocr", "policy_easyocr"
    wanted = "tesseract" if active == "tesseract" else QUALIFIED.get(category, "easyocr")
    if wanted == "tesseract":
        if tesseract_version() is None:
            return "easyocr", "tesseract_unavailable_fallback"
        return "tesseract", "policy_tesseract" if active == "tesseract" else "category_qualified"
    return "easyocr", "category_not_qualified"


_LANGUAGES: dict[str, frozenset] = {}


def tesseract_languages() -> frozenset:
    """Langues installées pour le binaire courant (mémorisées)."""
    command = tesseract_command()
    if command is None:
        return frozenset()
    if command not in _LANGUAGES:
        try:
            out = subprocess.run([command, "--list-langs"], capture_output=True, text=True, timeout=20)
            _LANGUAGES[command] = frozenset(line.strip() for line in out.stdout.splitlines()[1:] if line.strip())
        except (OSError, subprocess.SubprocessError):
            return frozenset()
    return _LANGUAGES[command]


def recognize_tesseract(image: Image.Image) -> str:
    command = tesseract_command()
    if command is None:
        raise TesseractUnavailable("tesseract introuvable")
    langs = os.environ.get("TESSERACT_LANGS", DEFAULT_LANGS)
    psm = os.environ.get("TESSERACT_PSM", DEFAULT_PSM)
    if psm not in {"3", "4", "6", "11"} or not all(part.isalpha() or part == "+" for part in langs):
        raise ValueError("TESSERACT_LANGS ou TESSERACT_PSM invalide")
    fd, name = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        image.save(name)
        out = subprocess.run([command, name, "stdout", "-l", langs, "--psm", psm], capture_output=True, text=True,
                             timeout=TIMEOUT_SECONDS, encoding="utf-8", errors="replace")
        if out.returncode:
            raise TesseractUnavailable(f"code {out.returncode}: {out.stderr.strip()[:120]}")
        return out.stdout
    finally:
        Path(name).unlink(missing_ok=True)


def trace(engine: str, reason: str, category: str) -> dict:
    return {"ocr_engine": engine, "ocr_engine_reason": reason, "ocr_policy": policy(), "ocr_category": category,
            "ocr_engine_version": tesseract_version() if engine == "tesseract" else "easyocr==1.7.2"}


def visible_trace(info: dict) -> dict:
    """Trace à exposer dans la réponse : seulement quand le moteur n'est pas l'EasyOCR historique ou qu'un repli a eu lieu.
    Une page EasyOCR sans repli garde exactement le contrat d'API validé (absence de trace = comportement historique)."""
    if info.get("ocr_engine") != "easyocr" or "fallback" in info.get("ocr_engine_reason", ""):
        return info
    return {}
