"""Consultation du journal d'audit (administrateur et auditeur) : lecture seule, jamais de secret."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.database import get_db
from backend.app.models.auth import AuditEvent
from backend.app.security import audit

router = APIRouter(prefix="/audit", tags=["Audit"])


@router.get("/events", summary="Lister les événements d'audit (les plus récents d'abord)")
def events(db: Session = Depends(get_db), limit: Annotated[int, Query(ge=1, le=200)] = 50,
           before_id: Annotated[int | None, Query(ge=1)] = None, action: Annotated[str | None, Query(max_length=64)] = None,
           actor: Annotated[str | None, Query(max_length=64)] = None, outcome: Annotated[str | None, Query(max_length=16)] = None):
    query = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
    if before_id:
        query = query.where(AuditEvent.id < before_id)
    if action:
        query = query.where(AuditEvent.action == action)
    if actor:
        query = query.where(AuditEvent.actor_username == actor.lower())
    if outcome:
        query = query.where(AuditEvent.outcome == outcome)
    rows = db.scalars(query).all()
    return {"items": [{"id": e.id, "occurred_at": e.occurred_at, "correlation_id": e.correlation_id, "actor": e.actor_username,
                       "role": e.actor_role, "action": e.action, "resource_type": e.resource_type, "resource_id": e.resource_id,
                       "outcome": e.outcome, "detail": e.detail, "client_ip": e.client_ip} for e in rows],
            "next_before_id": rows[-1].id if len(rows) == limit else None}


@router.get("/verify", summary="Vérifier l'intégrité de la chaîne de hachage")
def verify(db: Session = Depends(get_db)):
    return audit.verify_chain(db)
