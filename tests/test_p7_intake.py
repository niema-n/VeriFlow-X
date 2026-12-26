"""Analyse avant import, relance des échecs, liste des lots et correction groupée."""

from datetime import datetime, timezone
from uuid import uuid4

import pymupdf

from backend.app.models.ingestion_job import IngestionBatch, IngestionJob
from backend.app.models.invoice import Invoice
from backend.app.models.invoice_correction import InvoiceCorrection
from backend.app.security import rbac
from tests.test_p7_extraction import BASE, invoice_pdf, p7, upload  # noqa: F401

BATCHES = "/api/v1/batches"


def pdf_of(*rows, attach=False):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for index, row in enumerate(rows):
            page.insert_text((50, 70 + 24 * index), row)
        if attach:
            pdf.embfile_add("note.txt", b"x")
        return pdf.tobytes()


def inspect(client, *files):
    return client.post(f"{BATCHES}/inspect", files=[("files", (n, d, "application/pdf")) for n, d in files])


def test_inspection_suggests_type_and_supplier_and_stores_nothing(client, isolated_app):
    response = inspect(client, ("a.pdf", pdf_of("FACTURE", "Fournisseur : Comptoir Essai")),
                       ("b.pdf", pdf_of("BON DE COMMANDE", "Ref facture a suivre")),
                       ("c.pdf", pdf_of("BON DE LIVRAISON", "Fournisseur : Depot Nord")),
                       ("d.pdf", pdf_of("Courrier sans titre")))
    assert response.status_code == 200, response.text
    found = response.json()["files"]
    assert [f["suggested_type"] for f in found] == ["invoice", "purchase_order", "delivery_note", None]
    assert found[0]["suggested_supplier"] == "Comptoir Essai" and found[0]["duplicate_of"] == []
    assert client.get(f"{BASE}/").json() == []
    assert not any((isolated_app["storage"] / ".inspection").iterdir())


def test_inspection_keeps_the_attachment_protection(client):
    entry = inspect(client, ("piege.pdf", pdf_of("FACTURE", attach=True))).json()["files"][0]
    assert "pièces jointes" in entry["error"] and entry.get("suggested_type") is None


def submit(client, content, name="facture.pdf"):
    response = client.post(BATCHES, files=[("files", (name, content, "application/pdf"))],
                           data={"document_type": "invoice", "supplier": "Comptoir Essai"})
    assert response.status_code == 202, response.text
    return response.json()["id"]


def test_failed_jobs_can_be_retried_individually_and_listed(client, isolated_app):
    batch = submit(client, invoice_pdf())
    listed = client.get(BATCHES).json()["batches"]
    assert listed[0]["id"] == batch and listed[0]["label"] == "facture.pdf"
    with isolated_app["sessions"]() as db:
        job = db.query(IngestionJob).one()
        job.status, job.attempts, job.error, job.next_attempt_at = "failed", 1, "panne", None
        db.commit()
    assert client.post(f"{BATCHES}/{batch}/retry", json={"positions": [9]}).json()["requeued"] == []
    assert client.post(f"{BATCHES}/{batch}/retry", json={"positions": [1]}).json()["requeued"] == [1]
    with isolated_app["sessions"]() as db:
        job = db.query(IngestionJob).one()
        assert (job.status, job.attempts, job.error) == ("pending", 0, None)
    assert client.post(f"{BATCHES}/{batch}/retry", json={}).json()["requeued"] == []  # rien d'autre en échec
    assert client.post(f"{BATCHES}/{uuid4()}/retry", json={}).status_code == 404


def test_several_fields_are_corrected_together_or_not_at_all(client, p7, isolated_app):
    identifier = upload(client, invoice_pdf(total="150.00"))
    saved = client.post(f"{BASE}/{identifier}/analyze-and-save").json()
    url = f"/api/v1/invoices/{saved['invoice_id']}/corrections"
    from backend.app.schemas.invoice_correction import InvoiceCorrectionRequest
    from backend.app.services.invoice_correction_service import InvoiceCorrectionConflict, correct_invoice_fields

    def items(**changes):
        return [InvoiceCorrectionRequest(field_name=k, new_value=v, reason="relu") for k, v in changes.items()]

    with isolated_app["sessions"]() as db:
        stale = InvoiceCorrectionRequest(field_name="total_ttc", new_value="144.00", expected_value="1.00", reason="relu")
        try:
            correct_invoice_fields(db, saved["invoice_id"], items(customer_name="Autre") + [stale])
        except InvoiceCorrectionConflict:
            pass
        else:
            raise AssertionError("conflit attendu")
    with isolated_app["sessions"]() as db:
        assert db.query(InvoiceCorrection).count() == 0
    with isolated_app["sessions"]() as db:
        result = correct_invoice_fields(db, saved["invoice_id"], items(total_ttc="144.00", customer_name="Atelier Relu"), "op")
    assert sorted(result["changed"]) == ["customer_name", "total_ttc"] and result["requires_review"] is False
    with isolated_app["sessions"]() as db:
        history = db.query(InvoiceCorrection).all()
        assert [h.reason for h in history] == ["relu", "relu"] and {h.corrected_by for h in history} == {"op"}
        invoice = db.query(Invoice).one()
        assert str(invoice.total_ttc) == "144.00" and invoice.validation_status == "pending"


def test_new_routes_are_classified():
    for method, path, permission in (("GET", "/batches", "documents:read"), ("POST", "/batches/inspect", "documents:write"),
                                     ("POST", "/batches/abc/retry", "documents:write"),
                                     ("PATCH", "/invoices/1/corrections", "invoices:correct")):
        assert rbac.classify(method, path)[1] == permission
    assert not rbac.allowed("auditor", "documents:write")
