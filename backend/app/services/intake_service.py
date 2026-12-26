"""Analyse avant import : type de document proposé, fournisseur proposé, fichier déjà importé. Rien n'est enregistré.

Le fichier passe par les mêmes contrôles que l'import (pièces jointes PDF comprises), est lu puis supprimé. Une
proposition n'est qu'une proposition : l'opérateur la voit, la garde ou la remplace.
"""

import hashlib
import logging
import re
from pathlib import Path

import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.ingestion_job import IngestionJob
from backend.app.services import document_representation as representation
from backend.app.services import ocr_engine_service, structured_extraction_service as structured
from backend.app.services.document_file_service import load_document_image
from backend.app.services.field_extraction_service import extract_invoice_fields

logger = logging.getLogger(__name__)
# L'ordre compte : un bon de livraison ou de commande cite souvent une facture, jamais l'inverse dans son titre.
TITLES = (
    ("delivery_note", re.compile(r"bon de livraison|delivery note|bordereau de livraison|packing slip")),
    ("purchase_order", re.compile(r"bon de commande|purchase order")),
    ("invoice", re.compile(r"facture|invoice|note de facturation|avoir|credit note")),
)


def _first_page(path: Path) -> tuple[dict | None, str]:
    """Première page seulement : texte natif, sinon Tesseract s'il est installé."""
    if path.suffix.lower() == ".pdf":
        with pymupdf.open(path) as document:
            page = document[0]
            if page.get_text("text").strip():
                return representation.native_page(page, 1), "native"
            if ocr_engine_service.tesseract_version() is None:
                return None, "unreadable"
            pixels = page.get_pixmap(dpi=150, colorspace=pymupdf.csRGB, alpha=False)
            from PIL import Image

            image = Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples)
    else:
        if ocr_engine_service.tesseract_version() is None:
            return None, "unreadable"
        image = load_document_image(path)
    return representation.tesseract_page(image, 1), "ocr"


def suggest(path: Path) -> dict:
    result = {"suggested_type": None, "type_basis": None, "suggested_supplier": None, "text_source": "unreadable"}
    try:
        page, source = _first_page(path)
        if page is None:
            return result
        result["text_source"] = source
        lines = [representation.line_text(line) for line in page["lines"]]
        for line in lines[:12]:
            folded = structured.fold(line).casefold()
            found = next((kind for kind, pattern in TITLES if pattern.search(folded)), None)
            if found:
                result.update(suggested_type=found, type_basis=line.strip()[:80])
                break
        seen = structured.observe([page])
        status, value, _ = structured.select(seen["observations"], "supplier")
        if status != "found":
            value = extract_invoice_fields("\n".join(lines)).get("supplier")
        result["suggested_supplier"] = value
    except Exception:  # une proposition manquante n'empêche jamais l'import
        logger.warning("Analyse avant import impossible.", exc_info=True)
    return result


def already_imported(db: Session, path: Path) -> list[int]:
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    found = db.scalars(select(IngestionJob.document_id).where(IngestionJob.content_sha256 == digest,
                                                              IngestionJob.document_id.is_not(None)))
    return sorted(set(found))
