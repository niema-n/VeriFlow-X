"""Rapprochements enregistrés : écriture idempotente, historique, décisions humaines et statistiques.

Seul un résultat CALCULÉ PAR LE SERVEUR est enregistré. Une approbation de rapprochement n'est pas une
approbation de facture ni un paiement : financial_approval reste toujours faux.
Statistiques : le dernier enregistrement de chaque facture, hors rapprochements annulés.
"""

import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.app.models.document import Document
from backend.app.models.matching_run import MatchingRun
from backend.app.services import matching_history


MIN_REASON = 10
ACTIONS = {"approve": "approved", "reject": "rejected", "cancel": "cancelled"}
SORTS = {"recent": (MatchingRun.id.desc(),), "oldest": (MatchingRun.id,),
         "score": (MatchingRun.score, MatchingRun.id.desc()), "supplier": (MatchingRun.supplier, MatchingRun.id.desc()),
         "status": (MatchingRun.status, MatchingRun.id.desc())}


class DecisionRefused(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def fingerprint(selection: dict, result: dict) -> str:
    content = {"selection": selection, "result": {k: v for k, v in result.items() if k not in ("persisted", "run_id")}}
    return hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def lock_orders(db: Session, order_ids) -> None:
    """Sérialise les enregistrements et décisions portant sur une même commande (sans effet sous SQLite)."""
    db.execute(select(Document.id).where(Document.id.in_(sorted(order_ids))).order_by(Document.id)
               .with_for_update()).all()


def latest_of(db: Session, invoice_id: int) -> MatchingRun | None:
    return db.scalar(select(MatchingRun).where(MatchingRun.invoice_document_id == invoice_id)
                     .order_by(MatchingRun.id.desc()).limit(1))


def record(db: Session, invoice_id: int, order_ids: list[int], delivery_ids: list[int], evaluate,
           actor: str | None, origin: str = "manual") -> tuple[MatchingRun, dict, bool]:
    """evaluate() est appelé sous verrou de la commande : l'historique pris en compte est celui de l'écriture.
    Renvoie (enregistrement, résultat, créé). Même dossier et même résultat : rien n'est ajouté."""
    selection = {"invoice": invoice_id, "orders": sorted(order_ids), "deliveries": sorted(delivery_ids)}
    try:
        lock_orders(db, order_ids)
        result = evaluate()
        digest = fingerprint(selection, result)
        previous = latest_of(db, invoice_id)
        if previous is not None and previous.fingerprint == digest and previous.decision != "cancelled":
            db.commit()
            return previous, result, False
        if previous is not None and previous.decision == "approved":
            raise DecisionRefused(409, "Cette facture a un rapprochement validé : annulez-le avant d'en "
                                       "enregistrer un autre.")
        lines = result.get("lines") or []
        run = MatchingRun(
            invoice_document_id=invoice_id, purchase_order_document_id=order_ids[0],
            delivery_note_document_ids=list(delivery_ids), status=result["status"],
            lines_total=len(lines), lines_matched=sum(line["status"] == "matched" for line in lines),
            lines_discrepancy=sum(line["status"] == "discrepancy" for line in lines),
            requires_review=bool(result["requires_review"]),
            anomaly_codes=sorted({item["code"] for item in result.get("anomalies") or []}), actor=actor,
            mode=result.get("mode"), score=result.get("score"), supplier=(result.get("supplier") or "")[:200] or None,
            invoice_number=(result.get("invoice_number") or "")[:100] or None, currency=result.get("currency"),
            origin=origin, fingerprint=digest, result={**result, "persisted": True},
            allocations=result.get("allocations") or [], purchase_order_document_ids=list(order_ids), events=[],
            row_version=1)
        db.add(run)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(run)
    return run, result, True


def summary_view(run: MatchingRun, latest: bool) -> dict:
    return {"run_id": run.id, "invoice_document_id": run.invoice_document_id,
            "purchase_order_document_ids": run.purchase_order_document_ids or [run.purchase_order_document_id],
            "delivery_note_document_ids": run.delivery_note_document_ids, "status": run.status, "mode": run.mode,
            "score": run.score, "supplier": run.supplier, "invoice_number": run.invoice_number,
            "currency": run.currency, "lines_total": run.lines_total, "lines_matched": run.lines_matched,
            "lines_discrepancy": run.lines_discrepancy, "anomaly_codes": run.anomaly_codes, "origin": run.origin,
            "actor": run.actor, "created_at": run.created_at.isoformat() if run.created_at else None,
            "decision": run.decision, "decision_reason": run.decision_reason, "decided_by": run.decided_by,
            "decided_at": run.decided_at.isoformat() if run.decided_at else None, "version": run.row_version or 1,
            "latest": latest}


def _latest_ids():
    return select(func.max(MatchingRun.id)).group_by(MatchingRun.invoice_document_id)


def search(db: Session, *, q: str = "", status: str = "", decision: str = "", sort: str = "recent",
           page: int = 1, size: int = 20, history: bool = False) -> dict:
    query = select(MatchingRun)
    if not history:
        query = query.where(MatchingRun.id.in_(_latest_ids()))
    if status:
        query = query.where(MatchingRun.status == status)
    if decision == "pending":
        query = query.where(MatchingRun.decision.is_(None))
    elif decision:
        query = query.where(MatchingRun.decision == decision)
    q = q.strip().lstrip("#")
    if q:
        pattern = "%" + q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        matches = [func.lower(MatchingRun.supplier).like(pattern, escape="\\"),
                   func.lower(MatchingRun.invoice_number).like(pattern, escape="\\")]
        if q.isdigit() and len(q) < 10:
            matches.append(MatchingRun.invoice_document_id == int(q))
        query = query.where(or_(*matches))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(*SORTS[sort]).offset((page - 1) * size).limit(size)).all()
    latest = set(db.scalars(_latest_ids()))
    return {"items": [summary_view(run, run.id in latest) for run in rows], "total": total, "page": page, "size": size}


