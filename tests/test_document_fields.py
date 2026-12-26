import io

import pymupdf
import pytest
from PIL import Image

from backend.app.api.routes import documents
from backend.app.models.document import Document


TEXT = """Facture #TEST-42
Date de facture: 02/03/2026
Fournisseur: Atelier Exemple
Client: Societe Demo
Total HT: 10.10 MAD
TVA: 2.02 MAD
Total TTC: 12.12 MAD
"""


def test_contextual_pdf_resolves_roles_and_amounts_with_page_provenance(tmp_path):
    from backend.app.services.document_layout_service import qualify_contextual_invoice
    from backend.app.services.hybrid_extraction_service import extract_hybrid_document

    path = tmp_path / "layout.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for x, y, label in [(42, 60, "Invoice No: F-2026-19"), (42, 77, "Invoice Date: 2026-05-23"),
                            (42, 102, "Supplier:"), (330, 102, "Bill to:"),
                            (42, 120, "Polar Materials"), (330, 120, "Elm Logistics"),
                            (42, 520, "Subtotal"), (260, 520, "10.00 EUR"),
                            (42, 540, "VAT 20%"), (260, 540, "2.00 EUR"),
                            (42, 560, "Total due"), (260, 560, "12.00 EUR"),
                            (42, 710, "IBAN: FAKE"), (42, 735, "Supplier: Wrong Footer")]:
            page.insert_text((x, y), label, fontsize=10)
        pdf.save(path)
    baseline = extract_hybrid_document(path)
    assert "layout_rows" not in baseline["pages"][0]
    result = qualify_contextual_invoice(extract_hybrid_document(path, ocr_layout="contextual"))
    fields = result["fields"]
    assert [fields[key] for key in ("supplier", "customer", "invoice_number", "invoice_date", "total_ttc")] == [
        "Polar Materials", "Elm Logistics", "F-2026-19", "2026-05-23", "12.00",
    ]
    assert fields["requires_review"]
    assert result["zones"][1][-1] == "footer"
    seller, = result["associations"]["supplier"]
    assert seller["page"] == 1 and seller["value_blocks"][0]["polygon"][0][0] == pytest.approx(42)


def test_context_associations_never_cross_pages_and_ambiguous_totals_abstain(tmp_path):
    from backend.app.services.document_layout_service import qualify_contextual_invoice
    from backend.app.services.hybrid_extraction_service import extract_hybrid_document

    path = tmp_path / "pages.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((40, 75), "Supplier:")
        page = pdf.new_page()
        for x, y, text in [(40, 60, "Other Page Name"), (40, 520, "Total due"),
                           (200, 520, "150.00"), (300, 520, "200.00")]:
            page.insert_text((x, y), text)
        pdf.save(path)
    result = qualify_contextual_invoice(extract_hybrid_document(path, ocr_layout="contextual"))
    assert result["fields"]["supplier"] is None
    assert result["fields"]["total_ttc"] is None
    assert result["associations"]["total_ttc"][0]["page"] == 2


def test_contextual_ocr_keeps_confusable_identifier_and_unconfirmed_total_unasserted(tmp_path, isolated_app):
    from backend.app.services.document_layout_service import qualify_contextual_invoice
    from backend.app.services.hybrid_extraction_service import extract_hybrid_document

    path = tmp_path / "image.png"
    with Image.new("RGB", (600, 480), "white") as image:
        image.save(path)

    def block(x, y, text, confidence=.99):
        right = x + len(text) * 7
        return ([(x, y), (right, y), (right, y + 14), (x, y + 14)], text, confidence)

    isolated_app["reader"].readtext.return_value = [
        block(40, 40, "Invoice No: INV8O591"), block(40, 65, "Supplier: Example Industries", .45),
        block(40, 350, "Total due: 50.00 EUR"),
    ]
    result = qualify_contextual_invoice(extract_hybrid_document(path, ocr_layout="contextual"))
    fields = result["fields"]
    assert fields["invoice_number"] is fields["supplier"] is fields["total_ttc"] is None
    assert set(fields["verification"]["withheld"]) == {"invoice_number", "total_ttc"}
    assert result["associations"]["supplier"][0]["value_blocks"][0]["confidence"] == .45


