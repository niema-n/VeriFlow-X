"""Décision finale explicite, sans modification des données financières."""

from datetime import timezone
from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from backend.app.models.extraction_result import ExtractionResult
from backend.app.models.invoice import Invoice
from backend.app.models.invoice_correction import InvoiceCorrection
from backend.app.models.invoice_validation_event import InvoiceValidationEvent
from backend.app.schemas.invoice_correction import EDITABLE_FIELDS, serialize_correction_value
from backend.app.schemas.invoice_validation import InvoiceDecisionRequest, InvoiceDecisionResponse
from backend.app.services import anomaly_service
from backend.app.services.invoice_correction_service import (
    InvoiceNotFound, check_invoice_values, is_concurrency_error,
)


class InvoiceDecisionConflict(Exception):
    pass


class InvoiceApprovalBlocked(ValueError):
    pass


def _utc(value):
    # SQLite de test ne conserve pas le fuseau ; PostgreSQL utilise TIMESTAMPTZ.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def unresolved_extraction_warnings(db: Session, invoice: Invoice) -> list[str]:
    source = db.scalar(
        select(ExtractionResult).where(ExtractionResult.document_id == invoice.document_id,
                                       ExtractionResult.run_kind == "analysis")
        .order_by(ExtractionResult.created_at.desc(), ExtractionResult.id.desc()).limit(1)
    )
    if source is None:
        return []
    fields = source.extracted_fields or {}
    if not isinstance(fields, dict):
        return ["Métadonnées d'extraction invalides."]
    warnings = []
    for stored in (source.warnings, fields.get("warnings")):
        if stored is None:
            continue
        if not isinstance(stored, list) or any(not isinstance(item, str) for item in stored):
            return ["Avertissements d'extraction invalides."]
        warnings.extend(stored)
    warnings = list(dict.fromkeys(item for item in warnings if item.strip()))
    if not warnings:
        return ["L'extraction demande une revue sans détail des anomalies."] if fields.get("requires_review") else []

    corrections = db.scalars(
        select(InvoiceCorrection).where(InvoiceCorrection.invoice_id == invoice.id)
        .order_by(InvoiceCorrection.corrected_at, InvoiceCorrection.id)
    ).all()
    corrected = {}
    for correction in corrections:
        if _utc(correction.corrected_at) >= _utc(source.created_at):
            corrected[correction.field_name] = correction.new_value
    names = {"supplier": "supplier_name", "customer": "customer_name"}

    def field_resolved(name):
        name = names.get(name, name)
        return (
            name in EDITABLE_FIELDS and name in corrected
            and corrected[name] == serialize_correction_value(getattr(invoice, name))
        )

    # La revérification n'a lieu que si les trois montants sont en base : sinon l'incohérence lue reste ouverte.
    rechecked = None not in (invoice.subtotal_ht, invoice.vat_amount, invoice.total_ttc)
    unresolved = []
    for warning in warnings:
        # Ces deux classes d'anomalies sont liées à des champs identifiables.
        # Totaux complets : ils sont revérifiés avec Decimal par l'appelant, l'avertissement d'origine ne compte plus.
        if warning == "Incohérence : HT + TVA différent du TTC." and rechecked:
            continue
        if warning.startswith("Champs non détectés ou non fiables : "):
            missing = warning.removeprefix("Champs non détectés ou non fiables : ").rstrip(".")
            if missing and all(field_resolved(name.strip()) for name in missing.split(",")):
                continue
        if warning.startswith("Champ ambigu ou invalide : "):
            name = warning.removeprefix("Champ ambigu ou invalide : ").rstrip(".")
            if field_resolved(name):
                continue
        # Pas de mécanisme d'acquittement inventé pour les anomalies de lignes OCR
        # ou les avertissements inconnus : ils restent bloquants.
        unresolved.append(warning)
    return unresolved


def decide_invoice(
    db: Session, invoice_id: int, decision: Literal["approved", "rejected"],
    request: InvoiceDecisionRequest, actor: str | None = None, four_eyes: bool = False,
) -> InvoiceDecisionResponse:
    """Possède la transaction et exige une session sans transaction active."""
    if decision not in ("approved", "rejected"):
        raise ValueError("Décision non autorisée.")
    try:
        with db.begin():
            invoice = db.scalar(
                select(Invoice).where(Invoice.id == invoice_id)
                .with_for_update(nowait=True).execution_options(populate_existing=True)
            )
            if invoice is None:
                raise InvoiceNotFound("Facture introuvable.")
            if invoice.validation_status != "pending":
                raise InvoiceDecisionConflict("Une décision finale existe déjà pour cette facture.")
            if db.scalar(select(InvoiceValidationEvent.id).where(InvoiceValidationEvent.invoice_id == invoice_id).limit(1)) is not None:
                raise InvoiceDecisionConflict("Un événement de décision existe déjà pour cette facture.")

            before = {name: getattr(invoice, name) for name in EDITABLE_FIELDS}
            if decision == "approved":
                checks = check_invoice_values(before)
                if invoice.requires_review or checks.warnings or checks.amounts_consistent is not True:
                    raise InvoiceApprovalBlocked("Approbation impossible : revue requise, champs invalides/manquants ou montants incohérents.")
                accepted = {row.message for row in anomaly_service.in_force(db, invoice)}
                if [w for w in unresolved_extraction_warnings(db, invoice) if w not in accepted]:
                    raise InvoiceApprovalBlocked("Approbation impossible : anomalies d'extraction non résolues.")
                if actor and four_eyes and db.scalar(select(InvoiceCorrection.id).where(
                        InvoiceCorrection.invoice_id == invoice_id, InvoiceCorrection.corrected_by == actor).limit(1)) is not None:
                    raise InvoiceApprovalBlocked("Séparation des tâches : l'auteur d'une correction ne peut pas approuver la même facture.")

            statement = (
                update(Invoice)
                .where(Invoice.id == invoice_id, Invoice.validation_status == "pending")
                .where(Invoice.requires_review == invoice.requires_review)
                .where(*(getattr(Invoice, name).is_not_distinct_from(value) for name, value in before.items()))
                .values(validation_status=decision)
                .execution_options(synchronize_session=False)
            )
            if db.execute(statement).rowcount != 1:
                raise InvoiceDecisionConflict("Modification concurrente détectée. Rechargez la facture.")
            event = InvoiceValidationEvent(
                invoice_id=invoice_id, previous_status="pending", new_status=decision,
                decision_reason=request.decision_reason, decided_by=actor,
            )
            db.add(event)
            db.flush()
            response = InvoiceDecisionResponse(
                invoice_id=invoice_id, event_id=event.id, previous_status=event.previous_status,
                validation_status=event.new_status, decision_reason=event.decision_reason,
                decided_at=event.decided_at, decided_by=event.decided_by,
                requires_review=invoice.requires_review,
            )
            db.expire(invoice)
        return response
    except DBAPIError as error:
        if is_concurrency_error(error):
            raise InvoiceDecisionConflict("Facture en cours de modification. Réessayez après rechargement.") from None
        raise
