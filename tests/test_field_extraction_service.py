from decimal import Decimal

import pytest

from backend.app.services.field_extraction_service import extract_invoice_fields, parse_amount


INVOICE = """Facture N° F-2026-87
Date de facture : 15/02/2026
Fournisseur : Atelier Exemple SARL
Client : Société Démo
Total HT : 100,10 EUR
TVA (20%) : 20,02 EUR
Total TTC : 120,12 EUR
"""


def test_complete_invoice():
    result = extract_invoice_fields(INVOICE)
    assert result == {
        "invoice_number": "F-2026-87", "invoice_date": "2026-02-15",
        "supplier": "Atelier Exemple SARL", "customer": "Société Démo",
        "subtotal_ht": "100.10", "vat_amount": "20.02", "total_ttc": "120.12",
        "currency": "EUR", "amounts_consistent": True,
        "requires_review": False, "warnings": [],
    }


@pytest.mark.parametrize("label", ["N° TVA", 'N" TVA', "Numéro de TVA"])
def test_french_vat_identifier_does_not_mask_corroborated_amounts(label):
    from backend.app.services.field_verification_service import verify_invoice_fields

    text = f"{label}: FRAB012345678\nTotal HT TVA 20% Total TTC\n100,10 EUR 20,02 EUR 120,12 EUR"
    checked = verify_invoice_fields(extract_invoice_fields(text), text, ocr_used=True)
    assert (checked["subtotal_ht"], checked["vat_amount"], checked["total_ttc"]) == ("100.10", "20.02", "120.12")
    assert checked["verification"]["fields"]["vat_amount"]["status"] == "verified"


def test_conflicting_vat_amount_is_still_withheld():
    from backend.app.services.field_verification_service import verify_invoice_fields

    text = 'N" TVA: FRAB012345678\nTVA : 30,00 EUR\nTotal HT TVA 20% Total TTC\n100,10 EUR 20,02 EUR 120,12 EUR'
    checked = verify_invoice_fields(extract_invoice_fields(text), text, ocr_used=True)
    assert (checked["subtotal_ht"], checked["vat_amount"], checked["total_ttc"]) == (None, None, None)


@pytest.mark.parametrize("value,expected", [
    ("2 450", "2450.00"), ("2\u00a0450,10", "2450.10"),
    ("2\u202f450.10", "2450.10"), ("2.450,10", "2450.10"),
    ("2,450.10", "2450.10"), ("0", "0.00"), ("-10,20", "-10.20"),
    ("0.10", "0.10"), ("12,3", "12.30"),
])
def test_parse_decimal_amount(value, expected):
    result = parse_amount(value)
    assert isinstance(result, Decimal)
    assert result == Decimal(expected)


@pytest.mark.parametrize("value", [
    "0oo", "O00", "12x34", "1,234", "1.234", "1 23", "12,3456",
    "NaN", "Infinity", "1e3", "", "1234567890123456789",
])
def test_ambiguous_amount_is_not_repaired(value):
    assert parse_amount(value) is None


@pytest.mark.parametrize("currency,expected", [("€", "EUR"), ("MAD", "MAD"), ("DH", "MAD"), ("DHS", "MAD")])
def test_currencies(currency, expected):
    result = extract_invoice_fields(INVOICE.replace("EUR", currency))
    assert result["currency"] == expected
    assert result["requires_review"] is False


def test_reference_layout_and_item_ocr_error():
    # Valeurs de référence uniquement dans les tests, aucun nom/document privé.
    text = """FACTURE #12345
Nom sans rôle explicite
Date démission 01/01/2026 Autre société sans rôle explicite
Création de logo
0oo €
Sous total : TVA (20%)
2 450 € 490 €
TOTAL :
2940 €
"""
    result = extract_invoice_fields(text)
    assert result["invoice_number"] == "12345"
    assert result["invoice_date"] == "2026-01-01"
    assert [result[k] for k in ("subtotal_ht", "vat_amount", "total_ttc")] == ["2450.00", "490.00", "2940.00"]
    assert result["amounts_consistent"] is True
    assert result["supplier"] is None and result["customer"] is None
    assert result["requires_review"] is True
    assert any("0oo €" in warning for warning in result["warnings"])


def test_missing_fields_are_null_with_warnings():
    result = extract_invoice_fields("")
    for field in ("invoice_number", "invoice_date", "supplier", "customer", "subtotal_ht", "vat_amount", "total_ttc", "currency"):
        assert result[field] is None
        assert field in " ".join(result["warnings"])
    assert result["amounts_consistent"] is None
    assert result["requires_review"] is True


