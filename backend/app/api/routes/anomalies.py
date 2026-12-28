"""Centre des anomalies.

GET /anomalies            liste paginée, filtres, indicateurs (synchronise le registre si les sources ont changé)
GET /anomalies/assignees  utilisateurs pouvant traiter une anomalie
GET /anomalies/{id}       détail et historique
POST /anomalies/{id}/action et /anomalies/bulk : affectation, prise en charge, résolution, rejet, réouverture.
Aucune action ne modifie une valeur de document ni ne lève un contrôle d'approbation.
"""

import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.api.routes.invoices import require_local_corrections
from backend.app.db.database import get_db
from backend.app.security import audit, rbac
from backend.app.services import anomaly_center_service as center


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/anomalies", tags=["Anomalies"])
ACTIONS = "^(assign|start|resolve|reject|reopen|comment)$"


class ActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str = Field(pattern=ACTIONS)
    reason: str = Field(default="", max_length=2000)
    assignee: str | None = Field(default=None, max_length=64)
    expected_version: int = Field(ge=1)


class BulkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[int] = Field(min_length=1, max_length=center.MAX_BULK)
    action: str = Field(pattern="^(assign|start|resolve|reject)$")
    reason: str = Field(default="", max_length=2000)
    assignee: str | None = Field(default=None, max_length=64)


def _principal(request: Request):
    principal = getattr(request.state, "principal", None)
    return None if principal is None or principal.auth_disabled else principal


def _who(request: Request) -> dict:
    principal = _principal(request)
    return {"actor": getattr(principal, "username", None),
            "may_decide_sensitive": principal is None or rbac.allowed(principal.role, "anomalies:accept")}


def _sync(db: Session) -> None:
    try:
        center.synchronise(db)
    except Exception:
        logger.error("Synchronisation des anomalies impossible.")
        raise HTTPException(503, "Synchronisation des anomalies impossible pour le moment.") from None


@router.get("", summary="Anomalies : recherche, filtres, tri, pagination et indicateurs")
def list_anomalies(
    request: Request, db: Session = Depends(get_db), q: str = Query("", max_length=100),
    severity: str = Query("", pattern="^(|critical|high|medium|low|urgent)$"),
    kind: str = Query("", pattern="^(|duplicate|financial|field|matching|technical|unanalysed)$"),
    origin: str = Query("", pattern="^(|documents|ocr|finance|matching)$"),
    state: str = Query("active", pattern="^(active|all|open|in_progress|resolved|rejected)$"),
    qualification: str = Query("", pattern="^(|confirmed|suspicion|technical|insufficient|to_review)$"),
    assignee: str = Query("", max_length=64), sort: str = Query("severity", pattern="^(severity|recent|oldest|document)$"),
    page: int = Query(1, ge=1, le=100000), size: int = Query(20, ge=1, le=100),
    date_from: date | None = Query(None, alias="from"), date_to: date | None = Query(None, alias="to"),
    supplier: str | None = Query(None, max_length=200),
    document_type: str | None = Query(None, alias="type", pattern="^(invoice|purchase_order|delivery_note)$"),
    currency: str | None = Query(None, pattern="^[A-Z]{3}$"),
    status: str | None = Query(None, pattern="^(pending|approved|rejected)$"),
    source: str | None = Query(None, max_length=20), offset_minutes: int = Query(0, ge=-900, le=900),
):
    _sync(db)
    scope = {"date_from": date_from, "date_to": date_to, "supplier": supplier, "document_type": document_type,
             "currency": currency, "status": status, "source": source, "offset_minutes": offset_minutes}
    return center.search(db, q=q, severity=severity, category=kind, origin=origin, state=state,
                         qualification=qualification, assignee=assignee, sort=sort, page=page, size=size, scope=scope,
                         actor=_who(request)["actor"])


@router.get("/assignees", summary="Utilisateurs autorisés à traiter des anomalies")
def list_assignees(db: Session = Depends(get_db)):
    return {"items": center.assignees(db)}


@router.get("/{anomaly_id}", summary="Détail d'une anomalie et historique")
def get_anomaly(anomaly_id: int, db: Session = Depends(get_db)):
    _sync(db)
    found = center.detail(db, anomaly_id)
    if found is None:
        raise HTTPException(404, "Anomalie introuvable.")
    return found


def _audit(db, request, action, outcome, anomaly_id=None, **detail):
    audit.record(db, f"anomaly.{action}", outcome, actor=_principal(request), resource_type="anomaly",
                 resource_id=anomaly_id, detail=detail or None)


@router.post("/bulk", summary="Action groupée (affecter, prendre en charge, résoudre, rejeter)",
             dependencies=[Depends(require_local_corrections)])
def bulk(body: BulkRequest, request: Request, db: Session = Depends(get_db)):
    _sync(db)
    result = center.act_many(db, body.ids, body.action, reason=body.reason, assignee=body.assignee, **_who(request))
    _audit(db, request, body.action, "success" if result["done"] else "blocked", done=result["done"],
           refused=result["refused"])
    return result


@router.post("/{anomaly_id}/action", summary="Affecter, prendre en charge, résoudre, rejeter, rouvrir ou commenter",
             dependencies=[Depends(require_local_corrections)])
def action(anomaly_id: int, body: ActionRequest, request: Request, db: Session = Depends(get_db)):
    _sync(db)
    try:
        result = center.act(db, anomaly_id, body.action, reason=body.reason, assignee=body.assignee,
                            expected_version=body.expected_version, **_who(request))
    except center.Refused as error:
        _audit(db, request, body.action, "blocked", anomaly_id)
        raise HTTPException(error.status, str(error)) from None
    _audit(db, request, body.action, "success", anomaly_id)
    return result
