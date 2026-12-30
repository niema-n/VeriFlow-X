"""P1.5 — garde-fous sur les champs extraits.

Les cas « benchmark » reprennent tels quels les extraits de texte des erreurs mesurées en Phase 0
(Invoice Extraction Benchmark v1, CC-BY-4.0, © 2026 InvoiceParser Pro) : voir docs/v2/p15.
"""
import copy
import io

import pymupdf
import pytest
from PIL import Image
from sqlalchemy import select

from backend.app.models.extraction_result import ExtractionResult
from backend.app.models.invoice import Invoice
from backend.app.services.field_extraction_service import extract_invoice_fields
from backend.app.services.field_verification_service import (
    currency_evidence,
    verify_extraction_fields,
    verify_invoice_fields,
)

FRENCH = """Facture #TEST-42
Date de facture: 02/03/2026
Fournisseur: Atelier Exemple
Client: Societe Demo
Total HT: 10.10 MAD
TVA: 2.02 MAD
Total TTC: 12.12 MAD
"""


def fields(**values):
    base = dict.fromkeys(("invoice_number", "invoice_date", "supplier", "customer",
                          "subtotal_ht", "vat_amount", "total_ttc", "currency"))
    base.update(amounts_consistent=None, warnings=[], requires_review=False)
    base.update(values)
    return base


def status(result, name):
    return result["verification"]["fields"][name]["status"]


# --- Cas nominaux historiques : aucune régression ---------------------------------------------

@pytest.mark.parametrize("ocr", [False, True])
def test_french_nominal_invoice_is_unchanged(ocr):
    extracted = extract_invoice_fields(FRENCH)
    verified = verify_invoice_fields(extracted, FRENCH, ocr_used=ocr)
    for name in ("invoice_number", "invoice_date", "supplier", "customer",
                 "subtotal_ht", "vat_amount", "total_ttc", "currency", "amounts_consistent"):
        assert verified[name] == extracted[name]
    assert verified["requires_review"] is False and verified["warnings"] == []
    assert verified["verification"]["withheld"] == []
    assert {status(verified, n) for n in ("subtotal_ht", "vat_amount", "total_ttc")} == {"verified"}
    assert status(verified, "invoice_date") == "accepted"


def test_input_is_not_mutated_and_no_approval_key_is_added():
    original = fields(invoice_date="2024-12-03", warnings=["x"], requires_review=True)
    snapshot = copy.deepcopy(original)
    verified = verify_invoice_fields(original, "Date: 03/12/2024", ocr_used=False)
    assert original == snapshot
    assert not {"validation_status", "financial_approval", "approved"} & set(verified)


# --- Dates -----------------------------------------------------------------------------------

def test_us_date_from_benchmark_is_withheld_with_raw_value_kept():
    # ieb-v1/clean-us-clean-simple : attendu 2024-03-12, V1 affirmait 2024-12-03.
    text = "INVOICE\nDate:                 03/12/2024\nBill To"
    verified = verify_invoice_fields(fields(invoice_date="2024-12-03"), text, ocr_used=False)
    assert verified["invoice_date"] is None
    report = verified["verification"]["fields"]["invoice_date"]
    assert report == {**report, "status": "withheld", "extracted": "2024-12-03",
                      "reasons": ["ambiguous_day_month"]}
    assert "Champ ambigu ou invalide : invoice_date." in verified["warnings"]
    assert verified["requires_review"] is True


@pytest.mark.parametrize("text", [
    "Date de facture : 05/03/2026",               # libellé français
    "Date: 05/03/2026\nTVA 20 %",                  # marqueur français dans le document
    "Date: 05/03/2026\nDue: 25/03/2026",           # preuve JJ/MM dans le même document
    "Date: 15/03/2026",                            # jour > 12 : non ambigu
    "Date: 04/04/2026",                            # jour = mois : non ambigu
    "Invoice date: 2026-03-05",                    # ISO
])
def test_unambiguous_or_supported_dates_are_accepted(text):
    verified = verify_invoice_fields(fields(invoice_date="2026-03-05"), text, ocr_used=False)
    assert verified["invoice_date"] == "2026-03-05"
    assert status(verified, "invoice_date") == "accepted"


