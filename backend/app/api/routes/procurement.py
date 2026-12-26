"""B1 : prévisualisation des lignes d'un bon de commande ou d'un bon de livraison (lecture seule).

GET /documents/{id}/procurement-lines : aucune écriture en base, aucune modification de document.
Mêmes protections que la prévisualisation A1 (recherche du document, fichier dans le stockage contrôlé).
"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.api.routes.documents import _extraction_response, _file_path, _get_document
from backend.app.db.database import get_db
from backend.app.schemas.document import DocumentType
from backend.app.services import procurement_extraction_service


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["Documents"])
SUPPORTED = {DocumentType.PURCHASE_ORDER.value, DocumentType.DELIVERY_NOTE.value}


@router.get(
    "/{document_id}/procurement-lines",
    summary="Prévisualiser un bon de commande ou de livraison PDF à texte natif (lecture seule)",
    responses={415: {"description": "Document non PDF : OCR non pris en charge"},
               422: {"description": "Document ni bon de commande ni bon de livraison, ou illisible"}},
)
def preview_procurement_lines(document_id: int, db: Session = Depends(get_db)):
    document = _get_document(db, document_id)
    if document.document_type not in SUPPORTED:
        hint = " Pour une facture, utilisez /line-items." if document.document_type == DocumentType.INVOICE.value else ""
        raise HTTPException(422, "Cette opération est réservée aux bons de commande et de livraison." + hint)
    file_path = _file_path(document)
    if file_path.suffix.lower() != ".pdf":
        raise HTTPException(415, "L'extraction accepte uniquement les PDF à texte natif (OCR non pris en charge).")
    try:
        result = procurement_extraction_service.extract_procurement_document(file_path, document.document_type)
    except Exception:
        logger.error("Échec de l'extraction du document d'achat %s.", document_id)
        raise HTTPException(422, "Impossible d'extraire les lignes du document.") from None
    return _extraction_response(document, result)
