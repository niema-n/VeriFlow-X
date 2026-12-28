"""Rapprochement facture / commande / livraisons.

Le client ne fournit que des identifiants : les valeurs sont lues côté serveur dans les documents enregistrés.
POST /matching/preview   calcul sans écriture ;      POST /matching/runs        calcul puis enregistrement (idempotent)
POST /matching/suggest   sélection automatique ;     POST /matching/batch       rapprochement de plusieurs factures
GET  /matching/runs      historique ;                GET  /matching/runs/{id}   détail et historique d'une facture
POST /matching/runs/{id}/decision   validation, rejet, annulation ;   GET /matching/anomalies   anomalies ouvertes
Aucune route n'approuve une facture ni un paiement, et validation_status n'est jamais modifié.
Source des lignes de facture : voir matching_source_service (C1). Même garde locale que les écritures locales.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.routes.documents import _file_path, _get_document
from backend.app.api.routes.invoices import require_local_corrections
from backend.app.api.routes.line_reviews import _actor
from backend.app.core.config import settings
from backend.app.db.database import get_db
from backend.app.models import Document, MatchingRun
from backend.app.schemas.document import DocumentType
from backend.app.security import audit
from backend.app.services import matching_run_service, matching_selection_service, matching_source_service


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/matching", tags=["Rapprochement (local)"],
                   dependencies=[Depends(require_local_corrections)])
LABELS = {DocumentType.INVOICE.value: "une facture", DocumentType.PURCHASE_ORDER.value: "un bon de commande",
          DocumentType.DELIVERY_NOTE.value: "un bon de livraison"}
MAX_BATCH = 50


class MatchingPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_document_id: int = Field(gt=0)
    purchase_order_document_id: int = Field(gt=0)
    delivery_note_document_ids: list[int] = Field(default_factory=list, max_length=50)  # vide : rapprochement à deux
    additional_purchase_order_document_ids: list[int] = Field(default_factory=list, max_length=4)

    @property
    def order_ids(self) -> list[int]:
        return [self.purchase_order_document_id, *self.additional_purchase_order_document_ids]

    @model_validator(mode="after")
    def distinct_documents(self):
        ids = [self.invoice_document_id, *self.order_ids, *self.delivery_note_document_ids]
        if any(i <= 0 for i in ids) or len(set(ids)) != len(ids):
            raise ValueError("Identifiants de documents positifs et distincts requis.")
        return self


class SuggestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invoice_document_id: int = Field(gt=0)


class BatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invoice_document_ids: list[int] = Field(default_factory=list, max_length=MAX_BATCH)  # vide : factures non traitées


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str = Field(pattern="^(approve|reject|cancel)$")
    reason: str = Field(default="", max_length=1000)
    expected_version: int = Field(ge=1)


@router.post(
    "/preview",
    summary="Prévisualiser le rapprochement facture / commande / livraisons (local, sans écriture ni décision)",
    responses={404: {"description": "Document ou fichier absent, ou route indisponible"},
               415: {"description": "Document non PDF"},
               422: {"description": "Type de document incorrect, sélection invalide ou extraction impossible"}},
)
def preview_matching(request: MatchingPreviewRequest, db: Session = Depends(get_db)):
    invoice, orders, notes = _sources(request, db)
    return _guarded(lambda: matching_source_service.preview_matching_from_sources(
        db, invoice, orders[0], notes, orders[1:], _unselected(db, orders, notes)))


@router.post("/runs", status_code=201,
             summary="Recalculer un rapprochement et enregistrer son résultat (aucune décision financière)",
             responses={200: {"description": "Résultat identique déjà enregistré"}})
def record_matching(request: MatchingPreviewRequest, http: Request, response: Response,
                    db: Session = Depends(get_db)):
    run, result, created = _record(request, db, http, "manual")
    if not created:
        response.status_code = 200
    return {**result, "persisted": True, "run_id": run.id}


@router.post("/suggest", summary="Sélectionner automatiquement les documents liés à une facture")
def suggest(request: SuggestRequest, db: Session = Depends(get_db)):
    return _guarded(lambda: _suggest(db, request.invoice_document_id))


@router.post("/batch", summary="Rapprocher plusieurs factures (enregistre, ne valide jamais)")
def batch(request: BatchRequest, http: Request, db: Session = Depends(get_db)):
    ids = list(dict.fromkeys(request.invoice_document_ids))
    if not ids:
        done = select(MatchingRun.invoice_document_id)
        ids = list(db.scalars(select(Document.id).where(Document.document_type == DocumentType.INVOICE.value,
                                                        Document.id.not_in(done))
                              .order_by(Document.id).limit(MAX_BATCH)))
    items = []
    for invoice_id in ids:
        item = {"invoice_document_id": invoice_id, "run_id": None, "status": None, "score": None}
        try:
            selection = _suggest(db, invoice_id)
            if selection["status"] != "selected":
                items.append({**item, "outcome": "skipped", "reason": selection["reason"]})
                continue
            orders = selection["purchase_order_document_ids"]
            chosen = MatchingPreviewRequest(
                invoice_document_id=invoice_id, purchase_order_document_id=orders[0],
                additional_purchase_order_document_ids=orders[1:],
                delivery_note_document_ids=selection["delivery_note_document_ids"])
            run, result, created = _record(chosen, db, http, "batch", require_delivery=True)
            items.append({**item, "outcome": "recorded" if created else "unchanged", "reason": selection["reason"],
                          "run_id": run.id, "status": result["status"], "score": result["score"]})
        except HTTPException as error:
            db.rollback()
            items.append({**item, "outcome": "error", "reason": str(error.detail)})
        except Exception:
            db.rollback()
            logger.error("Échec d'un rapprochement du lot.")
            items.append({**item, "outcome": "error", "reason": "Rapprochement impossible pour cette facture."})
    counts = {name: sum(i["outcome"] == name for i in items) for name in ("recorded", "unchanged", "skipped", "error")}
    return {"items": items, "counts": counts}


@router.get("/runs", summary="Historique des rapprochements enregistrés")
def list_runs(db: Session = Depends(get_db), q: str = Query("", max_length=100),
              status: str = Query("", pattern="^(|consistent|review_required|discrepancies|blocked|not_matchable)$"),
              decision: str = Query("", pattern="^(|pending|approved|rejected|cancelled)$"),
              sort: str = Query("recent", pattern="^(recent|oldest|score|supplier|status)$"),
              page: int = Query(1, ge=1, le=100000), size: int = Query(20, ge=1, le=100), history: bool = False):
    return matching_run_service.search(db, q=q, status=status, decision=decision, sort=sort, page=page, size=size,
                                       history=history)


@router.get("/runs/{run_id}", summary="Détail d'un rapprochement enregistré")
def get_run(run_id: int, db: Session = Depends(get_db)):
    found = matching_run_service.get(db, run_id)
    if found is None:
        raise HTTPException(404, "Rapprochement introuvable.")
    return found


@router.post("/runs/{run_id}/decision", summary="Valider, rejeter ou annuler un rapprochement (justifié, audité)")
def decide(run_id: int, body: DecisionRequest, http: Request, db: Session = Depends(get_db)):
    who = _principal(http)
    action = f"matching.{body.action}"
    try:
        result = matching_run_service.decide(db, run_id, body.action, body.reason, body.expected_version,
                                             _actor(http), settings.APPROVAL_FOUR_EYES)
    except matching_run_service.DecisionRefused as error:
        audit.record(db, action, "blocked", actor=who, resource_type="matching_run", resource_id=run_id)
        raise HTTPException(error.status, str(error)) from None
    audit.record(db, action, "success", actor=who, resource_type="matching_run", resource_id=run_id)
    return result


@router.get("/anomalies", summary="Anomalies des rapprochements non tranchés")
def anomalies(db: Session = Depends(get_db)):
    return {"items": matching_run_service.open_anomalies(db)}


def _principal(http: Request):
    principal = getattr(http.state, "principal", None)
    return None if principal is None or principal.auth_disabled else principal


def _guarded(compute):
    try:
        return compute()
    except HTTPException:
        raise
    except Exception:
        logger.error("Échec de la prévisualisation du rapprochement.")
        raise HTTPException(422, "Impossible de calculer le rapprochement.") from None


def _document_path(db: Session, document_id: int, expected: str):
    document = _get_document(db, document_id)
    if document.document_type != expected:
        raise HTTPException(422, f"Le document {document_id} n'est pas {LABELS[expected]}.")
    path = _file_path(document)
    if path.suffix.lower() != ".pdf":
        raise HTTPException(415, f"Le document {document_id} n'est pas un PDF à texte natif.")
    return path


def _sources(request: MatchingPreviewRequest, db: Session):
    invoice = (request.invoice_document_id,
               _document_path(db, request.invoice_document_id, DocumentType.INVOICE.value))
    orders = [(i, _document_path(db, i, DocumentType.PURCHASE_ORDER.value)) for i in request.order_ids]
    notes = [(i, _document_path(db, i, DocumentType.DELIVERY_NOTE.value)) for i in request.delivery_note_document_ids]
    db.rollback()  # lecture terminée : aucune transaction ouverte pendant les extractions
    return invoice, orders, notes


def _record(request: MatchingPreviewRequest, db: Session, http: Request, origin: str, require_delivery=False):
    invoice, orders, notes = _sources(request, db)
    # C1 : lignes A2 enregistrées si elles existent (instantané vérifié), sinon extraction A1 temporaire.
    inputs = _guarded(lambda: matching_source_service.collect(db, invoice, orders[0], notes, orders[1:],
                                                              _unselected(db, orders, notes)))
    try:
        run, result, created = matching_run_service.record(
            db, request.invoice_document_id, request.order_ids, request.delivery_note_document_ids,
            lambda: matching_source_service.evaluate(db, inputs, require_delivery=require_delivery),
            _actor(http), origin)
    except matching_run_service.DecisionRefused as error:
        raise HTTPException(error.status, str(error)) from None
    except Exception:
        logger.error("Échec de l'enregistrement du rapprochement.")
        raise HTTPException(422, "Impossible de calculer le rapprochement.") from None
    if created:
        audit.record(db, "matching.record", "success", actor=_principal(http), resource_type="matching_run",
                     resource_id=run.id, detail={"status": run.status, "origin": origin})
    return run, result, created


def _stored_path(filename: str):
    try:
        return _file_path(Document(filename=filename))
    except HTTPException:
        return None


def _unselected(db: Session, orders, notes) -> list[int]:
    if notes:
        return []
    found = matching_selection_service.deliveries_citing(db, [path for _, path in orders], _stored_path)
    db.rollback()
    return found


def _suggest(db: Session, invoice_id: int) -> dict:
    path = _document_path(db, invoice_id, DocumentType.INVOICE.value)
    selection = matching_selection_service.suggest(db, path, _stored_path)
    db.rollback()
    return selection
