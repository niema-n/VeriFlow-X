"""C1 : cohérence entre lignes A2 enregistrées et rapprochement B2. SQLite isolé, PDF synthétiques uniquement."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select, update

from backend.app.models import Document, Invoice, InvoiceCorrection, InvoiceItem
from backend.app.schemas.invoice_correction import InvoiceCorrectionRequest
from backend.app.services import matching_source_service as source_service
from backend.app.services.invoice_correction_service import correct_invoice
from backend.app.services.invoice_line_item_service import save_invoice_line_items
from backend.app.services.line_item_extraction_service import extract_line_items
from test_invoice_line_items_a2 import register_invoice
from test_line_item_extraction import scanned_pdf
from test_matching_b2 import (  # noqa: F401  (local_app, local : fixtures)
    GOOD_DN,
    GOOD_INVOICE,
    dn_pdf,
    invoice_pdf,
    local,
    local_app,
    po_pdf,
    snapshot,
    upload,
)


URL = "/api/v1/matching/preview"


@pytest.fixture
def docs(local):
    return {"invoice_document_id": upload(local, invoice_pdf(GOOD_INVOICE, "38,00 EUR"), "invoice"),
            "purchase_order_document_id": upload(local, po_pdf(), "purchase_order"),
            "delivery_note_document_ids": [upload(local, dn_pdf(GOOD_DN), "delivery_note")]}


def path_of(isolated_app, document_id) -> Path:
    with isolated_app["sessions"]() as db:
        return isolated_app["storage"] / db.get(Document, document_id).filename


def register(isolated_app, document_id, **values):
    return register_invoice(isolated_app["sessions"], document_id, subtotal_ht=Decimal("38.00"),
                            vat_amount=Decimal("7.60"), total_ttc=Decimal("45.60"), **values)


def save_lines(isolated_app, document_id):
    with isolated_app["sessions"]() as db:
        result = save_invoice_line_items(db, document_id, extract_line_items(path_of(isolated_app, document_id)))
    assert result["status"] == "saved", result
    return result


def preview(local, selection):
    response = local.post(URL, json=selection)
    assert response.status_code == 200, response.text
    return response.json()


def statuses(body):
    return [line["status"] for line in body["lines"]]


def set_invoice(isolated_app, invoice_id, **values):
    with isolated_app["sessions"].begin() as db:
        db.execute(update(Invoice).where(Invoice.id == invoice_id).values(**values))


def correct(isolated_app, invoice_id, field, value):
    with isolated_app["sessions"]() as db:
        return correct_invoice(db, invoice_id, InvoiceCorrectionRequest(field_name=field, new_value=value,
                                                                        reason="Correction synthétique de test"))


# --- Sélection de la source ------------------------------------------------------------------------------------

def test_unregistered_invoice_uses_temporary_a1_extraction(local, isolated_app, docs):
    before = snapshot(isolated_app["sessions"])
    body = preview(local, docs)
    source = body["invoice_source"]
    assert source["provenance"] == "a1_extraction_temporary" and source["invoice_id"] is None
    assert any("provenance provisoire" in n for n in source["notes"])
    assert any("multi-factures" in n for n in source["notes"])
    assert {l["invoice_line"]["provenance"] for l in body["lines"]} == {"a1_extraction_temporary"}
    assert body["status"] == "consistent" and body["financial_approval"] is False
    assert snapshot(isolated_app["sessions"]) == before


def test_registered_invoice_without_saved_lines_stays_temporary(local, isolated_app, docs):
    invoice_id = register(isolated_app, docs["invoice_document_id"])
    body = preview(local, docs)
    source = body["invoice_source"]
    assert (source["provenance"], source["invoice_id"], source["saved_line_count"]) == \
        ("a1_extraction_temporary", invoice_id, 0)
    assert source["validation_status"] == "pending" and body["status"] == "consistent"


def test_saved_a2_lines_are_the_matching_source(local, isolated_app, docs, capsys):
    invoice_id = register(isolated_app, docs["invoice_document_id"])
    save_lines(isolated_app, docs["invoice_document_id"])
    with isolated_app["sessions"]() as db:
        item_ids = list(db.scalars(select(InvoiceItem.id).where(InvoiceItem.invoice_id == invoice_id)
                                   .order_by(InvoiceItem.line_number)))
    before = snapshot(isolated_app["sessions"])
    body = preview(local, docs)
    source = body["invoice_source"]
    assert source["provenance"] == "persisted_a2" and source["saved_line_count"] == 2
    assert source["current_extraction"] == {"status": "complete", "consistency": "identical", "differences": []}
    assert source["snapshot"]["stable"] is True and source["files_unchanged"] is True
    assert source["blocking"] == [] and source["review"] == []
    assert [l["invoice_line"]["id"] for l in body["lines"]] == item_ids
    assert [l["invoice_line"]["quantity"] for l in body["lines"]] == ["250.000", "200.000"]  # Decimal NUMERIC(18,3)
    assert statuses(body) == ["matched", "matched"] and body["status"] == "consistent"
    assert body["lines"][1]["checks"]["delivered_vs_ordered"]["status"] == "partial"  # partielle ≠ anomalie
    assert body["financial_approval"] is False and body["automatic_decision"] is None
    assert snapshot(isolated_app["sessions"]) == before  # aucune écriture, validation_status inchangé
    with capsys.disabled():
        excerpt = {"status": body["status"], "financial_approval": body["financial_approval"],
                   "invoice_source": {k: source[k] for k in ("provenance", "invoice_id", "validation_status",
                                                             "saved_line_count", "current_extraction", "snapshot",
                                                             "files_unchanged", "blocking")},
                   "lines[0]": {k: body["lines"][0][k] for k in ("invoice_line", "match_method", "quantities",
                                                                 "status", "requires_review")}}
        excerpt["lines[0]"]["invoice_line"] = {k: v for k, v in excerpt["lines[0]"]["invoice_line"].items()
                                               if k != "source"}
        print("\nPREUVE C1 (HTTP, InvoiceItem enregistrés)", json.dumps(excerpt, ensure_ascii=False, indent=1))


def test_a1_and_a2_sources_give_the_same_decisions(local, isolated_app, docs):
    register(isolated_app, docs["invoice_document_id"])
    temporary = preview(local, docs)
    save_lines(isolated_app, docs["invoice_document_id"])
    persisted = preview(local, docs)
    assert (temporary["invoice_source"]["provenance"], persisted["invoice_source"]["provenance"]) == \
        ("a1_extraction_temporary", "persisted_a2")
    assert statuses(temporary) == statuses(persisted) and temporary["status"] == persisted["status"]
    for a, b in zip(temporary["lines"], persisted["lines"]):
        assert {k: Decimal(v) for k, v in a["quantities"].items()} == {k: Decimal(v) for k, v in b["quantities"].items()}
        assert {k: c["status"] for k, c in a["checks"].items()} == {k: c["status"] for k, c in b["checks"].items()}


# --- Divergences -----------------------------------------------------------------------------------------------

def test_divergent_saved_lines_block_confirmation(local, isolated_app, docs):
    invoice_id = register(isolated_app, docs["invoice_document_id"])
    save_lines(isolated_app, docs["invoice_document_id"])
    with isolated_app["sessions"].begin() as db:  # données enregistrées différentes du PDF (simulation)
        db.execute(update(InvoiceItem).where(InvoiceItem.invoice_id == invoice_id, InvoiceItem.line_number == 1)
                   .values(quantity=Decimal("240"), line_total=Decimal("28.80")))
    set_invoice(isolated_app, invoice_id, subtotal_ht=Decimal("36.80"))
    before = snapshot(isolated_app["sessions"])
    body = preview(local, docs)
    current = body["invoice_source"]["current_extraction"]
    assert current["consistency"] == "divergent"
    assert {"line_number": 1, "field": "quantity", "saved": "240.000", "current": "250"} in current["differences"]
    assert {"line_number": 1, "field": "line_total", "saved": "28.80", "current": "30.00"} in current["differences"]
    assert body["status"] == "blocked" and "matched" not in statuses(body)
    assert body["lines"][0]["invoice_line"]["quantity"] == "240.000"  # source enregistrée, jamais remplacée
    assert any(a["code"] == "invoice_source_blocking" for a in body["anomalies"])
    assert snapshot(isolated_app["sessions"]) == before  # divergence signalée, rien n'est réécrit


def test_replaced_pdf_is_detected_as_divergence(local, isolated_app, docs):
    register(isolated_app, docs["invoice_document_id"])
    save_lines(isolated_app, docs["invoice_document_id"])
    other = [["A-100", "Vis inox M6 x 20", "240", "0,12", "28,80"], ["B-220", "Rondelle plate", "200", "0,04", "8,00"]]
    path_of(isolated_app, docs["invoice_document_id"]).write_bytes(invoice_pdf(other, "36,80 EUR"))
    body = preview(local, docs)
    assert body["invoice_source"]["current_extraction"]["consistency"] == "divergent"
    assert body["status"] == "blocked" and "matched" not in statuses(body)


def test_unreadable_current_pdf_blocks_confirmation(local, isolated_app, docs):
    register(isolated_app, docs["invoice_document_id"])
    save_lines(isolated_app, docs["invoice_document_id"])
    path_of(isolated_app, docs["invoice_document_id"]).write_bytes(scanned_pdf())
    body = preview(local, docs)
    assert body["invoice_source"]["current_extraction"]["consistency"] == "unavailable"
    assert body["status"] == "blocked" and "matched" not in statuses(body)
    assert body["invoice_source"]["saved_line_count"] == 2  # les lignes enregistrées restent la source affichée


def test_extraction_crash_with_saved_lines_blocks(local, isolated_app, docs, monkeypatch):
    register(isolated_app, docs["invoice_document_id"])
    save_lines(isolated_app, docs["invoice_document_id"])

    def crash(_path):
        raise RuntimeError("panne simulée")
    monkeypatch.setattr(source_service, "_extract_invoice", crash)
    body = preview(local, docs)
    assert body["invoice_source"]["current_extraction"]["consistency"] == "unavailable"
    assert body["status"] == "blocked"


# --- Corrections humaines et statut de validation --------------------------------------------------------------

def test_human_currency_correction_is_not_ignored(local, isolated_app, docs):
    invoice_id = register(isolated_app, docs["invoice_document_id"])
    save_lines(isolated_app, docs["invoice_document_id"])
    assert correct(isolated_app, invoice_id, "currency", "MAD").changed is True
    body = preview(local, docs)
    source = body["invoice_source"]
    assert [c["field_name"] for c in source["corrections"]] == ["currency"]
    assert any("Corrections humaines" in n for n in source["notes"])
    assert body["lines"][0]["checks"]["currency"] == {"status": "discrepancy", "reason": "Devises différentes.",
                                                       "invoice": "MAD", "order": "EUR"}
    assert body["status"] == "discrepancies" and "matched" not in statuses(body)
    with isolated_app["sessions"]() as db:
        assert db.get(Invoice, invoice_id).currency == "MAD"  # correction préservée


def test_human_subtotal_correction_disagreeing_with_lines_requires_review(local, isolated_app, docs):
    invoice_id = register(isolated_app, docs["invoice_document_id"])
    save_lines(isolated_app, docs["invoice_document_id"])
    correct(isolated_app, invoice_id, "subtotal_ht", "40.00")
    body = preview(local, docs)
    assert any("Total HT enregistré" in r for r in body["invoice_source"]["review"])
    assert body["summary"]["arithmetic"]["invoice"] == "mismatch"
    assert "matched" not in statuses(body) and body["status"] == "review_required"
    with isolated_app["sessions"]() as db:
        assert db.scalar(select(InvoiceCorrection.new_value).where(InvoiceCorrection.invoice_id == invoice_id)) == "40.00"


def test_correction_on_unsaved_invoice_also_prevails(local, isolated_app, docs):
    invoice_id = register(isolated_app, docs["invoice_document_id"])
    correct(isolated_app, invoice_id, "currency", "MAD")
    body = preview(local, docs)
    assert body["invoice_source"]["provenance"] == "a1_extraction_temporary"
    assert body["lines"][0]["checks"]["currency"]["invoice"] == "MAD" and "matched" not in statuses(body)


@pytest.mark.parametrize("validation", ["pending", "approved", "rejected"])
def test_validation_status_is_reported_never_changed(local, isolated_app, docs, validation):
    invoice_id = register(isolated_app, docs["invoice_document_id"])
    save_lines(isolated_app, docs["invoice_document_id"])
    set_invoice(isolated_app, invoice_id, validation_status=validation)
    before = snapshot(isolated_app["sessions"])
    body = preview(local, docs)
    assert body["invoice_source"]["validation_status"] == validation and body["financial_approval"] is False
    if validation == "rejected":
        assert "matched" not in statuses(body) and body["status"] == "review_required"
    else:
        assert statuses(body) == ["matched", "matched"] and body["status"] == "consistent"
    if validation == "approved":
        assert any("n'est pas une approbation" in n for n in body["invoice_source"]["notes"])
    assert snapshot(isolated_app["sessions"]) == before


# --- Données manquantes, ambiguës, concurrence -----------------------------------------------------------------

def item(**values):
    base = {"id": 7, "line_number": 1, "reference": "A-100", "description": "Vis", "quantity": Decimal("2.000"),
            "unit": None, "unit_price": Decimal("1.50"), "discount_percent": None, "line_total": Decimal("3.00"),
            "vat_rate": None, "vat_amount": None, "confidence": "high", "extraction_version": "A1.1", "source": None}
    return {**base, **values}


def test_adapter_keeps_nulls_and_decimals():
    line = source_service.item_to_line(item())
    assert (line["quantity"], line["unit_price"], line["line_total"]) == ("2.000", "1.50", "3.00")
    assert line["discount_percent"] is None and line["unit"] is None and line["vat_rate"] is None
    assert line["checks"]["arithmetic"]["status"] == "ok" and line["confidence"] == "high"
    missing = source_service.item_to_line(item(quantity=None))
    assert missing["quantity"] is None and missing["confidence"] == "medium"  # jamais remplacée par zéro
    wrong = source_service.item_to_line(item(line_total=Decimal("3.10")))
    assert wrong["confidence"] == "low" and wrong["issues"] == ["arithmetic_mismatch"]
    legacy = source_service.item_to_line(item(confidence=None, extraction_version=None))
    assert legacy["confidence"] is None  # ligne antérieure à A2 : jamais présumée fiable


def test_ambiguous_order_reference_on_invoice(local, isolated_app):
    from test_line_item_extraction import Builder
    from test_matching_b2 import INVOICE_COLUMNS
    builder = Builder()
    for text in ("FACTURE N° F-2026-0311", "Votre commande N° BC-2026-0142", "Commande N° BC-2026-0999"):
        builder.text(text)
    builder.y += 10
    builder.table(INVOICE_COLUMNS, GOOD_INVOICE)
    builder.totals([("Total HT", "38,00 EUR")], x_label=320, x_right=470)
    selection = {"invoice_document_id": upload(local, builder.bytes(), "invoice"),
                 "purchase_order_document_id": upload(local, po_pdf(), "purchase_order"),
                 "delivery_note_document_ids": [upload(local, dn_pdf(GOOD_DN), "delivery_note")]}
    body = preview(local, selection)
    assert body["documents"][0]["link"] == "ambiguous" and "matched" not in statuses(body)


def test_concurrent_modification_during_analysis_blocks(local, isolated_app, docs, monkeypatch):
    invoice_id = register(isolated_app, docs["invoice_document_id"])
    save_lines(isolated_app, docs["invoice_document_id"])
    real = source_service._extract_invoice

    def concurrent(path):  # une correction validée par un autre utilisateur pendant l'analyse
        correct(isolated_app, invoice_id, "supplier_name", "Atelier modifié")
        return real(path)
    monkeypatch.setattr(source_service, "_extract_invoice", concurrent)
    body = preview(local, docs)
    assert body["invoice_source"]["snapshot"]["stable"] is False
    assert body["status"] == "blocked" and "matched" not in statuses(body)
    with isolated_app["sessions"]() as db:  # seule l'écriture concurrente simulée existe
        assert db.scalar(select(InvoiceCorrection.field_name)) == "supplier_name"
        assert db.get(Invoice, invoice_id).validation_status == "pending"


def test_file_modified_during_analysis_blocks(local, isolated_app, docs, monkeypatch):
    real = source_service._extract_invoice
    order_path = path_of(isolated_app, docs["purchase_order_document_id"])

    def swap(path):
        order_path.write_bytes(po_pdf()[:-1] + b"\n")  # contenu différent, octet de fin modifié
        return real(path)
    monkeypatch.setattr(source_service, "_extract_invoice", swap)
    body = preview(local, docs)
    assert body["invoice_source"]["files_unchanged"] is False and body["status"] == "blocked"


def test_source_service_is_read_only_and_decimal_only():
    text = Path(source_service.__file__).read_text(encoding="utf-8")
    assert "float(" not in text
    assert "from sqlalchemy import select\n" in text  # ni insert, ni update, ni delete importés
    for forbidden in (".add(", ".add_all(", ".commit(", ".delete(", ".merge(", ".flush(", ".execute("):
        assert forbidden not in text, forbidden
