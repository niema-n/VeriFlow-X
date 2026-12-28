"""Tableau de bord : agrégats de traitement, en lecture seule (documents:read)."""

import logging
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.db.database import get_db
from backend.app.schemas.document import DocumentType
from backend.app.services import dashboard_service, dashboard_summary
from backend.app.services import anomaly_center_service

router = APIRouter(prefix="/dashboard", tags=["Tableau de bord"])


def filters(date_from: date | None = None, date_to: date | None = None,
            supplier: str | None = Query(None, max_length=200), document_type: DocumentType | None = None,
            currency: str | None = Query(None, pattern=r"^[A-Z]{3}$"),
            status: Literal["pending", "approved", "rejected"] | None = None,
            source: Literal["native", "ocr", "mixed", "unknown"] | None = None,
            offset_minutes: int = Query(0, ge=-840, le=840)) -> dashboard_summary.Filters:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "La date de début dépasse la date de fin.")
    return dashboard_summary.Filters(
        date_from, date_to, supplier, None if document_type is None else document_type.value, currency, status,
        source, offset_minutes)


@router.get("/summary", summary="Indicateurs métier, anomalies, montants par devise et comparaison de périodes")
def summary(chosen: dashboard_summary.Filters = Depends(filters), db: Session = Depends(get_db)):
    try:
        anomaly_center_service.synchronise(db)
    except Exception:  # le tableau de bord reste disponible : compteurs de la dernière synchronisation réussie
        logging.getLogger(__name__).error("Synchronisation des anomalies impossible.")
    result = dashboard_summary.summary(db, chosen)
    # ANO.28 : les compteurs d'anomalies viennent du registre, comme ceux du centre des anomalies.
    scope = {name: getattr(chosen, name) for name in (
        "date_from", "date_to", "supplier", "document_type", "currency", "status", "source", "offset_minutes")}
    result["anomalies"] = anomaly_center_service.dashboard_block(db, scope)
    if result.get("previous"):
        before = {**scope, "date_from": result["previous"]["date_from"], "date_to": result["previous"]["date_to"]}
        result["previous"]["anomalies"] = anomaly_center_service.dashboard_block(db, before)["total"]
    return result


@router.get("/processing", summary="Traitements, durées, moteurs, complétude et événements récents")
def processing(chosen: dashboard_summary.Filters = Depends(filters), db: Session = Depends(get_db)):
    return dashboard_service.processing(
        db, date_from=chosen.date_from, date_to=chosen.date_to, supplier=chosen.supplier,
        document_type=chosen.document_type, offset_minutes=chosen.offset_minutes, currency=chosen.currency,
        status=chosen.status, source=chosen.source)
