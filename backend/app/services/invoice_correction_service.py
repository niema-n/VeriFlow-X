"""Correction et journal atomiques ; aucune réécriture des extractions OCR."""

from decimal import Decimal, localcontext

from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from backend.app.models.document import Document
from backend.app.core import money
from backend.app.models.extraction_result import ExtractionResult
from backend.app.models.invoice import Invoice
from backend.app.models.invoice_correction import InvoiceCorrection
from backend.app.services.field_verification_service import is_plausible_date
from backend.app.services.supplier_state import is_placeholder
from backend.app.schemas.invoice_correction import (
    AMOUNT_FIELDS,
    EDITABLE_FIELDS,
    FinancialChecks,
    InvoiceCorrectionRecord,
    InvoiceCorrectionRequest,
    InvoiceCorrectionResponse,
    parse_correction_value,
    serialize_correction_value,
)


class InvoiceNotFound(Exception):
    pass


class InvoiceCorrectionConflict(Exception):
    pass


def is_concurrency_error(error: DBAPIError) -> bool:
    sqlstate = getattr(error.orig, "sqlstate", None) or getattr(error.orig, "pgcode", None)
    return sqlstate in {"55P03", "40001", "40P01"} or getattr(error.orig, "sqlite_errorcode", None) in {5, 6, 517}


def check_invoice_values(values: dict) -> FinancialChecks:
    missing = [field for field in EDITABLE_FIELDS
               if values[field] is None or values[field] == "" or is_placeholder(values[field])]
    invalid = []
    normalized = {}
    for field in EDITABLE_FIELDS:
        if field in missing:
            continue
        try:
            value = values[field]
            # Ne jamais arrondir une anomalie existante pour la masquer.
            if isinstance(value, Decimal):
                raw = str(value)
            else:
                raw = serialize_correction_value(value)
            normalized[field] = parse_correction_value(field, raw)
        except (ValueError, TypeError):
            invalid.append(field)
    currency = normalized.get("currency")
    # Un montant plus précis que sa devise n'est pas arrondi : il est signalé et bloque l'approbation.
    invalid += [field for field in AMOUNT_FIELDS
                if currency and normalized.get(field) is not None and not money.fits(normalized[field], currency)]
    consistent = None
    delta = None
    if all(field not in missing + invalid for field in AMOUNT_FIELDS):
        with localcontext() as context:
            context.prec = 40
            delta = normalized["subtotal_ht"] + normalized["vat_amount"] - normalized["total_ttc"]
        consistent = delta == Decimal("0.00")
    warnings = []
    invoice_date = normalized.get("invoice_date")
    if invoice_date is not None and not is_plausible_date(invoice_date):
        warnings.append("Date de facture invraisemblable : à vérifier avec le document.")
    if missing:
        warnings.append("Champs requis manquants : " + ", ".join(missing) + ".")
    if invalid:
        warnings.append("Champs invalides : " + ", ".join(invalid) + ".")
    if consistent is False:
        warnings.append("Incohérence : HT + TVA différent du TTC.")
    return FinancialChecks(
        missing_fields=missing, invalid_fields=invalid,
        amounts_consistent=consistent, totals_delta=delta, warnings=warnings,
    )


class InvoiceCorrectionInvalid(ValueError):
    """Valeur refusée au regard de la facture (422) : aucune écriture."""


def _require_precision(field: str, value, currency) -> None:
    """Saisie refusée, sans arrondi, si la devise de la facture n'admet pas autant de décimales."""
    if field in AMOUNT_FIELDS and value is not None and money.is_currency(currency) and not money.fits(value, currency):
        raise InvoiceCorrectionInvalid(
            f"{currency} admet {money.minor_units(currency)} décimale(s) : la saisie n'est pas arrondie, corrigez-la.")


def correct_invoice(
    db: Session, invoice_id: int, correction: InvoiceCorrectionRequest, actor: str | None = None,
    record_unchanged: bool = False,
) -> InvoiceCorrectionResponse:
    """Possède la transaction ; appeler avec une session dédiée sans transaction active."""
    try:
        with db.begin():
            invoice = db.scalar(
                select(Invoice).where(Invoice.id == invoice_id)
                .with_for_update(nowait=True)
                .execution_options(populate_existing=True)
            )
            if invoice is None:
                raise InvoiceNotFound("Facture introuvable.")
            if invoice.validation_status != "pending":
                raise InvoiceCorrectionConflict("Seules les factures au statut pending peuvent être corrigées.")

            field = correction.field_name
            old_value = getattr(invoice, field)
            new_value = parse_correction_value(field, correction.new_value)
            _require_precision(field, new_value, invoice.currency)
            if "expected_value" in correction.model_fields_set:
                expected = parse_correction_value(field, correction.expected_value)
                if old_value != expected:
                    raise InvoiceCorrectionConflict("La valeur a changé. Rechargez la facture avant de corriger.")

            before = {name: getattr(invoice, name) for name in EDITABLE_FIELDS}
            after = {**before, field: new_value}
            checks = check_invoice_values(after)
            changed = old_value != new_value
            history_response = None
            requires_review = invoice.requires_review
            if record_unchanged and not changed:  # décision explicite « la valeur est la bonne » : historisée
                history = InvoiceCorrection(invoice_id=invoice.id, field_name=field,
                                            old_value=serialize_correction_value(old_value),
                                            new_value=serialize_correction_value(new_value),
                                            reason=correction.reason, corrected_by=actor)
                db.add(history)
                db.flush()
                history_response = InvoiceCorrectionRecord.model_validate(history)
            if changed:
                requires_review = bool(checks.warnings)
                # Comparaison atomique supplémentaire : ne jamais écraser une
                # valeur ou un statut modifié depuis la lecture, même sans FOR UPDATE.
                statement = (
                    update(Invoice)
                    .where(Invoice.id == invoice_id, Invoice.validation_status == "pending")
                    .where(Invoice.requires_review == invoice.requires_review)
                    .where(*(getattr(Invoice, name).is_not_distinct_from(value) for name, value in before.items()))
                    .values({field: new_value, "requires_review": requires_review})
                    .execution_options(synchronize_session=False)
                )
                if db.execute(statement).rowcount != 1:
                    raise InvoiceCorrectionConflict("Modification concurrente détectée. Rechargez la facture.")
                history = InvoiceCorrection(
                    invoice_id=invoice.id, field_name=field,
                    old_value=serialize_correction_value(old_value),
                    new_value=serialize_correction_value(new_value),
                    reason=correction.reason,
                    corrected_by=actor,  # identité authentifiée (P5), None en mode développement local
                )
                db.add(history)
                db.flush()
                history_response = InvoiceCorrectionRecord.model_validate(history)
                # Évite qu'un appelant ne conserve un objet ORM devenu obsolète.
                db.expire(invoice)
            response = InvoiceCorrectionResponse(
                invoice_id=invoice_id, changed=changed, correction=history_response,
                checks=checks, validation_status="pending", requires_review=requires_review,
            )
        # Réponse déjà matérialisée : aucune requête après le commit.
        return response
    except DBAPIError as error:
        if is_concurrency_error(error):
            raise InvoiceCorrectionConflict("Facture en cours de modification. Réessayez après rechargement.") from None
        raise