@pytest.mark.parametrize(("text", "expected"), [
    ("Numéro de facture : A2/B.7\nCommande : P502\nTVA : FRAB012345678", "A2/B.7"),
    ("Invoice No.\nINV-407\nPO: P-19", "INV-407"),
    ("Invoice Number: AB73 PO: P-19", "AB73"),
    ("Invoice No.\nINV8O591 13 Sep 2026 13 Oct 2026.", None),
    ("Invoice No: INV-7-", None),
    ("Invoice No: 10/05/2026", None),
    ("Invoice No: INV12\nDelivery Note # INV12", None),
    ("Invoice No:\nCustomer ID: AB73", None),
    ("Invoice\nINV-7\nPO: P19\nPhone: 032145678", None),
])
def test_invoice_number_requires_an_unambiguous_label_value_pair(text, expected):
    assert extract_invoice_fields(text)["invoice_number"] == expected


def test_missing_vat_not_calculated_from_other_totals():
    result = extract_invoice_fields("Total HT: 100 EUR\nTotal TTC: 120 EUR")
    assert result["vat_amount"] is None
    assert result["amounts_consistent"] is None


@pytest.mark.parametrize("extra,field", [
    ("Facture #F-2026-88", "invoice_number"),
    ("Date de facture : 16/02/2026", "invoice_date"),
    ("Client : Autre Société", "customer"),
    ("Fournisseur : Autre Société", "supplier"),
    ("Total HT : 200 EUR", "subtotal_ht"),
    ("TVA : 40 EUR", "vat_amount"),
    ("Total TTC : 240 EUR", "total_ttc"),
    ("Devise : MAD", "currency"),
])
def test_conflicting_values_are_not_chosen_arbitrarily(extra, field):
    result = extract_invoice_fields(INVOICE + extra)
    assert result[field] is None
    assert result["requires_review"] is True
    assert any("ambigu" in warning and field in warning for warning in result["warnings"])


def test_repeated_identical_invoice_headers_are_not_conflicts():
    result = extract_invoice_fields(INVOICE + INVOICE)
    assert result["requires_review"] is False


def test_invoice_date_not_due_or_delivery_date():
    text = "Date d'échéance : 01/01/2025\nDate de livraison : 02/01/2025\n" + INVOICE
    assert extract_invoice_fields(text)["invoice_date"] == "2026-02-15"
    assert extract_invoice_fields("Échéance : 01/01/2026")["invoice_date"] is None


@pytest.mark.parametrize("date", ["31/02/2026", "00/01/2026"])
def test_invalid_date(date):
    result = extract_invoice_fields(INVOICE.replace("15/02/2026", date))
    assert result["invoice_date"] is None
    assert result["requires_review"] is True


def test_decimal_consistency_no_float_rounding():
    result = extract_invoice_fields("Total HT : 0.10 EUR\nTVA : 0.20 EUR\nTotal TTC : 0.30 EUR")
    assert result["amounts_consistent"] is True
    assert not any("Incohérence" in w for w in result["warnings"])
    result = extract_invoice_fields("Total HT : 0.10 EUR\nTVA : 0.20 EUR\nTotal TTC : 0.31 EUR")
    assert result["amounts_consistent"] is False
    assert any("Incohérence" in w for w in result["warnings"])


@pytest.mark.parametrize("bad_amount", ["0oo EUR", "2 4S0 EUR", "1,234 EUR", "100 EUR 200 EUR"])
def test_bad_total_not_partially_parsed(bad_amount):
    result = extract_invoice_fields(INVOICE.replace("120,12 EUR", bad_amount))
    assert result["total_ttc"] is None
    assert result["amounts_consistent"] is None
    assert result["requires_review"] is True


def test_rate_is_not_vat_amount():
    result = extract_invoice_fields("Total HT: 100 EUR\nTVA 20%\nTotal TTC: 120 EUR")
    assert result["vat_amount"] is None
    assert result["subtotal_ht"] == "100.00"
    assert result["total_ttc"] == "120.00"


def test_grouped_amounts_on_separate_lines():
    result = extract_invoice_fields("Sous-total : TVA (20%)\n100 MAD\n20 MAD\nTOTAL\n120 MAD")
    assert result["subtotal_ht"] == "100.00"
    assert result["vat_amount"] == "20.00"
    assert result["total_ttc"] == "120.00"


def test_party_roles_are_explicit():
    result = extract_invoice_fields("Atelier Exemple\nSociété Démo\nSIRET : 123456789")
    assert result["supplier"] is None and result["customer"] is None
    result = extract_invoice_fields("Fournisseur:\nAtelier Exemple\nClient:\nSociété Démo")
    assert result["supplier"] == "Atelier Exemple"
    assert result["customer"] == "Société Démo"
    result = extract_invoice_fields("Client:\nTotal HT : 100 EUR")
    assert result["customer"] is None
