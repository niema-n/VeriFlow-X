"""A2 : persistance transactionnelle des lignes extraites par A1.

Règles :
- seules les lignes recalculées par A1 côté serveur sont enregistrées ; aucun montant client n'est accepté ;
- une extraction partielle, ambiguë, incohérente ou non représentable sans arrondi est refusée ;
- la facture doit déjà exister (analyze-and-save) et rester pending ; elle n'est jamais modifiée :
  ni validation_status, ni requires_review, ni montants (les corrections humaines sont donc préservées) ;
- enregistrement atomique des lignes et de la trace d'extraction ;
- idempotence : un contenu identique déjà enregistré renvoie le même résultat sans écriture ;
  un contenu différent est refusé (conflit) ;
- concurrence : verrou de la facture (FOR UPDATE NOWAIT sur PostgreSQL) et contrainte unique
  (invoice_id, line_number) qui départage deux premières sauvegardes simultanées.
Enregistrer des lignes n'est PAS une approbation financière.
"""

from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from backend.app.models.extraction_result import ExtractionResult
from backend.app.models.invoice import Invoice
from backend.app.models.invoice_item import INVOICE_LINE_UNIQUE, InvoiceItem
from backend.app.services.invoice_correction_service import is_concurrency_error


COMPARED_FIELDS = ("line_number", "reference", "description", "quantity", "unit", "unit_price",
                   "discount_percent", "line_total", "vat_rate", "vat_amount")
DECIMAL_FIELDS = {  # champ : (précision, échelle) des colonnes, pour refuser tout arrondi silencieux
    "quantity": (18, 3), "unit_price": (18, 2), "line_total": (18, 2),
    "discount_percent": (6, 3), "vat_rate": (6, 3), "vat_amount": (18, 2),
}
TEXT_LENGTHS = {"description": 500, "reference": 100, "unit": 30}
APPROVAL_NOTICE = "Lignes enregistrées après contrôle automatique : ce n'est pas une approbation financière."


class InvoiceNotRegistered(Exception):
    """Aucune facture enregistrée pour ce document."""


class LineItemsRefused(Exception):
    """Extraction non enregistrable : partielle, ambiguë, incohérente ou non représentable."""

    def __init__(self, message, reasons=()):
        super().__init__(message)
        self.reasons = list(reasons)


class LineItemsConflict(Exception):
    """État enregistré incompatible : contenu différent, facture décidée, incohérence ou concurrence."""


def is_duplicate_line_error(error: DBAPIError) -> bool:
    orig = error.orig
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate == "23505":
        return getattr(getattr(orig, "diag", None), "constraint_name", None) == INVOICE_LINE_UNIQUE
    # SQLite (tests) : SQLITE_CONSTRAINT_UNIQUE sur le même couple de colonnes.
    return (getattr(orig, "sqlite_errorcode", None) == 2067
            and "invoice_items.invoice_id, invoice_items.line_number" in str(orig))


def _decimal(field, raw, line_number, reasons):
    if raw is None:
        return None
    try:
        value = Decimal(raw)
    except (InvalidOperation, TypeError):
        reasons.append(f"Ligne {line_number} : {field} illisible.")
        return None
    precision, scale = DECIMAL_FIELDS[field]
    sign, digits, exponent = value.as_tuple()
    if not value.is_finite() or -exponent > scale or len(digits) + exponent > precision - scale:
        reasons.append(f"Ligne {line_number} : {field} = {raw} non représentable sans arrondi "
                       f"(NUMERIC({precision},{scale})).")
        return None
    return value


def prepare_lines(extraction: dict) -> tuple[list[dict], list[str]]:
    """Convertit le résultat A1 en lignes enregistrables, ou explique précisément le refus."""
    reasons = []
    if extraction.get("status") != "complete":
        reasons.append(f"Statut d'extraction « {extraction.get('status')} » : seul « complete » est enregistrable.")
    if extraction.get("requires_review", True):
        reasons.append("L'extraction demande une revue humaine (avertissements ou contrôles non concluants).")
    for check in extraction.get("checks", []):
        if check.get("status") == "mismatch":
            reasons.append(f"Contrôle en échec : {check.get('code')}.")
    lines = extraction.get("lines") or []
    if not lines:
        reasons.append("Aucune ligne extraite.")
    rows, numbers = [], set()
    for line in lines:
        number = line.get("line_number")
        if line.get("confidence") != "high" or line.get("issues"):
            reasons.append(f"Ligne {number} : confiance {line.get('confidence')} ({', '.join(line.get('issues', []))}).")
        if line.get("checks", {}).get("arithmetic", {}).get("status") != "ok":
            reasons.append(f"Ligne {number} : contrôle arithmétique non concluant.")
        if not isinstance(number, int) or number <= 0 or number in numbers:
            reasons.append(f"Numéro de ligne invalide ou en double : {number}.")
        numbers.add(number)
        row = {"line_number": number, "confidence": line.get("confidence"), "source": line.get("source"),
               "extraction_version": extraction.get("version")}
        for field, limit in TEXT_LENGTHS.items():
            value = line.get(field)
            if value is not None and len(value) > limit:
                reasons.append(f"Ligne {number} : {field} dépasse {limit} caractères.")
            row[field] = value
        for field in DECIMAL_FIELDS:
            row[field] = _decimal(field, line.get(field), number, reasons)
        rows.append(row)
    return rows, list(dict.fromkeys(reasons))


def _signature(row) -> tuple:
    """Contenu métier comparé (valeurs décimales comparées numériquement : 2.5 == 2.500)."""
    return tuple(row[field] if isinstance(row, dict) else getattr(row, field) for field in COMPARED_FIELDS)