def get(db: Session, run_id: int) -> dict | None:
    run = db.get(MatchingRun, run_id)
    if run is None:
        return None
    newest = latest_of(db, run.invoice_document_id)
    history = db.scalars(select(MatchingRun).where(MatchingRun.invoice_document_id == run.invoice_document_id)
                         .order_by(MatchingRun.id.desc()).limit(50)).all()
    return {**summary_view(run, newest.id == run.id), "result": run.result, "events": run.events or [],
            "history": [summary_view(item, item.id == newest.id) for item in history]}


def decide(db: Session, run_id: int, action: str, reason: str, expected_version: int, actor: str | None,
           four_eyes: bool) -> dict:
    """Validation, rejet ou annulation par une personne. Justification obligatoire pour toute dérogation."""
    reason = (reason or "").strip()
    try:
        run = db.scalar(select(MatchingRun).where(MatchingRun.id == run_id).with_for_update()
                        .execution_options(populate_existing=True))
        if run is None:
            raise DecisionRefused(404, "Rapprochement introuvable.")
        lock_orders(db, run.purchase_order_document_ids or [run.purchase_order_document_id])
        if (run.row_version or 1) != expected_version:
            raise DecisionRefused(409, "Ce rapprochement a changé : rechargez la page.")
        if latest_of(db, run.invoice_document_id).id != run.id:
            raise DecisionRefused(409, "Un rapprochement plus récent existe pour cette facture.")
        if run.decision == "cancelled" or (run.decision is not None and action != "cancel"):
            raise DecisionRefused(409, "Ce rapprochement est déjà décidé.")
        derogation = run.status != "consistent"
        if (action != "approve" or derogation) and len(reason) < MIN_REASON:
            raise DecisionRefused(422, f"Justification obligatoire ({MIN_REASON} caractères au moins).")
        if action == "approve":
            if run.result is None:
                raise DecisionRefused(409, "Enregistrement ancien sans détail : relancez le rapprochement.")
            if run.status in ("blocked", "not_matchable"):
                raise DecisionRefused(409, "Un rapprochement bloqué ou impossible ne peut pas être validé.")
            if derogation and four_eyes and actor and actor == run.actor:
                raise DecisionRefused(403, "Séparation des tâches : une dérogation est validée par une autre "
                                           "personne que son auteur.")
            orders = run.purchase_order_document_ids or [run.purchase_order_document_id]
            consumed = matching_history.consumption(db, orders, run.invoice_document_id)
            seen = {(h["purchase_order_document_id"], h["article_key"]): Decimal(h["quantity"])
                    for h in run.result.get("history", [])}
            if consumed != seen:
                raise DecisionRefused(409, "Les quantités déjà facturées sur cette commande ont changé : "
                                           "relancez le rapprochement.")
        now = datetime.now(timezone.utc)
        run.decision, run.decided_by, run.decided_at = ACTIONS[action], actor, now
        run.decision_reason = reason or None
        run.events = [*(run.events or []), {"action": ACTIONS[action], "actor": actor, "reason": reason or None,
                                            "at": now.isoformat(), "derogation": derogation and action == "approve"}]
        run.row_version = (run.row_version or 1) + 1
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(run)
    return summary_view(run, True)


def open_anomalies(db: Session, limit: int = 2000) -> list[dict]:
    """SM.31 : anomalies du dernier rapprochement de chaque facture, tant qu'une personne ne l'a pas tranché."""
    runs = db.scalars(select(MatchingRun).where(MatchingRun.id.in_(_latest_ids()), MatchingRun.decision.is_(None))
                      .order_by(MatchingRun.id.desc()).limit(limit))
    return [{"run_id": run.id, "document_id": run.invoice_document_id, "code": item["code"], "kind": item["kind"],
             "message": item["message"], "invoice_line": item.get("invoice_line"), "supplier": run.supplier}
            for run in runs for item in (run.result or {}).get("anomalies", [])]


def statistics(db: Session, invoice_document_ids) -> dict:
    """Référence Python (SQLite) ; même forme que l'agrégat PostgreSQL de `dashboard_sql`."""
    ids = set(invoice_document_ids)
    columns = select(MatchingRun.invoice_document_id, MatchingRun.decision, MatchingRun.status,
                     MatchingRun.lines_total, MatchingRun.lines_matched, MatchingRun.lines_discrepancy)
    runs = [run for run in db.execute(columns.where(MatchingRun.id.in_(_latest_ids())))
            if run.invoice_document_id in ids and run.decision != "cancelled"]
    return shape(Counter(run.status for run in runs), sum(run.lines_total for run in runs),
                 sum(run.lines_matched for run in runs), sum(run.lines_discrepancy for run in runs))


def shape(statuses, total: int, matched: int, discrepancy: int) -> dict:
    return {"invoices": sum(statuses.values()),
            "by_status": [{"name": name, "value": value}
                          for name, value in sorted(statuses.items(), key=lambda item: (-item[1], item[0]))],
            "lines": {"total": total, "matched": matched, "discrepancy": discrepancy,
                      "to_review": total - matched - discrepancy}}
