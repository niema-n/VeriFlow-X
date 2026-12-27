"""Module Documents : preuves retrouvées, causes d'alerte regroupées, fournisseur tranché, seconde lecture évitée."""

import pytest
from PIL import Image
from sqlalchemy import select

from backend.app.models import Document, ExtractionResult, Invoice, InvoiceCorrection
from backend.app.services import document_analysis_service as analysis
from backend.app.services import export_service, extraction_run_service, value_location
from tests.test_p5_security import fast_hashing, login, secured  # noqa: F401


def words(*lines):
    """Lignes lues : un mot par élément, positions croissantes."""
    return [{"number": 1, "lines": [[{"text": text, "score": 0.9, "area": [i * 0.1, row * 0.1, i * 0.1 + 0.08, row * 0.1 + 0.05]}
                                     for i, text in enumerate(line.split())] for row, line in enumerate(lines)]}]


PAGES = words("Kestrel Office Co", "Peinture 9 606,34 8 800,54", "Montant HT 8 800,54 MAD", "TVA (20 %) 1 760,11 MAD",
              "Montant TTC 10 570,65 MAD", "Date facture : 02/04/2026")


def test_values_are_located_only_where_they_were_read():
    total = value_location.locate("total_ttc", "10570.65", PAGES)
    assert total["line"].startswith("Montant TTC") and total["raw"] == "10 570,65"
    # même montant sur une ligne d'article et sur la ligne HT : la ligne du total HT est retenue
    assert value_location.locate("subtotal_ht", "8800.54", PAGES)["line"].startswith("Montant HT")
    assert value_location.locate("supplier", "Kestrel Office Co", PAGES)["raw"] == "Kestrel Office Co"
    assert value_location.locate("invoice_date", "2026-04-02", PAGES)["raw"] == "02/04/2026"
    assert value_location.locate("currency", "MAD", PAGES)["line"].startswith("Montant TTC")
    assert value_location.locate("total_ttc", "999.99", PAGES) is None  # jamais de zone inventée
    assert value_location.locate("total_ttc", "606.34", words("A 606,34", "B 606,34")) is None  # ambigu : aucune


def test_rejected_amounts_are_reported_as_read_with_the_computed_gap():
    stored = {"currency": "MAD", "verification": {"fields": {
        "subtotal_ht": {"extracted": "8800.54"}, "vat_amount": {"extracted": "1760.11"}, "total_ttc": {"extracted": "10570.65"}}}}
    check = extraction_run_service.totals_check(stored)
    assert (check["expected_total_ttc"], check["gap"], check["consistent"]) == ("10560.65", "10.00", False)
    assert extraction_run_service.totals_check({"verification": {"fields": {}}}) is None


def test_one_cause_gives_one_alert():
    messages = [export_service.INCONSISTENT_TOTALS, "Champ ambigu ou invalide : subtotal_ht.",
                "Champ ambigu ou invalide : total_ttc.", "Champ ambigu ou invalide : supplier.",
                "Champs non détectés ou non fiables : customer, subtotal_ht, total_ttc."]
    assert export_service.merge_root_causes(messages) == [
        export_service.INCONSISTENT_TOTALS, "Champ ambigu ou invalide : supplier.",
        "Champs non détectés ou non fiables : customer."]
    assert export_service.merge_root_causes(messages[1:]) == messages[1:]  # sans incohérence, rien n'est masqué


def _invoice(sessions, entered="Kestrel Office Co", read="Menara Equipement", status="pending"):
    with sessions.begin() as db:
        document = Document(filename="a.pdf", supplier=entered, document_type="invoice", status="registered")
        db.add(document)
        db.flush()
        db.add(ExtractionResult(document_id=document.id, run_kind="analysis", extraction_method="hybrid", extracted_text="x",
                                extracted_fields={"supplier": read, "verification": {"fields": {"supplier": {"extracted": read}}}},
                                warnings=[]))
        invoice = Invoice(document_id=document.id, supplier_name=read, validation_status=status, requires_review=False)
        db.add(invoice)
        db.flush()
        return invoice.id