def _stored_lines(db: Session, invoice_id: int) -> list[InvoiceItem]:
    return list(db.scalars(select(InvoiceItem).where(InvoiceItem.invoice_id == invoice_id)
                           .order_by(InvoiceItem.line_number)
                           .execution_options(populate_existing=True)))


def _text(value):
    return None if value is None else str(value)


def serialize_line(item: InvoiceItem) -> dict:
    return {
        "id": item.id, "line_number": item.line_number, "reference": item.reference,
        "description": item.description, "quantity": _text(item.quantity), "unit": item.unit,
        "unit_price": _text(item.unit_price), "discount_percent": _text(item.discount_percent),
        "line_total": _text(item.line_total), "vat_rate": _text(item.vat_rate),
        "vat_amount": _text(item.vat_amount), "confidence": item.confidence,
        "extraction_version": item.extraction_version, "source": item.source,
    }


def _payload(status: str, invoice: Invoice, items: list[InvoiceItem]) -> dict:
    totals = [item.line_total for item in items]
    subtotal = sum(totals, Decimal("0")) if items and None not in totals else None
    if invoice.subtotal_ht is None or subtotal is None:
        subtotal_check = "not_checkable"  # total HT de la facture non lu ou absent : contrôle croisé impossible
    else:
        subtotal_check = "ok" if Decimal(invoice.subtotal_ht) == subtotal else "mismatch"
    return {
        "status": status,
        "document_id": invoice.document_id,
        "invoice_id": invoice.id,
        "validation_status": invoice.validation_status,
        "invoice_requires_review": invoice.requires_review,
        "financial_approval": False,
        "notice": APPROVAL_NOTICE,
        "line_count": len(items),
        "lines_subtotal": _text(subtotal),
        "invoice_subtotal_ht": _text(invoice.subtotal_ht),
        "invoice_subtotal_check": subtotal_check,
        "lines": [serialize_line(item) for item in items],
    }


def _locked_invoice(db: Session, document_id: int) -> Invoice:
    invoice = db.scalar(select(Invoice).where(Invoice.document_id == document_id)
                        .with_for_update(nowait=True).execution_options(populate_existing=True))
    if invoice is None:
        raise InvoiceNotRegistered("Aucune facture enregistrée pour ce document : lancez d'abord analyze-and-save.")
    if invoice.validation_status != "pending":
        raise LineItemsConflict(f"Facture « {invoice.validation_status} » : ses lignes ne peuvent plus être enregistrées.")
    return invoice


def _check_against_invoice(invoice: Invoice, rows: list[dict], extraction: dict) -> None:
    """Les montants enregistrés (éventuellement corrigés par un humain) priment : jamais écrasés, seulement comparés."""
    subtotal = sum((row["line_total"] for row in rows), Decimal("0"))
    if invoice.subtotal_ht is not None and Decimal(invoice.subtotal_ht) != subtotal:
        raise LineItemsConflict(f"Somme des lignes ({subtotal}) différente du total HT enregistré "
                                f"({invoice.subtotal_ht}) : aucune écriture.")
    currency = extraction.get("currency")
    if invoice.currency and currency and invoice.currency != currency:
        raise LineItemsConflict(f"Devise des lignes ({currency}) différente de la facture ({invoice.currency}).")


def _existing_outcome(db: Session, invoice: Invoice, rows: list[dict]) -> dict | None:
    stored = _stored_lines(db, invoice.id)
    if not stored:
        return None
    if sorted(map(_signature, stored)) == sorted(map(_signature, rows)):
        return _payload("already_saved", invoice, stored)
    raise LineItemsConflict("Des lignes différentes sont déjà enregistrées pour cette facture : "
                            "aucun remplacement automatique.")


def save_invoice_line_items(db: Session, document_id: int, extraction: dict) -> dict:
    rows, reasons = prepare_lines(extraction)
    if reasons:
        raise LineItemsRefused("Extraction non enregistrable.", reasons)
    try:
        invoice = _locked_invoice(db, document_id)
        _check_against_invoice(invoice, rows, extraction)
        outcome = _existing_outcome(db, invoice, rows)
        if outcome is not None:
            db.rollback()  # aucune écriture ; libère le verrou
            return outcome
        db.add_all(InvoiceItem(invoice_id=invoice.id, **row) for row in rows)
        db.add(ExtractionResult(
            document_id=document_id,
            extraction_method=f"line_items_{extraction.get('version')}"[:50],
            extracted_text=None,
            extracted_fields=extraction,
            warnings=extraction.get("warnings", []),
        ))
        db.flush()
        payload = _payload("saved", invoice, _stored_lines(db, invoice.id))
        db.commit()
        return payload
    except DBAPIError as error:
        db.rollback()
        if is_concurrency_error(error):
            raise LineItemsConflict("Facture en cours de modification : réessayez.") from None
        if is_duplicate_line_error(error):
            return _after_concurrent_save(db, document_id, rows)
        raise
    except Exception:
        db.rollback()
        raise


def _after_concurrent_save(db: Session, document_id: int, rows: list[dict]) -> dict:
    """Une sauvegarde concurrente a gagné : même contenu → résultat stable, sinon conflit."""
    try:
        invoice = db.scalar(select(Invoice).where(Invoice.document_id == document_id))
        outcome = _existing_outcome(db, invoice, rows) if invoice is not None else None
        if outcome is None:
            raise LineItemsConflict("Sauvegarde concurrente détectée : réessayez.")
        return outcome
    finally:
        db.rollback()


def read_saved_line_items(db: Session, document_id: int) -> dict | None:
    invoice = db.scalar(select(Invoice).where(Invoice.document_id == document_id))
    if invoice is None:
        raise InvoiceNotRegistered("Aucune facture enregistrée pour ce document.")
    items = _stored_lines(db, invoice.id)
    return _payload("saved", invoice, items) if items else None
