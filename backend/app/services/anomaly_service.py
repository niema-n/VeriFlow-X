"""DOC.FIX.04 — cycle de vie des anomalies : active, acceptée (motivée, tracée) ou résolue par une correction.

Une acceptation ne modifie aucune valeur et ne contourne aucun contrôle : les champs obligatoires, la cohérence
HT + TVA = TTC et la revue requise bloquent toujours l'approbation. Elle cesse de valoir après une nouvelle analyse
ou une correction d'un montant ou de la devise postérieure à l'acceptation ; l'enregistrement reste consultable.
"""

from datetime import timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import AnomalyAcceptance, ExtractionResult, Invoice, InvoiceCorrection

FINANCIAL_FIELDS = ("subtotal_ht", "vat_amount", "total_ttc", "currency")


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def in_force(db: Session, invoice: Invoice) -> list[AnomalyAcceptance]:
    rows = db.scalars(select(AnomalyAcceptance).where(AnomalyAcceptance.invoice_id == invoice.id)
                      .order_by(AnomalyAcceptance.id)).all()
    if not rows:
        return []
    latest = db.scalar(select(ExtractionResult.id).where(ExtractionResult.document_id == invoice.document_id,
                                                         ExtractionResult.run_kind == "analysis")
                       .order_by(ExtractionResult.id.desc()).limit(1))
    changes = [_utc(c) for c in db.scalars(select(InvoiceCorrection.corrected_at).where(
        InvoiceCorrection.invoice_id == invoice.id, InvoiceCorrection.field_name.in_(FINANCIAL_FIELDS)))]
    return [row for row in rows
            if row.extraction_id == latest and not any(change > _utc(row.accepted_at) for change in changes)]


class AcceptanceRefused(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def accept(db: Session, invoice_id: int, message: str, reason: str, actor: str | None, four_eyes: bool) -> dict:
    """Idempotent : accepter deux fois la même anomalie n'ajoute rien."""
    from backend.app.services.export_service import _open_anomalies  # évite un import circulaire

    with db.begin():
        invoice = db.scalar(select(Invoice).where(Invoice.id == invoice_id).with_for_update())
        if invoice is None:
            raise AcceptanceRefused(404, "Facture introuvable.")
        if invoice.validation_status != "pending":
            raise AcceptanceRefused(409, "La facture est déjà décidée : ses anomalies sont figées.")
        if actor and four_eyes and db.scalar(select(InvoiceCorrection.id).where(
                InvoiceCorrection.invoice_id == invoice_id, InvoiceCorrection.corrected_by == actor).limit(1)):
            raise AcceptanceRefused(403, "Séparation des tâches : l'auteur d'une correction n'accepte pas ses anomalies.")
        existing = next((row for row in in_force(db, invoice) if row.message == message), None)
        if existing is None:
            extraction = db.scalar(select(ExtractionResult).where(
                ExtractionResult.document_id == invoice.document_id, ExtractionResult.run_kind == "analysis")
                .order_by(ExtractionResult.id.desc()).limit(1))
            corrected = db.scalar(select(InvoiceCorrection.id).where(
                InvoiceCorrection.invoice_id == invoice_id).limit(1)) is not None
            if extraction is None or message not in _open_anomalies(db, invoice, extraction, corrected):
                raise AcceptanceRefused(409, "Cette anomalie n'est pas active sur la facture. Rechargez la page.")
            previous = db.scalar(select(AnomalyAcceptance).where(
                AnomalyAcceptance.invoice_id == invoice_id, AnomalyAcceptance.extraction_id == extraction.id,
                AnomalyAcceptance.message == message))
            if previous is not None:  # acceptation devenue caduque : la justification est renouvelée
                db.delete(previous)
                db.flush()
            existing = AnomalyAcceptance(invoice_id=invoice_id, extraction_id=extraction.id, message=message,
                                         reason=reason, accepted_by=actor)
            db.add(existing)
            db.flush()
        result = {"invoice_id": invoice_id, "message": existing.message, "reason": existing.reason,
                  "accepted_by": existing.accepted_by}
    return result