def import_document(client, extension):
    if extension == "pdf":
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((40, 60), TEXT)
            content = pdf.tobytes()
    else:
        with Image.new("RGB", (120, 60), "white") as image:
            output = io.BytesIO()
            image.save(output, format="PNG" if extension == "png" else "JPEG")
            content = output.getvalue()
    response = client.post("/api/v1/documents/upload", files={
        "file": (f"test.{extension}", content, "application/octet-stream"),
    }, data={"document_type": "invoice", "supplier": "Metadonnee saisie manuellement"})
    assert response.status_code == 201
    return response.json()


@pytest.mark.parametrize("extension", ["pdf", "jpg", "jpeg", "png"])
def test_fields_endpoint_formats(client, isolated_app, extension):
    isolated_app["reader"].readtext.return_value = TEXT.splitlines()
    document = import_document(client, extension)
    response = client.get(f"/api/v1/documents/{document['id']}/fields")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["document_id"] == document["id"]
    assert data["supplier"] == "Metadonnee saisie manuellement"
    assert data["extraction"]["extraction_mode"] == "hybrid"
    assert data["fields"]["invoice_number"] == "TEST-42"
    assert data["fields"]["supplier"] == "Atelier Exemple"
    assert data["fields"]["customer"] == "Societe Demo"
    assert data["fields"]["total_ttc"] == "12.12"
    assert data["fields"]["amounts_consistent"] is True
    assert data["fields"]["requires_review"] is False
    if extension == "pdf":
        isolated_app["getter"].assert_not_called()
    else:
        isolated_app["reader"].readtext.assert_called_once()
    with isolated_app["sessions"]() as session:
        stored = session.get(Document, document["id"])
        assert stored.supplier == document["supplier"]
        assert stored.status == document["status"]


def test_fields_does_not_use_metadata_to_fill_gaps(client, isolated_app):
    document = import_document(client, "jpg")
    isolated_app["reader"].readtext.return_value = ["Total TTC: 0oo EUR"]
    response = client.get(f"/api/v1/documents/{document['id']}/fields")
    assert response.status_code == 200
    fields = response.json()["fields"]
    assert fields["supplier"] is None
    assert fields["total_ttc"] is None
    assert fields["requires_review"] is True
    assert any("0oo EUR" in warning for warning in fields["warnings"])


def test_fields_missing_document(client):
    assert client.get("/api/v1/documents/99999/fields").status_code == 404


def test_fields_missing_file(client, isolated_app):
    document = import_document(client, "jpg")
    (isolated_app["storage"] / document["filename"]).unlink()
    assert client.get(f"/api/v1/documents/{document['id']}/fields").status_code == 404


def test_fields_reuses_path_guard(client, isolated_app):
    with isolated_app["sessions"]() as session:
        record = Document(filename="../private.jpg", document_type="invoice", supplier="Test")
        session.add(record)
        session.commit()
        document_id = record.id
    response = client.get(f"/api/v1/documents/{document_id}/fields")
    assert response.status_code == 404
    isolated_app["getter"].assert_not_called()


@pytest.mark.parametrize("stage", ["ocr", "fields"])
def test_fields_failure_is_sanitized(client, isolated_app, monkeypatch, stage):
    document = import_document(client, "jpg")
    if stage == "ocr":
        isolated_app["reader"].readtext.side_effect = RuntimeError("private model path")
    else:
        def fail(_text):
            raise RuntimeError("private internal path")
        monkeypatch.setattr(documents, "extract_invoice_fields", fail)
    response = client.get(f"/api/v1/documents/{document['id']}/fields")
    assert response.status_code == 422
    assert response.json() == {"detail": "Impossible d'extraire les champs du document."}
    assert (isolated_app["storage"] / document["filename"]).exists()


