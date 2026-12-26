"""P7.B2.2 — revue des lignes : lecture (documents:read), correction (invoices:correct), validation (invoices:decide)."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.api.routes import documents
from backend.app.db.database import get_db
from backend.app.schemas.document import DocumentType
from backend.app.services import line_review_service as reviews

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["Revue des lignes"])


class Versioned(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)


class Reasoned(Versioned):
    reason: str = Field(min_length=3, max_length=500)


class Correction(Reasoned):
    changes: dict[str, str | bool | None] = Field(min_length=1, max_length=8)


class NewLine(Reasoned):
    values: dict[str, str | None] = Field(min_length=1, max_length=8)


def _actor(request: Request):
    principal = getattr(request.state, "principal", None)
    return None if principal is None or principal.auth_disabled else principal.username


def _invoice(db: Session, document_id: int):
    document = documents._get_document(db, document_id)
    if document.document_type != DocumentType.INVOICE.value:
        raise HTTPException(422, "Cette opération est réservée aux factures.")
    return document


def _run(db: Session, document_id: int, action, *args):
    try:
        action(db, document_id, *args)
    except reviews.ReviewError as error:
        db.rollback()
        raise HTTPException(error.status, str(error)) from None
    return reviews.view(db, document_id)


@router.get("/{document_id}/line-review", summary="Consulter la revue des lignes et ses contrôles")
def read_review(document_id: int, db: Session = Depends(get_db)):
    documents._get_document(db, document_id)
    return reviews.view(db, document_id)


@router.post("/{document_id}/line-review", summary="Ouvrir la revue des lignes (instantané de la lecture)")
def open_review(document_id: int, request: Request, db: Session = Depends(get_db)):
    document = _invoice(db, document_id)
    path = documents._file_path(document)
    try:
        reviews.open_review(db, document_id, path, documents.UPLOAD_DIR / ".analyse", _actor(request))
    except Exception:
        db.rollback()
        logger.exception("Ouverture de la revue des lignes impossible pour le document %s", document_id)
        raise HTTPException(422, "Impossible de lire les lignes de ce document.") from None
    return reviews.view(db, document_id)


@router.patch("/{document_id}/line-review/lines/{line_number}", summary="Corriger les cellules d'une ligne")
def correct_line(document_id: int, line_number: int, body: Correction, request: Request, db: Session = Depends(get_db)):
    _invoice(db, document_id)
    return _run(db, document_id, reviews.correct_line, line_number, body.changes, body.reason, body.expected_version,
                _actor(request))


@router.post("/{document_id}/line-review/lines", summary="Ajouter une ligne manquée par la lecture")
def add_line(document_id: int, body: NewLine, request: Request, db: Session = Depends(get_db)):
    _invoice(db, document_id)
    return _run(db, document_id, reviews.add_line, body.values, body.reason, body.expected_version, _actor(request))


@router.post("/{document_id}/line-review/validate", summary="Valider les lignes (séparation des tâches)")
def validate_review(document_id: int, body: Versioned, request: Request, db: Session = Depends(get_db)):
    _invoice(db, document_id)
    principal = getattr(request.state, "principal", None)
    four_eyes = principal is not None and not principal.auth_disabled
    return _run(db, document_id, reviews.validate, body.expected_version, _actor(request), four_eyes)


@router.post("/{document_id}/line-review/reopen", summary="Rouvrir des lignes validées")
def reopen_review(document_id: int, body: Reasoned, request: Request, db: Session = Depends(get_db)):
    _invoice(db, document_id)
    return _run(db, document_id, reviews.reopen, body.reason, body.expected_version, _actor(request))
