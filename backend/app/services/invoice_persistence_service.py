
from datetime import date
from decimal import Decimal

from sqlalchemy import exists, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from backend.app.models.invoice import Invoice
from backend.app.models.extraction_result import ExtractionResult
from backend.app.models.invoice_correction import InvoiceCorrection
from backend.app.schemas.invoice_correction import EDITABLE_FIELDS
from backend.app.services.invoice_correction_service import is_concurrency_error


DOCUMENT_INVOICE_UNIQUE = "ix_invoices_document_id"


class RetryableInvoiceConflict(ValueError):
    """A concurrent writer prevented this extraction from being persisted."""


def is_duplicate_invoice_error(error: DBAPIError) -> bool:
    """Deux premières analyses concurrentes : l'index unique a départagé les sessions."""
    orig = error.orig
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate == "23505":
        diag = getattr(orig, "diag", None)
        return getattr(diag, "constraint_name", None) == DOCUMENT_INVOICE_UNIQUE
    # SQLite (tests) : SQLITE_CONSTRAINT_UNIQUE sur la même colonne.
    return getattr(orig, "sqlite_errorcode", None) == 2067 and "invoices.document_id" in str(orig)


def save_invoice_extraction(
    db: Session,
    document_id: int,
    extraction: dict,
    fields: dict,
    ocr_run: dict | None = None,
) -> Invoice:
    """
    Enregistre les champs financiers et
    l'historique d'extraction dans PostgreSQL.
    """

    creating = False
    try:
        # Éviter plusieurs factures pour un même document
        invoice = db.scalar(
            select(Invoice)
            .where(Invoice.document_id == document_id)
            .with_for_update(nowait=True)
            .execution_options(populate_existing=True)
        )

        if invoice is not None and invoice.validation_status != "pending":
            raise ValueError(
                "Une facture déjà validée ne peut pas "
                "être écrasée automatiquement."
            )

        if invoice is not None and db.scalar(
            select(InvoiceCorrection.id)
            .where(InvoiceCorrection.invoice_id == invoice.id).limit(1)
        ) is not None:
            raise ValueError("Une facture corrigée manuellement ne peut pas être réanalysée automatiquement.")

        # Informations générales
        raw_date = fields.get("invoice_date")
        values = {
            "invoice_number": fields.get("invoice_number"),
            "invoice_date": date.fromisoformat(raw_date) if raw_date else None,
            "supplier_name": fields.get("supplier"),
            "customer_name": fields.get("customer"),
            "currency": fields.get("currency"),
            "requires_review": fields.get("requires_review", True),
        }

        # Montants précis avec Decimal
        for name in ("subtotal_ht", "vat_amount", "total_ttc"):
            value = fields.get(name)

            values[name] = Decimal(str(value)) if value is not None else None

        if invoice is None:
            creating = True
            invoice = Invoice(document_id=document_id, **values)
            db.add(invoice)
        else:
            before = {name: getattr(invoice, name) for name in EDITABLE_FIELDS}
            statement = (
                update(Invoice)
                .where(Invoice.id == invoice.id, Invoice.validation_status == "pending")
                .where(Invoice.requires_review == invoice.requires_review)
                .where(*(getattr(Invoice, name).is_not_distinct_from(value) for name, value in before.items()))
                .where(~exists().where(InvoiceCorrection.invoice_id == Invoice.id))
                .values(**values).execution_options(synchronize_session=False)
            )
            if db.execute(statement).rowcount != 1:
                raise RetryableInvoiceConflict("Modification concurrente ou correction humaine détectée : réanalyse refusée.")
            db.expire(invoice)

        # Conserver une trace de l'extraction
        history = ExtractionResult(
            document_id=document_id,
            extraction_method=extraction.get(
                "extraction_mode", "unknown"
            ),
            extracted_text=extraction.get("text", ""),
            # Provenance additive (P1.14) : méthode et moteur OCR de chaque page, pour l'export et l'audit.
            extracted_fields=({**fields, "provenance": {"pages": [
                {k: p.get(k) for k in ("page_number", "method", "ocr_engine", "ocr_engine_reason", "ocr_policy") if p.get(k) is not None}
                for p in extraction["pages"]]}} if extraction.get("pages") else fields),
            warnings=fields.get("warnings", []),
            ocr_run=ocr_run,
        )

        db.add(history)

        # Une seule transaction pour les deux tables
        db.flush()
        db.refresh(invoice)
        db.expunge(invoice)
        db.commit()

        return invoice

    except DBAPIError as error:
        db.rollback()
        if is_concurrency_error(error):
            raise RetryableInvoiceConflict("Facture en cours de modification : réanalyse refusée.") from None
        if creating and is_duplicate_invoice_error(error):
            raise RetryableInvoiceConflict("Une analyse concurrente a déjà créé la facture : rechargez-la.") from None
        raise
    except Exception:
        db.rollback()
        raise
