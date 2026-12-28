"""Tableau de bord : agrégats égaux aux enregistrements, filtres et droits."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from backend.app.models.document import Document
from backend.app.models.extraction_result import ExtractionResult
from backend.app.models.invoice import Invoice
from backend.app.models.invoice_correction import InvoiceCorrection
from backend.app.security import rbac
from backend.app.services import dashboard_service, dashboard_summary
from tests.test_p7_extraction import BASE, invoice_pdf, p7, upload  # noqa: F401

URL = "/api/v1/dashboard/processing"
BATCHES = "/api/v1/batches"


def run(engine, duration, score):
    return {"status": "succeeded", "duration_ms": duration, "pages": [{"engine": engine, "mean_score": score}]}


def test_empty_database_invents_nothing(client):
    body = client.get(URL).json()
    assert body["success_rate"] is None and body["durations"] == {"count": 0, "mean_ms": None, "median_ms": None, "p95_ms": None}
    assert body["completeness"]["mean_ratio"] is None and body["confidence"]["mean_score"] is None
    assert body["comparable_documents"] == 0 and body["events"] == [] and body["batches"] == []


def test_counts_match_records_and_engines_compare_on_the_same_documents(client, p7, isolated_app):
    first = upload(client, invoice_pdf())
    assert client.post(f"{BASE}/{first}/analyze-and-save").status_code == 200
    second = upload(client, invoice_pdf(total="150.00"))
    assert client.post(f"{BASE}/{second}/analyze-and-save").status_code == 200
    client.post(BATCHES, files=[("files", ("bad.pdf", b"not a pdf", "application/pdf"))],
                data={"document_type": "invoice", "supplier": "Comptoir Essai"})
    with isolated_app["sessions"]() as db:
        for document, engine, duration, score in ((first, "tesseract", 1000, 0.9), (first, "easyocr", 9000, 0.7),
                                                  (second, "tesseract", 2000, 0.8)):
            db.add(ExtractionResult(document_id=document, run_kind="reextraction", extraction_method=engine,
                                    extracted_text="x", extracted_fields={}, warnings=[],
                                    ocr_run=run(engine, duration, score)))
        db.commit()
    body = client.get(URL).json()
    assert body["documents_in_scope"] == 2 and body["completeness"]["invoices"] == 2
    assert body["completeness"]["complete"] == 2 and body["durations"]["count"] == 2
    tesseract, easyocr = body["engines"]
    assert tesseract["documents"] == 2 and tesseract["median_ms"] == 1500
    assert body["comparable_documents"] == 1
    assert tesseract["comparable"]["median_ms"] == 1000 and easyocr["comparable"]["median_ms"] == 9000
    assert body["rejected_at_intake"] == 1 and body["success_rate"] == 0.0 and body["batches"][0]["failed"] == 1
    assert {event["kind"] for event in body["events"]} == {"import"}


def test_filters_scope_the_figures(client, p7):
    upload(client, invoice_pdf())
    tomorrow = (date.today() + timedelta(days=2)).isoformat()
    assert client.get(URL, params={"date_from": tomorrow}).json()["documents_in_scope"] == 0
    assert client.get(URL, params={"supplier": "Autre"}).json()["documents_in_scope"] == 0
    assert client.get(URL, params={"supplier": "Comptoir Essai"}).json()["rejected_at_intake"] is None
    assert client.get(URL, params={"document_type": "delivery_note"}).json()["documents_in_scope"] == 0
    assert client.get(URL, params={"date_from": tomorrow, "date_to": "2020-01-01"}).status_code == 422


def test_percentile_uses_the_nearest_rank_and_route_is_classified():
    assert dashboard_service._p95(list(range(1, 101))) == 95 and dashboard_service._p95([7]) == 7
    assert rbac.classify("GET", "/dashboard/processing")[1] == "documents:read"


# --- agrégats métier côté serveur ----------------------------------------------------------------------------------

SUMMARY = "/api/v1/dashboard/summary"


def saved_invoice(db, number, total, currency, *, supplier="Alpha", read=None, status="pending", review=False,
                  days_ago=0, warnings=(), source="native", corrected=False):
    moment = datetime.now(timezone.utc) - timedelta(days=days_ago)
    document = Document(filename=f"{uuid4().hex}.pdf", document_type="invoice", supplier=supplier, created_at=moment)
    db.add(document)
    db.flush()
    invoice = Invoice(document_id=document.id, invoice_number=number, invoice_date=date(2026, 1, 1),
                      supplier_name=read or supplier, currency=currency,
                      subtotal_ht=None if total is None else Decimal(total), vat_amount=None if total is None else Decimal("0"),
                      total_ttc=None if total is None else Decimal(total), validation_status=status,
                      requires_review=review)
    db.add(invoice)
    db.flush()
    db.add(ExtractionResult(document_id=document.id, extraction_method="hybrid", extracted_text="x",
                            warnings=list(warnings),
                            extracted_fields={"verification": {"text_source": source, "withheld": []},
                                              "amounts_consistent": True, "warnings": list(warnings)}))
    if corrected:
        db.add(InvoiceCorrection(invoice_id=invoice.id, field_name="total_ttc", old_value="1.00",
                                 new_value=str(total), reason="relu", corrected_at=datetime.now(timezone.utc)))
    return document.id


@pytest.fixture
def records(isolated_app):
    with isolated_app["sessions"]() as db:
        saved_invoice(db, "F-1", "0.10", "EUR", status="approved")
        saved_invoice(db, "F-1", "0.10", "EUR")                                   # doublon du précédent
        saved_invoice(db, "F-2", "0.20", "EUR", review=True, source="ocr",
                      warnings=["Incohérence : HT + TVA différent du TTC."])
        saved_invoice(db, "F-3", "5.00", "MAD", supplier="Beta", read="Gamma SARL")   # fournisseur divergent
        saved_invoice(db, "F-4", "7.00", "MAD", supplier="Beta", days_ago=10, corrected=True,
                      warnings=["Incohérence : HT + TVA différent du TTC."])       # levée par la correction
        db.commit()


def test_summary_figures_currencies_and_anomaly_rules(client, records):
    body = client.get(SUMMARY).json()
    assert (body["documents"], body["invoices"], body["approved"], body["pending"]) == (5, 5, 1, 4)
    assert (body["needs_correction"], body["awaiting_approval"]) == (1, 3)
    assert body["amounts"]["billed"] == {"EUR": 40, "MAD": 1200} and body["amounts"]["approved"] == {"EUR": 10}
    found = body["anomalies"]
    # ANO.04 / ANO.28 : un ensemble de doublons compte UNE anomalie (et non une par document), lue dans le registre.
    assert (found["duplicates"], found["financial"]) == (1, 1)
    assert {item["name"]: item["value"] for item in found["by_kind"]} == {"duplicate": 1, "field": 1, "financial": 1}
    assert found["total"] == 3 and found["high"] == 2
    assert sum(point["documents"] for point in body["timeline"]["points"]) == 5


def test_summary_filters_by_currency_status_source_and_supplier(client, records):
    assert client.get(SUMMARY, params={"currency": "MAD"}).json()["documents"] == 2
    assert client.get(SUMMARY, params={"status": "approved"}).json()["amounts"]["billed"] == {"EUR": 10}
    assert client.get(SUMMARY, params={"source": "ocr"}).json()["documents"] == 1
    assert client.get(SUMMARY, params={"supplier": "Beta", "currency": "EUR"}).json()["documents"] == 0
    assert client.get(SUMMARY, params={"status": "autre"}).status_code == 422
    assert client.get(SUMMARY).json()["options"] == {"suppliers": ["Alpha", "Beta"], "currencies": ["EUR", "MAD"]}


def test_comparison_uses_the_previous_period_of_same_length_per_currency(client, records):
    today = date.today()
    recent = client.get(SUMMARY, params={"date_from": (today - timedelta(days=6)).isoformat(), "date_to": today.isoformat()}).json()
    assert recent["documents"] == 4
    assert recent["previous"]["documents"] == 1 and recent["previous"]["billed"] == {"MAD": 700}
    assert client.get(SUMMARY).json()["previous"] is None
    alone = client.get(SUMMARY, params={"date_from": today.isoformat(), "date_to": today.isoformat(), "supplier": "Alpha"}).json()
    assert alone["previous"] is None


def test_invoice_filters_hide_job_figures_instead_of_faking_them(client, p7):
    identifier = upload(client, invoice_pdf())
    assert client.post(f"{BASE}/{identifier}/analyze-and-save").status_code == 200
    body = client.get(URL, params={"currency": "EUR", "status": "pending"}).json()
    assert body["jobs"] is None and body["success_rate"] is None and body["batches"] == []
    assert body["documents_in_scope"] == 1 and body["completeness"]["invoices"] == 1
    assert client.get(URL, params={"currency": "MAD"}).json()["completeness"]["invoices"] == 0
    assert client.get(URL).json()["jobs"] is not None


def test_summary_is_reserved_to_invoice_readers_and_supplier_rule_matches_the_interface():
    assert rbac.classify("GET", "/dashboard/summary")[1] == "invoices:read"
    assert not dashboard_summary.supplier_diverges("Société Atlas", "ATLAS SARL")
    assert dashboard_summary.supplier_diverges("Atlas", "Menara") and not dashboard_summary.supplier_diverges("Atlas", None)