def test_document_writing_month_first_contradicts_day_first_reading():
    text = "Date: 03/04/2026\nDue date: 04/30/2026\nTVA"
    verified = verify_invoice_fields(fields(invoice_date="2026-04-03"), text, ocr_used=False)
    assert verified["invoice_date"] is None
    assert verified["verification"]["fields"]["invoice_date"]["reasons"] == ["date_order_contradicted"]


def test_ocr_paragraph_with_several_dates_is_withheld():
    # ieb-v1/photo-perspective-moderate : libellés et valeurs intervertis par le mode paragraphe.
    text = "INVOICE 1N0084778 Invoice Number: 02/08/2025 Date: 16/08/2025 Due Date: PO-41258"
    verified = verify_invoice_fields(fields(invoice_date="2025-08-16"), text, ocr_used=True)
    assert verified["invoice_date"] is None
    assert "ocr_multiple_dates" in verified["verification"]["fields"]["invoice_date"]["reasons"]
    native = verify_invoice_fields(fields(invoice_date="2025-08-16"), text, ocr_used=False)
    assert native["invoice_date"] == "2025-08-16"


def test_ocr_confusable_invoice_character_is_retained_as_evidence_only():
    text = "Invoice No:\nINV8O591\nPO: AB-73"
    payload = fields(invoice_number="INV8O591")
    verified = verify_invoice_fields(payload, text, ocr_used=True)
    number = verified["verification"]["fields"]["invoice_number"]
    assert verified["invoice_number"] is None
    assert number["reasons"] == ["ocr_confusable_character_in_number"]
    assert number["extracted"] == "INV8O591"
    assert number["evidence"]["candidates"][0]["value_line"] == 2
    assert verify_invoice_fields(payload, text, ocr_used=False)["invoice_number"] == "INV8O591"


# --- Devises ---------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    # ieb-v1/currency-multi-line-zar : un EUR sur une ligne, facture en ZAR.
    "Origin handling        EUR    341,75   20,0100\nTotal due ZAR 9 120,00\nUSD 1 = ZAR 18,20",
    # ieb-v1/currency-dual-eur-nad-2 : « Currency: EUR » mais montant payable en NAD.
    "Currency:   EUR\nSubtotal  € 162.48\nAmount payable NAD 3 012,55",
    # ieb-v1/photo-orientation-moderate : OCR d'une photo tournée, « $ » présent.
    "97'/EZ'$ 88*828'€$ Junowv €l'€O€",
])
def test_currency_with_another_currency_present_is_withheld(text):
    verified = verify_invoice_fields(fields(currency="EUR"), text, ocr_used=False)
    assert verified["currency"] is None
    assert verified["verification"]["fields"]["currency"]["reasons"] == ["other_currency_present"]
    assert "Champ ambigu ou invalide : currency." in verified["warnings"]


@pytest.mark.parametrize("currency,text", [
    ("EUR", "Total TTC : 45,60 EUR\nSoit 45,60 €"),
    ("MAD", "Total TTC : 120,00 MAD\nArrêtée à la somme de 120 DH"),
    ("EUR", "Total : 10 EUR — le mad hatter, cad le chapelier"),  # mots en minuscules ignorés
])
def test_single_currency_with_aliases_is_accepted(currency, text):
    verified = verify_invoice_fields(fields(currency=currency), text, ocr_used=False)
    assert verified["currency"] == currency
    assert status(verified, "currency") == "accepted"


def test_ambiguous_or_multiple_currencies_are_reported_without_being_asserted():
    # GEN.01/11 : toute devise ISO 4217 est prise en charge ; reste signalé ce qui ne peut pas être tranché.
    for text, found, reason in (("Total due: $ 1,250.00", ["$"], "ambiguous_currency_symbol"),
                                ("Total: 10 USD, soit 9 EUR", ["EUR", "USD"], "multiple_currencies")):
        verified = verify_invoice_fields(fields(), text, ocr_used=False)
        assert verified["currency"] is None
        report = verified["verification"]["fields"]["currency"]
        assert report["status"] == "absent" and report["reasons"] == [reason]
        assert report["evidence"]["found"] == found


