"""P1.14 : export CSV/JSON : contenu, provenance, anomalies, règles d'accès et injection de formules."""

import csv
import io
import json
import zipfile
from datetime import date, datetime
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.api.routes import exports
from backend.app.core.config import settings
from backend.app.db.database import get_db
from backend.app.main import app
from backend.app.models import Document, ExtractionResult, Invoice, InvoiceCorrection
from backend.app.services import export_service as service


def seed(sessions, supplier="Fournisseur Test"):
    with sessions.begin() as db:
        db.add(Document(id=101, filename="=cmd|' /C calc'!A0.pdf", document_type="invoice", supplier="M"))
        db.flush()
        db.add(Invoice(id=501, document_id=101, invoice_number="+SUM(1+1)", invoice_date=date(2026, 1, 1), supplier_name=supplier,
                       customer_name="@Client", subtotal_ht=Decimal("100.00"), vat_amount=Decimal("-20.00"), total_ttc=Decimal("80.00"),
                       currency="EUR", requires_review=True, validation_status="pending"))
        db.add(ExtractionResult(id=601, document_id=101, extraction_method="hybrid", extracted_text="x",
                                extracted_fields={"amounts_consistent": False, "verification": {"text_source": "ocr", "withheld": ["invoice_date"]},
                                                  "provenance": {"pages": [{"page_number": 1, "method": "tesseract", "ocr_engine": "tesseract"}]}},
                                warnings=["Incohérence : HT + TVA différent du TTC.", "Champ ambigu ou invalide : invoice_date."]))
        db.add(InvoiceCorrection(invoice_id=501, field_name="total_ttc", old_value="110.00", new_value="80.00", reason="saisie", corrected_by="relecteur",
                                 corrected_at=datetime(2026, 12, 22, 10, 0)))


@pytest.fixture
def export_client(isolated_app, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "local")
    monkeypatch.setattr(settings, "ENABLE_LOCAL_INVOICE_CORRECTIONS", True)
    seed(isolated_app["sessions"])
    local = FastAPI()
    local.include_router(exports.router, prefix="/api/v1")
    local.dependency_overrides[get_db] = app.dependency_overrides[get_db]
    with TestClient(local, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        yield client


def test_json_export_carries_fields_status_provenance_anomalies_and_corrections(export_client):
    body = export_client.get("/api/v1/exports/invoices.json").json()
    assert body["schema_version"] == "veriflow-export-1" and body["count"] == 1
    r = body["invoices"][0]
    assert r["fields"]["total_ttc"] == "80.00" and r["fields"]["currency"] == "EUR"
    assert r["validation"]["status"] == "pending" and r["validation"]["human_corrections"][0]["reason"] == "saisie"
    assert r["provenance"]["text_source"] == "ocr" and r["provenance"]["ocr_engines"] == ["tesseract"]
    assert r["provenance"]["withheld_fields"] == ["invoice_date"] and len(r["anomalies"]) == 2


def test_csv_neutralises_formulas_in_every_text_cell(export_client):
    response = export_client.get("/api/v1/exports/invoices.csv")
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"] and response.headers["cache-control"] == "no-store"
    rows = list(csv.DictReader(io.StringIO(response.text.lstrip("\ufeff"))))
    row = rows[0]
    assert row["filename"].startswith("'=") and row["invoice_number"] == "'+SUM(1+1)" and row["customer"] == "'@Client"
    assert row["vat_amount"] == "-20.00"  # montant numérique formaté par l'application : non préfixé
    assert row["ocr_engines"] == "tesseract" and "invoice_date" in row["withheld_fields"] and row["corrections_count"] == "1"
    for name, cell in row.items():
        if name not in {"vat_amount"} and cell and cell[0] in "=+-@\t\r":
            pytest.fail(f"formula trigger left in {name}: {cell!r}")


def test_xlsx_download_is_a_valid_workbook_with_invoice_and_line_sheets(export_client):
    response = export_client.get("/api/v1/exports/invoices.xlsx")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert "attachment" in response.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as workbook:
        assert "xl/worksheets/sheet1.xml" in workbook.namelist()
        assert "xl/worksheets/sheet2.xml" in workbook.namelist()
        assert "Factures" in workbook.read("xl/workbook.xml").decode()
        assert "Lignes" in workbook.read("xl/workbook.xml").decode()


def test_status_filter_and_validation(export_client):
    assert export_client.get("/api/v1/exports/invoices.json?status=approved").json()["count"] == 0
    assert export_client.get("/api/v1/exports/invoices.json?status=hacked").status_code == 422
    assert export_client.get("/api/v1/exports/invoices.csv?limit=0").status_code == 422


def test_export_is_hidden_without_the_local_flag(isolated_app, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "local")
    monkeypatch.setattr(settings, "ENABLE_LOCAL_INVOICE_CORRECTIONS", False)
    local = FastAPI()
    local.include_router(exports.router, prefix="/api/v1")
    local.dependency_overrides[get_db] = app.dependency_overrides[get_db]
    with TestClient(local, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        assert client.get("/api/v1/exports/invoices.json").status_code == 404


def test_export_refuses_non_local_callers_and_proxies(isolated_app, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "local")
    monkeypatch.setattr(settings, "ENABLE_LOCAL_INVOICE_CORRECTIONS", True)
    local = FastAPI()
    local.include_router(exports.router, prefix="/api/v1")
    local.dependency_overrides[get_db] = app.dependency_overrides[get_db]
    with TestClient(local, base_url="http://127.0.0.1", client=("203.0.113.9", 50000)) as remote:
        assert remote.get("/api/v1/exports/invoices.csv").status_code == 404
    with TestClient(local, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        assert client.get("/api/v1/exports/invoices.csv", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 404


def test_export_route_is_absent_from_the_default_application():
    exposed = [path for path in app.openapi()["paths"] if "/exports/" in path]
    assert not exposed or (settings.APP_ENV == "local" and settings.ENABLE_LOCAL_INVOICE_CORRECTIONS)


@pytest.mark.parametrize("value,expected", [("=1+1", "'=1+1"), ("+1", "'+1"), ("-1", "'-1"), ("@x", "'@x"), ("\tx", "'\tx"), ("\rx", "'\rx"),
                                            ("normal", "normal"), (None, ""), ("1=1", "1=1")])
def test_safe_cell(value, expected):
    assert service.safe_cell(value) == expected


def test_export_is_read_only(export_client, isolated_app):
    before = export_client.get("/api/v1/exports/invoices.json").json()["invoices"]
    export_client.get("/api/v1/exports/invoices.csv")
    assert export_client.get("/api/v1/exports/invoices.json").json()["invoices"] == before
    assert export_client.post("/api/v1/exports/invoices.json").status_code == 405