def test_fields_openapi_route(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "get" in paths["/api/v1/documents/{document_id}/fields"]
    for suffix in ("download", "text", "ocr", "extract"):
        assert "get" in paths[f"/api/v1/documents/{{document_id}}/{suffix}"]

@pytest.mark.parametrize("entries, expected", [
    ([(35, 36, "Invoice No: PX-390"), (330, 36, "Summit Paper Ltd"),
      (330, 51, "14 Kingston Road"), (30, 82, "Bill To:"), (30, 98, "Moraine Foods")],
     ("Summit Paper Ltd", "Moraine Foods", "PX-390")),
    ([(40, 35, "Birch Pharmacy"), (306, 35, "Invoice No: X2-309"),
      (40, 64, "VAT ID: X0-332"), (300, 64, "Purchase Order: PO-502"),
      (300, 80, "Delivery Note: DL-53"), (40, 113, "Customer: North Yard")],
     (None, "North Yard", "X2-309")),
    ([(36, 41, "Invoice No: AX-821"), (36, 67, "VAT ID: AX-821"),
      (317, 67, "Customer ID: C-87")], (None, None, None)),
    ([(40, 43, "Invoice No: AA-390"), (300, 43, "Invoice No: BB-390")], (None, None, None)),
    ([(40, 41, "Vendor: Green Birch"), (300, 41, "Customer: Green Birch")], (None, None, None)),
    ([(40, 41, "Invoice No:"), (300, 41, "FL-809"), (40, 89, "PO: PO-39")], (None, None, None)),
])
def test_contextual_header_roles_and_reference_collision(tmp_path, entries, expected):
    result = contextual_pdf(tmp_path, entries)
    assert tuple(result["fields"][key] for key in ("supplier", "customer", "invoice_number")) == expected
    if expected[0] == "Summit Paper Ltd":
        supplier, = result["associations"]["supplier"]
        assert supplier["basis"] == "separate_company_with_contact"
        assert supplier["context_blocks"][0]["polygon"]
    if expected[-1] == "X2-309":
        assert set(result["associations"]) >= {"admin_reference", "order_reference", "delivery_reference"}
        assert result["associations"]["invoice_number"][0]["value_blocks"][0]["polygon"][0][0] == 306


def contextual_pdf(tmp_path, entries):
    from backend.app.services.document_layout_service import qualify_contextual_invoice
    from backend.app.services.hybrid_extraction_service import extract_hybrid_document

    path = tmp_path / "contextual.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for x, y, value in entries:
            page.insert_text((x, y), value, fontsize=11)
        pdf.save(path)
    return qualify_contextual_invoice(extract_hybrid_document(path, ocr_layout="contextual"))


@pytest.mark.parametrize("text, expected, basis", [
    ("12 mars 2025", "2025-03-12", "named_month"),
    ("12 March 2025", "2025-03-12", "named_month"),
    ("March 12, 2025", "2025-03-12", "named_month"),
    ("December 21st, 2024", "2024-12-21", "named_month"),
    ("1er août 2024", "2024-08-01", "named_month"),
    ("12th March 2025", "2025-03-12", "named_month"),
    ("02/21/2025", "2025-02-21", "unambiguous_numeric"),
    ("21/02/2025", "2025-02-21", "unambiguous_numeric"),
    ("03/12/2025", None, "ambiguous_day_month"),
    ("29 February 2025", None, "invalid_calendar_date"),
    ("12nd March 2025", None, "invalid_ordinal"),
])
def test_contextual_dates_keep_roles_and_normalization(tmp_path, text, expected, basis):
    report = contextual_pdf(tmp_path, [(30, 45, f"Date de facture: {text}"),
        (30, 64, "Date de commande: April 1st, 2025"),
        (300, 64, "Due Date: 2025-05-12"), (30, 84, "Date de livraison: 2025-03-15"),
        (30, 520, "Total: 5.00 MAD")])
    assert report["fields"]["invoice_date"] == expected
    invoice_date, = report["associations"]["invoice_date"]
    assert invoice_date["raw"] == text
    assert invoice_date["normalization"] == basis
    assert report["associations"]["due_date"][0]["value"] == "2025-05-12"
    assert report["associations"]["delivery_date"][0]["value"] == "2025-03-15"
    assert report["associations"]["order_date"][0]["value"] == "2025-04-01"


@pytest.mark.parametrize("total, expected, status, delta", [
    ("125.00 EUR", "125.00", "inconsistent", "5.00"),
    ("120.00 EUR", "120.00", "consistent", "0.00"),
    ("1EUR25.00", None, "not_checkable", None),
])
def test_contextual_printed_totals_are_not_accounting_values(tmp_path, total, expected, status, delta):
    report = contextual_pdf(tmp_path, [(40, 510, "Subtotal: 100.00 EUR"),
        (40, 525, "VAT: 20.00 EUR"), (40, 545, f"Total: {total}")])
    assert report["financial_review"]["printed"]["total_ttc"] == expected
    assert report["financial_review"]["status"] == status
    assert report["financial_review"]["difference"] == delta
    assert report["fields"]["total_ttc"] == expected
    assert report["fields"]["requires_review"]