def test_currency_evidence_normalises_aliases():
    assert currency_evidence("120 DH, 120 DHS, 120 MAD") == ["MAD"]
    assert currency_evidence("€ 10 et 10 EUR, £ 3") == ["EUR", "GBP"]


# --- Montants --------------------------------------------------------------------------------

def test_isolated_ocr_total_with_symbol_read_as_digit_is_withheld():
    # ieb-v1/photo-low-res-mild : « $15,104.64 » lu « 515,104.64 ».
    verified = verify_invoice_fields(fields(total_ttc="515104.64"), "TOTAL\n515,104.64", ocr_used=True)
    assert verified["total_ttc"] is None
    report = verified["verification"]["fields"]["total_ttc"]
    assert report["status"] == "withheld" and report["extracted"] == "515104.64"
    assert report["reasons"] == ["ocr_amount_not_corroborated"]
    assert "Champ ambigu ou invalide : total_ttc." in verified["warnings"]


def test_ocr_triple_broken_by_symbol_digits_is_withheld_entirely():
    # Les trois montants portent le « $ » lu « 5 » : la somme ne tombe plus juste.
    extracted = fields(subtotal_ht="513873.38", vat_amount="51231.26", total_ttc="515104.64",
                       currency="EUR", amounts_consistent=False,
                       warnings=["Incohérence : HT + TVA différent du TTC."], requires_review=True)
    verified = verify_invoice_fields(extracted, "", ocr_used=True)
    assert [verified[n] for n in ("subtotal_ht", "vat_amount", "total_ttc")] == [None, None, None]
    assert {status(verified, n) for n in ("subtotal_ht", "vat_amount", "total_ttc")} == {"withheld"}
    assert verified["amounts_consistent"] is None
    assert "Incohérence : HT + TVA différent du TTC." in verified["warnings"]


def test_native_isolated_total_is_kept_but_never_verified():
    # Phase 0 : 3 TTC natifs isolés étaient justes ; ils restent visibles mais « unverified ».
    verified = verify_invoice_fields(fields(total_ttc="6702.90"), "TOTAL 6.702,90", ocr_used=False)
    assert verified["total_ttc"] == "6702.90"
    assert verified["verification"]["fields"]["total_ttc"]["status"] == "unverified"
    assert verified["verification"]["fields"]["total_ttc"]["reasons"] == ["not_corroborated"]
    assert verified["verification"]["withheld"] == []


def test_native_inconsistent_amounts_are_kept_with_existing_warning():
    extracted = extract_invoice_fields("Total HT : 100,00 EUR\nTVA : 20,00 EUR\nTotal TTC : 125,00 EUR")
    verified = verify_invoice_fields(extracted, "", ocr_used=False)
    assert verified["total_ttc"] == "125.00" and verified["amounts_consistent"] is False
    assert {status(verified, n) for n in ("subtotal_ht", "vat_amount", "total_ttc")} == {"unverified"}
    assert "Incohérence : HT + TVA différent du TTC." in verified["warnings"]


def test_unknown_provenance_is_treated_as_ocr():
    verified = verify_extraction_fields(fields(total_ttc="120.00"), {"text": "Total : 120 MAD"})
    assert verified["total_ttc"] is None
    assert verified["verification"]["text_source"] == "unknown"


def test_review_flag_is_never_lowered():
    verified = verify_invoice_fields(fields(requires_review=True), "", ocr_used=False)
    assert verified["requires_review"] is True


def test_withheld_warning_uses_the_correctable_format():
    # Le parcours d'approbation sait lever ce format après correction humaine du champ.
    verified = verify_invoice_fields(fields(total_ttc="515104.64"), "", ocr_used=True)
    added = [w for w in verified["warnings"] if w.startswith("Champ ambigu ou invalide : ")]
    assert added == ["Champ ambigu ou invalide : total_ttc."]


# --- Parcours API ----------------------------------------------------------------------------

def upload(client, content, name):
    response = client.post("/api/v1/documents/upload", files={"file": (name, content, "application/octet-stream")},
                           data={"document_type": "invoice", "supplier": "S"})
    assert response.status_code == 201
    return response.json()["id"]


def png():
    with Image.new("RGB", (120, 60), "white") as image:
        output = io.BytesIO()
        image.save(output, format="PNG")
        return output.getvalue()


