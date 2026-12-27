"""Enregistrement et statistiques des rapprochements. Seul un résultat CALCULÉ PAR LE SERVEUR est enregistré.

Statistiques : le dernier enregistrement de chaque facture (relancer un rapprochement ne la compte pas deux fois).
"""

from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.matching_run import MatchingRun


def record(db: Session, invoice_id: int, order_id: int, delivery_ids: list[int], result: dict,
           actor: str | None) -> MatchingRun:
    lines = result.get("lines") or []
    run = MatchingRun(
        invoice_document_id=invoice_id, purchase_order_document_id=order_id,
        delivery_note_document_ids=list(delivery_ids), status=result["status"],
        lines_total=len(lines), lines_matched=sum(line["status"] == "matched" for line in lines),
        lines_discrepancy=sum(line["status"] == "discrepancy" for line in lines),
        requires_review=bool(result["requires_review"]),
        anomaly_codes=sorted({item["code"] for item in result.get("anomalies") or []}), actor=actor)
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def statistics(db: Session, invoice_document_ids) -> dict:
    """Référence Python (SQLite) ; même forme que l'agrégat PostgreSQL de `dashboard_sql`."""
    ids = set(invoice_document_ids)
    latest = select(func.max(MatchingRun.id)).group_by(MatchingRun.invoice_document_id)
    runs = [run for run in db.scalars(select(MatchingRun).where(MatchingRun.id.in_(latest)))
            if run.invoice_document_id in ids]
    return shape(Counter(run.status for run in runs), sum(run.lines_total for run in runs),
                 sum(run.lines_matched for run in runs), sum(run.lines_discrepancy for run in runs))


def shape(statuses, total: int, matched: int, discrepancy: int) -> dict:
    return {"invoices": sum(statuses.values()),
            "by_status": [{"name": name, "value": value}
                          for name, value in sorted(statuses.items(), key=lambda item: (-item[1], item[0]))],
            "lines": {"total": total, "matched": matched, "discrepancy": discrepancy,
                      "to_review": total - matched - discrepancy}}
