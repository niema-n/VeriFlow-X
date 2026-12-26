"""A2 : lignes de facture enregistrées.

- GET  /documents/{id}/line-items/saved : relecture, sans écriture (comme /saved-fields).
- POST /documents/{id}/line-items/save  : écriture, désactivée par défaut. Elle n'est enregistrée et
  accessible qu'en APP_ENV=local avec ENABLE_LOCAL_INVOICE_CORRECTIONS=true, depuis la boucle locale, sans
  proxy ni origine étrangère (même garde que les corrections locales), faute d'authentification.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.routes.documents import _file_path, _get_document
from backend.app.api.routes.invoices import require_local_corrections
from backend.app.db.database import get_db
from backend.app.models.invoice import Invoice
from backend.app.schemas.document import DocumentType
from backend.app.services import line_item_extraction_service
from backend.app.services.invoice_line_item_service import (
    InvoiceNotRegistered,
    LineItemsConflict,
    LineItemsRefused,
    read_saved_line_items,
    save_invoice_line_items,
)


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["Documents"])
write_router = APIRouter(prefix="/documents", tags=["Écritures locales"],
                         dependencies=[Depends(require_local_corrections)])


@router.get("/{document_id}/line-items/saved", summary="Consulter les lignes de facture enregistrées")
def get_saved_line_items(document_id: int, db: Session = Depends(get_db)):
    _get_document(db, document_id)
    try:
        saved = read_saved_line_items(db, document_id)
    except InvoiceNotRegistered as error:
        raise HTTPException(404, str(error)) from None
    if saved is None:
        raise HTTPException(404, "Aucune ligne enregistrée pour cette facture.")
    return saved


@write_router.post(
    "/{document_id}/line-items/save",
    status_code=status.HTTP_201_CREATED,
    summary="Enregistrer les lignes extraites d'une facture (local uniquement, pas une approbation)",
    responses={200: {"description": "Lignes identiques déjà enregistrées : aucune écriture"},
               404: {"description": "Document ou fichier absent, ou route désactivée"},
               409: {"description": "Facture non enregistrée ou décidée, contenu différent, incohérence, concurrence"},
               415: {"description": "Document non PDF"},
               422: {"description": "Document non facture ou extraction non enregistrable"},
               500: {"description": "Échec de la transaction"}},
)
def save_line_items(document_id: int, response: Response, db: Session = Depends(get_db)):
    # Aucun corps n'est lu : les lignes sont recalculées côté serveur à partir du PDF enregistré.
    document = _get_document(db, document_id)
    if document.document_type != DocumentType.INVOICE.value:
        raise HTTPException(422, "Cette opération est réservée aux factures.")
    file_path = _file_path(document)
    if file_path.suffix.lower() != ".pdf":
        raise HTTPException(415, "L'enregistrement des lignes accepte uniquement les PDF à texte natif.")
    if db.scalar(select(Invoice.id).where(Invoice.document_id == document_id)) is None:
        raise HTTPException(409, "Aucune facture enregistrée pour ce document : lancez d'abord analyze-and-save.")
    db.rollback()  # aucune transaction ouverte pendant l'extraction
    try:
        extraction = line_item_extraction_service.extract_line_items(file_path)
    except Exception:
        logger.error("Échec de l'extraction des lignes du document %s.", document_id)
        raise HTTPException(422, "Impossible d'extraire les lignes du document.") from None
    try:
        result = save_invoice_line_items(db, document_id, extraction)
    except LineItemsRefused as error:
        raise HTTPException(422, {"message": str(error), "extraction_status": extraction.get("status"),
                                  "reasons": error.reasons}) from None
    except (InvoiceNotRegistered, LineItemsConflict) as error:
        raise HTTPException(409, str(error)) from None
    except Exception:
        logger.error("Échec de l'enregistrement des lignes du document %s.", document_id)
        raise HTTPException(500, "Impossible d'enregistrer les lignes.") from None
    if result["status"] == "already_saved":
        response.status_code = status.HTTP_200_OK
    return result