def test_supplier_divergence_is_decided_by_a_person_and_kept(secured):  # noqa: F811
    application, sessions = secured
    invoice_id = _invoice(sessions)
    operator = login(application, "operator")
    url = f"/api/v1/invoices/{invoice_id}/supplier-resolution"
    assert login(application, "auditor").post(url, json={"choice": "read", "reason": "r"}).status_code == 403
    assert operator.post(url, json={"choice": "read", "reason": "   "}).status_code == 422
    confirmed = operator.post(url, json={"choice": "read", "reason": "Lu en tête du document"})
    assert confirmed.status_code == 200, confirmed.text
    with sessions() as db:
        history = db.scalars(select(InvoiceCorrection).where(InvoiceCorrection.invoice_id == invoice_id)).all()
        assert [(h.old_value, h.new_value, h.corrected_by) for h in history] == [("Menara Equipement", "Menara Equipement", "operator")]
        record = next(r for r in export_service.build_records(db) if r["invoice_id"] == invoice_id)
    assert record["validation"]["supplier_confirmed"] is True
    changed = operator.post(url, json={"choice": "entered", "reason": "Le nom saisi est le bon"})
    assert changed.status_code == 200 and changed.json()["changed"] is True
    with sessions() as db:
        assert db.get(Invoice, invoice_id).supplier_name == "Kestrel Office Co"
    approved = _invoice(sessions, status="approved")
    assert operator.post(f"/api/v1/invoices/{approved}/supplier-resolution", json={"choice": "read", "reason": "r"}).status_code == 409


def _fields(**override):
    report = {name: {"extracted": value, "reasons": ["ocr_amount_amounts_inconsistent"]} for name, value in
              (("subtotal_ht", "8800.54"), ("vat_amount", "1760.11"), ("total_ttc", "10570.65"))}
    fields = {"invoice_number": "A", "invoice_date": "2026-04-02", "supplier": "S", "customer": "C", "currency": "MAD",
              "subtotal_ht": None, "vat_amount": None, "total_ttc": None, "verification": {"fields": report},
              "controls": {"lines_sum": {"calculated": "8800.54"}}}
    return fields | override


@pytest.fixture
def printed(monkeypatch):
    pages = [{"number": 1, "method": "tesseract", "width": 1000, "height": 1000, "transform": {}, "turned_size": [1000, 1000],
              "lines": [[{"text": text, "conf": 0.95, "box": [i * 60, row * 40, i * 60 + 50, row * 40 + 20]}
                         for i, text in enumerate(line.split())]
                        for row, line in enumerate(("Montant HT 8 800,54", "TVA 1 760,11", "Montant TTC 10 570,65"))]}]
    readings = iter(["8 800,54", "1 760,11", "10 570,65"])
    monkeypatch.setattr(analysis.representation, "_run_tesseract", lambda image, arguments: next(readings))
    return pages, {1: Image.new("RGB", (1000, 1000), "white")}


def test_second_ocr_is_skipped_only_when_the_gap_is_really_printed(printed, monkeypatch):
    pages, images = printed
    assert analysis.printed_inconsistency(_fields(), pages, images) is True
    assert analysis.printed_inconsistency(_fields(supplier=None), pages, images) is False  # autre champ à lire
    assert analysis.printed_inconsistency(_fields(controls={"lines_sum": None}), pages, images) is False  # HT non recoupé
    monkeypatch.setattr(analysis.representation, "_run_tesseract", lambda image, arguments: "10 560,65")
    assert analysis.printed_inconsistency(_fields(), pages, images) is False  # la relecture diffère : on relit tout


def test_easyocr_runs_one_at_a_time_across_processes(tmp_path, monkeypatch):
    fcntl = pytest.importorskip("fcntl")  # verrou de fichier : présent dans l'image Linux
    from backend.app.core.config import settings
    from backend.app.services import ocr_service

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    with ocr_service.easyocr_slot():
        with open(tmp_path / ".easyocr.lock", "a") as other, pytest.raises(BlockingIOError):
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with open(tmp_path / ".easyocr.lock", "a") as other:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)  # libéré après la lecture
