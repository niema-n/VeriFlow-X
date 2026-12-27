"""B2 : prévisualisation locale du rapprochement facture / commande / livraisons (lecture seule).

POST /matching/preview : le corps ne contient que des identifiants de documents ; les valeurs sont extraites
côté serveur depuis les PDF enregistrés. Aucune écriture, aucune décision, validation_status jamais modifié.
POST /matching/runs : même calcul côté serveur, puis enregistrement du résultat pour les statistiques (DASH.16/23) ;
le client ne fournit toujours que des identifiants, et aucune décision financière n'est prise.
Source des lignes de facture : voir matching_source_service (C1).
Faute d'authentification adaptée, la route n'existe qu'en APP_ENV=local avec ENABLE_LOCAL_INVOICE_CORRECTIONS
et n'accepte que la boucle locale, sans proxy ni origine étrangère (même garde que les écritures locales).
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from backend.app.api.routes.documents import _file_path, _get_document
from backend.app.api.routes.invoices import require_local_corrections
from backend.app.api.routes.line_reviews import _actor
from backend.app.db.database import get_db
from backend.app.schemas.document import DocumentType
from backend.app.services import matching_run_service, matching_source_service


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/matching", tags=["Rapprochement (local)"],
                   dependencies=[Depends(require_local_corrections)])
LABELS = {DocumentType.INVOICE.value: "une facture", DocumentType.PURCHASE_ORDER.value: "un bon de commande",
          DocumentType.DELIVERY_NOTE.value: "un bon de livraison"}


class MatchingPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_document_id: int = Field(gt=0)
    purchase_order_document_id: int = Field(gt=0)
    delivery_note_document_ids: list[int] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def distinct_documents(self):
        ids = [self.invoice_document_id, self.purchase_order_document_id, *self.delivery_note_document_ids]
        if any(i <= 0 for i in ids) or len(set(ids)) != len(ids):
            raise ValueError("Identifiants de documents positifs et distincts requis.")
        return self


@router.post(
    "/preview",
    summary="Prévisualiser le rapprochement facture / commande / livraisons (local, sans écriture ni décision)",
    responses={404: {"description": "Document ou fichier absent, ou route indisponible"},
               415: {"description": "Document non PDF"},
               422: {"description": "Type de document incorrect, sélection invalide ou extraction impossible"}},
)
def preview_matching(request: MatchingPreviewRequest, db: Session = Depends(get_db)):
    return _compute(request, db)


@router.post("/runs", status_code=201,
             summary="Recalculer un rapprochement et enregistrer son résultat (aucune décision financière)")
def record_matching(request: MatchingPreviewRequest, http: Request, db: Session = Depends(get_db)):
    result = _compute(request, db)
    run = matching_run_service.record(db, request.invoice_document_id, request.purchase_order_document_id,
                                      request.delivery_note_document_ids, result, _actor(http))
    return {**result, "persisted": True, "run_id": run.id}


def _compute(request: MatchingPreviewRequest, db: Session) -> dict:
    selection = [(request.invoice_document_id, DocumentType.INVOICE.value),
                 (request.purchase_order_document_id, DocumentType.PURCHASE_ORDER.value),
                 *[(i, DocumentType.DELIVERY_NOTE.value) for i in request.delivery_note_document_ids]]
    paths = {}
    for document_id, expected in selection:
        document = _get_document(db, document_id)
        if document.document_type != expected:
            raise HTTPException(422, f"Le document {document_id} n'est pas {LABELS[expected]}.")
        path = _file_path(document)
        if path.suffix.lower() != ".pdf":
            raise HTTPException(415, f"Le document {document_id} n'est pas un PDF à texte natif.")
        paths[document_id] = path
    db.rollback()  # lecture terminée : aucune transaction ouverte pendant les extractions
    try:
        # C1 : lignes A2 enregistrées si elles existent (instantané vérifié), sinon extraction A1 temporaire.
        return matching_source_service.preview_matching_from_sources(
            db,
            (request.invoice_document_id, paths[request.invoice_document_id]),
            (request.purchase_order_document_id, paths[request.purchase_order_document_id]),
            [(i, paths[i]) for i in request.delivery_note_document_ids])
    except Exception:
        logger.error("Échec de la prévisualisation du rapprochement.")
        raise HTTPException(422, "Impossible de calculer le rapprochement.") from None
