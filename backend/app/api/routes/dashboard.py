"""Tableau de bord : agrégats de traitement, en lecture seule (documents:read)."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.db.database import get_db
from backend.app.schemas.document import DocumentType
from backend.app.services import dashboard_service

router = APIRouter(prefix="/dashboard", tags=["Tableau de bord"])


@router.get("/processing", summary="Traitements, durées, moteurs, complétude et événements récents")
def processing(date_from: date | None = None, date_to: date | None = None,
               supplier: str | None = Query(None, max_length=200), document_type: DocumentType | None = None,
               offset_minutes: int = Query(0, ge=-840, le=840), db: Session = Depends(get_db)):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "La date de début dépasse la date de fin.")
    return dashboard_service.processing(
        db, date_from=date_from, date_to=date_to, supplier=supplier,
        document_type=None if document_type is None else document_type.value, offset_minutes=offset_minutes)
