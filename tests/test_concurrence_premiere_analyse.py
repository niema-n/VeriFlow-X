"""G1 (3E-D4-D) : deux premières analyses concurrentes d'un même document.

Une session concurrente insère la facture entre la lecture « aucune facture » et l'INSERT du service.
L'index unique ix_invoices_document_id doit départager les sessions ; le perdant doit obtenir un conflit
métier (409) et non une erreur interne (500), sans extraction partielle.
"""
from types import SimpleNamespace

import pymupdf
import pytest
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models.document import Document
from backend.app.models.extraction_result import ExtractionResult
from backend.app.models.invoice import Invoice
from backend.app.services.invoice_persistence_service import save_invoice_extraction


FIELDS = {
    "invoice_number": "F-1", "invoice_date": "2026-01-15", "supplier": "Fournisseur", "customer": "Client",
    "subtotal_ht": "100.01", "vat_amount": "20.02", "total_ttc": "120.03", "currency": "MAD",
    "warnings": [], "requires_review": False,
}


@pytest.fixture
def competitor():
    """Insère la facture concurrente juste avant le flush du service (une seule fois)."""
    state = {"fired": False}

    def before_flush(session, *_):
        if state["fired"] or not any(isinstance(item, Invoice) for item in session.new):
            return
        state["fired"] = True
        document_id = next(item.document_id for item in session.new if isinstance(item, Invoice))
        session.connection().execute(
            text("INSERT INTO invoices (document_id, requires_review, validation_status) VALUES (:d, 1, 'pending')"),
            {"d": document_id},
        )

    event.listen(Session, "before_flush", before_flush)
    try:
        yield state
    finally:
        event.remove(Session, "before_flush", before_flush)


def counts(sessions, document_id):
    with sessions() as db:
        return (db.scalar(select(func.count()).select_from(Invoice).where(Invoice.document_id == document_id)),
                db.scalar(select(func.count()).select_from(ExtractionResult)))


def test_service_reports_competing_creation_as_conflict(isolated_app, competitor):
    sessions = isolated_app["sessions"]
    with sessions() as db:
        document = Document(filename="a.pdf", document_type="invoice", supplier="S", status="registered")
        db.add(document)
        db.commit()
        document_id = document.id
    with sessions() as db:
        with pytest.raises(ValueError, match="analyse concurrente"):
            save_invoice_extraction(db, document_id, {"extraction_mode": "hybrid", "text": "x"}, FIELDS)
    assert competitor["fired"]
    # Le rollback annule l'extraction du perdant (et ici l'insertion simulée sur la même connexion).
    assert counts(sessions, document_id) == (0, 0)


def test_route_returns_409_not_500(client, isolated_app, competitor):
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((45, 60), "Facture # F-1\nTotal HT : 100.01 MAD\nMontant TVA : 20.02 MAD\n"
                                             "Total TTC : 120.03 MAD")
        content = pdf.tobytes()
    document = client.post("/api/v1/documents/upload", files={"file": ("f.pdf", content, "application/pdf")},
                           data={"document_type": "invoice", "supplier": "S"}).json()["id"]
    response = client.post(f"/api/v1/documents/{document}/analyze-and-save")
    assert competitor["fired"]
    assert response.status_code == 409, response.text
    assert counts(isolated_app["sessions"], document)[1] == 0


@pytest.mark.parametrize("orig,expected", [
    (SimpleNamespace(sqlstate="23505", diag=SimpleNamespace(constraint_name="ix_invoices_document_id")), True),
    (SimpleNamespace(sqlstate="23505", diag=SimpleNamespace(constraint_name="invoices_pkey")), False),
    (SimpleNamespace(sqlstate="23503", diag=SimpleNamespace(constraint_name="invoices_document_id_fkey")), False),
    (SimpleNamespace(sqlstate="23514", diag=SimpleNamespace(constraint_name="ck_invoices_amounts")), False),
    (SimpleNamespace(sqlstate="23505", diag=None), False),
])
def test_only_the_document_uniqueness_is_translated(orig, expected):
    from backend.app.services.invoice_persistence_service import is_duplicate_invoice_error

    assert is_duplicate_invoice_error(IntegrityError("INSERT", {}, orig)) is expected


OTHER_VIOLATIONS = [
    ("23503", "invoices_document_id_fkey"),
    ("23514", "ck_invoices_amounts"),
    ("23505", "invoices_pkey"),
]


@pytest.mark.parametrize("sqlstate,constraint", OTHER_VIOLATIONS)
def test_other_integrity_errors_keep_their_handling(isolated_app, monkeypatch, sqlstate, constraint):
    """Seule l'unicité facture/document devient un conflit : le reste est propagé, après rollback."""
    sessions = isolated_app["sessions"]
    with sessions() as db:
        document = Document(filename="b.pdf", document_type="invoice", supplier="S", status="registered")
        db.add(document)
        db.commit()
        document_id = document.id
    orig = SimpleNamespace(sqlstate=sqlstate, diag=SimpleNamespace(constraint_name=constraint))

    def failing_flush(self, *args, **kwargs):
        raise IntegrityError("INSERT INTO invoices", {}, orig)

    with sessions() as db:
        monkeypatch.setattr(Session, "flush", failing_flush)
        with pytest.raises(IntegrityError):
            save_invoice_extraction(db, document_id, {"extraction_mode": "hybrid", "text": "x"}, FIELDS)
        monkeypatch.undo()
    assert counts(sessions, document_id) == (0, 0)