def test_fields_route_withholds_isolated_ocr_total(client, isolated_app):
    isolated_app["reader"].readtext.return_value = ["TOTAL", "515,104.64 EUR"]
    document = upload(client, png(), "f.png")
    data = client.get(f"/api/v1/documents/{document}/fields").json()
    assert data["fields"]["total_ttc"] is None
    assert data["fields"]["verification"]["fields"]["total_ttc"]["extracted"] == "515104.64"
    assert data["fields"]["verification"]["text_source"] == "ocr"
    assert data["fields"]["requires_review"] is True


def test_analyze_and_save_stores_null_and_traces_raw_value(client, isolated_app):
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((40, 60), "INVOICE\nInvoice No: A-1\nDate: 03/12/2024\nTotal : 120,00 EUR")
        content = pdf.tobytes()
    document = upload(client, content, "f.pdf")
    response = client.post(f"/api/v1/documents/{document}/analyze-and-save")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["requires_review"] is True and body["validation_status"] == "pending"
    assert body["total_ttc"] == "120.00"  # natif isolé : conservé, non vérifié
    with isolated_app["sessions"]() as db:
        invoice = db.scalar(select(Invoice).where(Invoice.document_id == document))
        history = db.scalar(select(ExtractionResult).where(ExtractionResult.document_id == document))
        assert invoice.invoice_date is None and invoice.validation_status == "pending"
        report = history.extracted_fields["verification"]["fields"]
        assert report["invoice_date"]["extracted"] == "2024-12-03"
        assert report["invoice_date"]["status"] == "withheld"
        assert report["total_ttc"]["status"] == "unverified"
        assert "Champ ambigu ou invalide : invoice_date." in history.warnings


# --- J4 : montants négatifs, dates invraisemblables, total nul ---------------------------------

def j4_text(date_text="15/11/2026", ht="38,00", tva="7,60", ttc="45,60"):
    return (f"FACTURE N° F2026P0001\nDate de facture : {date_text}\nFournisseur : ACME\nClient : BETA\n"
            f"Total HT {ht} EUR\nTVA 20 % {tva} EUR\nTotal TTC {ttc} EUR\n")


@pytest.mark.parametrize("ocr", [False, True])
def test_negative_amounts_are_withheld_and_force_review(ocr):
    text = j4_text(ht="-38,00", tva="-7,60", ttc="-45,60")
    verified = verify_invoice_fields(extract_invoice_fields(text), text, ocr_used=ocr)
    for name in ("subtotal_ht", "vat_amount", "total_ttc"):
        assert verified[name] is None and status(verified, name) == "withheld"
        assert verified["verification"]["fields"][name]["reasons"] == ["negative_amount"]
    assert verified["amounts_consistent"] is None and verified["requires_review"] is True
    assert "validation_status" not in verified and "approved" not in str(verified).lower()


@pytest.mark.parametrize("raw", ["15/11/1900", "15/11/2999", "01/01/1999"])
def test_implausible_dates_are_withheld(raw):
    text = j4_text(date_text=raw)
    verified = verify_invoice_fields(extract_invoice_fields(text), text, ocr_used=False)
    assert verified["invoice_date"] is None and status(verified, "invoice_date") == "withheld"
    assert verified["verification"]["fields"]["invoice_date"]["reasons"] == ["implausible_date"]
    assert verified["requires_review"] is True


@pytest.mark.parametrize("raw", ["31/02/2026", "2026-13-45", "00/00/0000"])
def test_invalid_calendar_dates_are_never_stored(raw):
    text = j4_text(date_text=raw)
    verified = verify_invoice_fields(extract_invoice_fields(text), text, ocr_used=False)
    assert verified["invoice_date"] is None and verified["requires_review"] is True


def test_zero_total_is_kept_but_always_reviewed():
    text = j4_text(ht="0,00", tva="0,00", ttc="0,00")
    verified = verify_invoice_fields(extract_invoice_fields(text), text, ocr_used=False)
    assert verified["total_ttc"] == "0.00" or str(verified["total_ttc"]) == "0.00"
    assert verified["requires_review"] is True and any("nul" in w for w in verified["warnings"])