def resolve_supplier(db: Session, invoice_id: int, choice: str, value: str | None, reason: str,
                     actor: str | None = None) -> InvoiceCorrectionResponse:
    """Trancher entre le fournisseur saisi à l'import et le fournisseur lu : la facture garde la valeur choisie."""
    with db.begin():
        invoice = db.get(Invoice, invoice_id)
        if invoice is None:
            raise InvoiceNotFound("Facture introuvable.")
        entered = db.get(Document, invoice.document_id).supplier
        extraction = db.scalar(select(ExtractionResult).where(ExtractionResult.document_id == invoice.document_id,
                                                              ExtractionResult.run_kind == "analysis")
                               .order_by(ExtractionResult.id.desc()).limit(1))
        fields = (extraction.extracted_fields if extraction else None) or {}
        report = (fields.get("verification") or {}).get("fields") or {}
        read = (report.get("supplier") or {}).get("extracted") or fields.get("supplier")
        current = invoice.supplier_name
    chosen = {"entered": entered, "read": read, "retained": current, "other": value}[choice]
    if not chosen or not chosen.strip():
        raise InvoiceCorrectionConflict("Aucune valeur disponible pour ce choix.")
    request = InvoiceCorrectionRequest(field_name="supplier_name", new_value=chosen, reason=reason,
                                       expected_value=current)
    return correct_invoice(db, invoice_id, request, actor=actor, record_unchanged=True)


def correct_invoice_fields(db: Session, invoice_id: int, corrections: list[InvoiceCorrectionRequest],
                           actor: str | None = None) -> dict:
    """Plusieurs champs en UNE transaction : tout est écrit et historisé, ou rien. Mêmes règles que la correction simple."""
    try:
        with db.begin():
            invoice = db.scalar(select(Invoice).where(Invoice.id == invoice_id).with_for_update(nowait=True)
                                .execution_options(populate_existing=True))
            if invoice is None:
                raise InvoiceNotFound("Facture introuvable.")
            if invoice.validation_status != "pending":
                raise InvoiceCorrectionConflict("Seules les factures au statut pending peuvent être corrigées.")
            before = {name: getattr(invoice, name) for name in EDITABLE_FIELDS}
            after, changed = dict(before), []
            for item in corrections:
                field = item.field_name
                new_value = parse_correction_value(field, item.new_value)
                if "expected_value" in item.model_fields_set \
                        and before[field] != parse_correction_value(field, item.expected_value):
                    raise InvoiceCorrectionConflict("Une valeur a changé. Rechargez la facture avant de corriger.")
                if new_value != before[field]:
                    after[field] = new_value
                    changed.append((item, before[field], new_value))
            for item, _, new_value in changed:
                _require_precision(item.field_name, new_value, after["currency"])
            checks = check_invoice_values(after)
            requires_review = invoice.requires_review
            if changed:
                requires_review = bool(checks.warnings)
                statement = (
                    update(Invoice)
                    .where(Invoice.id == invoice_id, Invoice.validation_status == "pending")
                    .where(*(getattr(Invoice, name).is_not_distinct_from(value) for name, value in before.items()))
                    .values({**{item.field_name: new for item, _, new in changed}, "requires_review": requires_review})
                    .execution_options(synchronize_session=False)
                )
                if db.execute(statement).rowcount != 1:
                    raise InvoiceCorrectionConflict("Modification concurrente détectée. Rechargez la facture.")
                db.add_all([InvoiceCorrection(
                    invoice_id=invoice_id, field_name=item.field_name, old_value=serialize_correction_value(old),
                    new_value=serialize_correction_value(new), reason=item.reason, corrected_by=actor)
                    for item, old, new in changed])
                db.flush()
                db.expire(invoice)
            result = {"invoice_id": invoice_id, "changed": [item.field_name for item, _, _ in changed],
                      "checks": checks.model_dump(mode="json"), "validation_status": "pending",
                      "requires_review": requires_review}
        return result
    except DBAPIError as error:
        if is_concurrency_error(error):
            raise InvoiceCorrectionConflict("Facture en cours de modification. Réessayez après rechargement.") from None
        raise
