"""GEN.12 — matrice de DÉVELOPPEMENT : langues × devises × position de la marque × formats numériques.

Documents synthétiques construits par le test. Ils ont servi à écrire les règles : ils prouvent la non-régression,
PAS la qualification sur des documents inconnus (voir docs/v3/GEN-generalisation.md, qualification indépendante).
"""

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from backend.app.core import business_rules, money
from backend.app.db.types import ExactNumeric
from backend.app.services import document_analysis_service as analysis
from backend.app.services import document_representation as representation
from backend.app.services import vat_breakdown_service
from backend.app.services.field_extraction_service import extract_invoice_fields

LABELS = {  # numéro, date, fournisseur, client, HT, TVA, TTC
    "fr": ("Facture N° :", "Date de facture :", "Fournisseur :", "Client :", "Total HT :", "TVA :", "Total TTC :"),
    "en": ("Invoice No:", "Invoice date:", "Supplier:", "Customer:", "Subtotal:", "VAT:", "Grand total:"),
    "de": ("Rechnungsnummer:", "Rechnungsdatum:", "Lieferant:", "Kunde:", "Nettobetrag:", "MwSt:", "Gesamtbetrag:"),
    "es": ("Factura N°:", "Fecha:", "Proveedor:", "Cliente:", "Base imponible:", "IVA:", "Total factura:"),
}
# (devise, HT, TVA, TTC) : la précision de chaque devise est exercée.
AMOUNTS = {
    "EUR": ("1234.50", "246.90", "1481.40"), "MAD": ("2450.00", "490.00", "2940.00"),
    "USD": ("1020.75", "81.66", "1102.41"), "GBP": ("3300.10", "660.02", "3960.12"),
    "CHF": ("1500.00", "121.50", "1621.50"), "INR": ("123456.70", "22222.21", "145678.91"),
    "TND": ("1234.500", "234.555", "1469.055"), "KWD": ("2750.125", "137.506", "2887.631"),
    "JPY": ("1234500", "123450", "1357950"), "XOF": ("2500000", "450000", "2950000"),
}
STYLES = {"fr": (" ", ","), "de": (".", ","), "en": (",", "."), "ch": ("'", ".")}
KEYS = ("subtotal_ht", "vat_amount", "total_ttc")


def printed(value: str, style: str) -> str:
    thousands, decimal = STYLES[style]
    whole, _, fraction = value.partition(".")
    grouped = f"{int(whole):,}".replace(",", thousands)
    return grouped + (decimal + fraction if fraction else "")


def invoice_rows(language, currency, position, style, mark=None):
    number, date, supplier, customer, *amount_labels = LABELS[language]
    mark = mark or currency
    rows = [[number, "QX-58213"], [date, "14/03/2026"], [supplier, "Zephyr Quincaillerie"], [customer, "Nimbus Conseil"]]
    for label, value in zip(amount_labels, AMOUNTS[currency]):
        text = printed(value, style)
        rows.append([label, f"{mark} {text}" if position == "before" else f"{text} {mark}"])
    return rows


def expected(currency):
    return {key: money.amount_text(Decimal(value), currency) for key, value in zip(KEYS, AMOUNTS[currency])}


def page_of(rows):
    """Une ligne = segments placés en colonnes, mot par mot (de droite à gauche pour l'arabe)."""
    tokens = []
    for index, row in enumerate(rows):
        y, right_to_left = 40 + 30 * index, bool(re.search("[\u0621-\u064a]", row[0]))
        x = 760 if right_to_left else 40
        for segment in row:
            for word in segment.split():
                width = 7 * len(word)
                left = x - width if right_to_left else x
                tokens.append(representation.token(word, (left, y, left + width, y + 14), None))
                x = left - 4 if right_to_left else left + width + 4
            x = x - 40 if right_to_left else x + 40
    return representation._page(1, 800, 1100, "pymupdf", tokens)


def engine_fields(engine, rows):
    if engine == "legacy":
        return extract_invoice_fields("\n".join(" ".join(row) for row in rows))
    page = page_of(rows)
    return analysis.analyze_fields([page], representation.page_text(page), ocr_used=False)


def check(fields, currency):
    assert fields["currency"] == currency
    assert {key: fields[key] for key in KEYS} == expected(currency)
    assert (fields["invoice_number"], fields["invoice_date"]) == ("QX-58213", "2026-03-14")
    assert (fields["supplier"], fields["customer"]) == ("Zephyr Quincaillerie", "Nimbus Conseil")


@pytest.mark.parametrize("engine", ["legacy", "p7"])
@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("position", ["before", "after"])
@pytest.mark.parametrize("currency", AMOUNTS)
@pytest.mark.parametrize("language", LABELS)
def test_matrix(language, currency, position, style, engine):
    check(engine_fields(engine, invoice_rows(language, currency, position, style)), currency)


@pytest.mark.parametrize("engine", ["legacy", "p7"])
@pytest.mark.parametrize("currency,mark,position", [
    ("EUR", "€", "before"), ("EUR", "€", "after"), ("GBP", "£", "before"), ("INR", "₹", "before"),
    ("MAD", "DH", "after"), ("MAD", "درهم", "after"), ("TND", "DT", "after"), ("CHF", "SFr", "before"),
])
def test_usual_currency_marks(engine, currency, mark, position):
    check(engine_fields(engine, invoice_rows("fr", currency, position, "fr", mark)), currency)


ARABIC = ("رقم الفاتورة", "تاريخ الفاتورة", "المورد", "الزبون", "المبلغ دون الرسوم", "الضريبة على القيمة المضافة",
          "المبلغ الإجمالي")


@pytest.mark.parametrize("digits", ["western", "arabic-indic"])
@pytest.mark.parametrize("currency,mark", [("MAD", "درهم"), ("TND", "د.ت")])
def test_arabic_text_layer_on_the_p7_engine(digits, currency, mark):
    """Couche texte arabe (pas l'OCR) ; le moteur historique n'a pas de libellés arabes."""
    def written(text):
        if digits == "western":
            return text
        return text.replace(",", "\u066b").translate({ord(str(i)): chr(0x0660 + i) for i in range(10)})

    values = [written(printed(value, "fr").replace(" ", "")) for value in AMOUNTS[currency]]
    rows = [[ARABIC[0], "QX-58213"], [ARABIC[1], written("14/03/2026")], [ARABIC[2], "Zephyr"], [ARABIC[3], "Nimbus"],
            *([label, f"{value} {mark}"] for label, value in zip(ARABIC[4:], values))]
    fields = engine_fields("p7", rows)
    assert {key: fields[key] for key in KEYS} == expected(currency) and fields["currency"] == currency
    assert (fields["invoice_number"], fields["invoice_date"]) == ("QX-58213", "2026-03-14")


@pytest.mark.parametrize("engine", ["legacy", "p7"])
@pytest.mark.parametrize("amount,mark", [
    ("100.00", "$"),          # dollar de quel pays ?
    ("100.00", "¥"), ("1000", "FCFA"),
    ("100.00", "XXQ"),        # code inexistant
])
def test_unknown_or_ambiguous_currency_is_never_asserted(engine, amount, mark):
    rows = [["Facture N° :", "QX-1"], ["Total TTC :", f"{amount} {mark}"]]
    assert engine_fields(engine, rows)["currency"] is None


@pytest.mark.parametrize("engine", ["legacy", "p7"])
def test_ambiguous_number_format_is_not_interpreted(engine):
    rows = [["Facture N° :", "QX-2"], ["Total HT :", "100,000 TND"], ["TVA :", "19,000 TND"], ["Total TTC :", "119,000 TND"]]
    fields = engine_fields(engine, rows)
    assert [fields[key] for key in KEYS] == [None, None, None] and fields["currency"] == "TND"
    if engine == "p7":
        assert "deux façons" in fields["explanations"]["total_ttc"][0]


@pytest.mark.parametrize("engine", ["legacy", "p7"])
def test_one_unambiguous_number_settles_the_document_convention(engine):
    rows = [["Timbre fiscal :", "0,600 TND"], ["Total HT :", "100,000 TND"], ["TVA :", "19,000 TND"],
            ["Total TTC :", "119,000 TND"]]
    assert engine_fields(engine, rows)["total_ttc"] == "119.000"


@pytest.mark.parametrize("written,value", [
    ("1\u00a0234,50", "1234.50"), ("1\u202f234,50", "1234.50"), ("1\u2009234,50", "1234.50"),
    ("1’234.50", "1234.50"), ("1,23,456.50", "123456.50"), ("١٢٣٤٫٥٠", "1234.50"), ("۱۲۳۴٫۵۰", "1234.50"),
    ("١٬٢٣٤٫٥٠", "1234.50"), ("1.234.567,89", "1234567.89"),
])
def test_international_number_formats(written, value):
    assert money.read_amount(written, "EUR") == (Decimal(value), None)


@pytest.mark.parametrize("written,currency,reason", [
    ("1,234", "EUR", "ambiguous_number_format"), ("12.345", None, "ambiguous_number_format"),
    ("12,345", "JPY", "ambiguous_number_format"), ("10,50", "JPY", "amount_precision_exceeds_currency"),
    ("0,125", "EUR", "amount_precision_exceeds_currency"), ("2 4S0", "EUR", "not_a_number"),
])
def test_refused_numbers_carry_a_reason(written, currency, reason):
    assert money.read_amount(written, currency) == (None, reason)


def test_registry_follows_iso_4217_minor_units():
    assert [money.minor_units(code) for code in ("EUR", "TND", "JPY", "CLF")] == [2, 3, 0, 4]
    assert money.MONEY_SCALE == 4 and not money.is_currency("XXQ") and money.PUBLISHED >= "2026-01-01"


@pytest.mark.parametrize("text,found", [
    ("Total $ 5 — paid in CAD", ["CAD"]), ("$ 5 USD ou 5 CAD", ["$", "CAD", "USD"]),
    ("Montant 500 FCFA (XOF)", ["XOF"]), ("TOUT ALL TOP TRY", []), ("12,50 TRY", ["TRY"]), ("Lot de 12 TRY", []),
    ("500 dirhams des Émirats", ["AED"]),
])
def test_currency_evidence(text, found):
    assert money.currency_evidence(text) == found


@pytest.mark.parametrize("text", [
    "MNT HT : 100,00 EUR", "Poids 25 KGS, total 10,00 EUR", "Fournisseur SFR, 29,99 EUR", "Taxe CFA : 12,00 EUR",
    "SVC maintenance 40,00 EUR", "ILS SONT DUS : 5,00 EUR", "GIP Formation 8,00 EUR", "3 TOP, 2 ALL, 1 PEN : 6,00 EUR",
    "PHP et SOS : 7,00 EUR", "Contrat CRC 5 : 9,00 EUR", "DOP 12 : 9,00 EUR",
])
def test_ordinary_words_are_not_currencies(text):
    assert money.currency_evidence(text) == ["EUR"]


@pytest.mark.parametrize("text,found", [
    ("Total 1 250,00 PKR", ["PKR"]), ("PKR 1,250.00", ["PKR"]), ("Devise : MNT", ["MNT"]), ("Total 125 000 KES", ["KES"]),
    ("Total 45.00 SFr", ["CHF"]), ("Montant 500,00 CFA", ["F CFA"]), ("Total 99,00 kr", ["kr"]),
])
def test_other_currencies_are_recognised_next_to_an_amount(text, found):
    assert money.currency_evidence(text) == found


def test_default_tolerances_keep_previous_euro_behaviour():
    assert [business_rules.tolerance(name, "EUR") for name in business_rules.NAMES] == [
        Decimal(v) for v in ("0.01", "0.05", "0.005", "0.01", "0.01")]
    assert business_rules.tolerance("vat_amount", "TND") == Decimal("0.005")
    assert business_rules.tolerance("vat_amount", "JPY") == Decimal("5")


def test_tolerances_are_configurable_absolute_and_relative(tmp_path, monkeypatch):
    document = json.loads(business_rules.DEFAULT_FILE.read_text(encoding="utf-8"))
    document["version"] = "essai-1"
    document["tolerances"]["unit_price"] = {"minor_units": "1", "relative": "0.01"}
    document["currency_overrides"] = {"JPY": {"vat_amount": {"absolute": "20"}}}
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    monkeypatch.setenv("BUSINESS_RULES_FILE", str(path))
    business_rules.load.cache_clear()
    try:
        assert business_rules.version() == "essai-1"
        assert business_rules.tolerance("unit_price", "EUR", Decimal("200")) == Decimal("2.00")
        assert business_rules.tolerance("unit_price", "EUR", Decimal("0.10")) == Decimal("0.01")
        assert business_rules.tolerance("vat_amount", "JPY") == Decimal("20")
    finally:
        business_rules.load.cache_clear()


@pytest.mark.parametrize("broken", [
    {"version": "x", "tolerances": {}},
    {"tolerances": {}},
    {"version": "x", "tolerances": {name: {"minor_units": "-1"} for name in business_rules.NAMES}},
    {"version": "x", "tolerances": {name: {"relative": "2"} for name in business_rules.NAMES}},
])
def test_invalid_rules_are_refused(broken):
    with pytest.raises(business_rules.InvalidBusinessRules):
        business_rules.parse(broken)


@pytest.mark.parametrize("currency,base,vat,status", [
    ("EUR", "1 000,00", "200,00", "ok"), ("EUR", "1 000,00", "200,06", "mismatch"),
    ("TND", "1 000,000", "200,004", "ok"), ("TND", "1 000,000", "200,006", "mismatch"),
])
def test_vat_breakdown_uses_the_currency_precision(currency, base, vat, status):
    lines = [f"Base HT 20 % : {base} {currency}", f"TVA 20 % : {vat} {currency}"]
    assert vat_breakdown_service.breakdown(lines, currency=currency)["rates"][0]["status"] == status


def test_stored_amounts_are_read_back_without_loss_or_padding():
    read = ExactNumeric(20, 4).process_result_value
    assert [str(read(Decimal(v), None)) for v in ("100.0000", "119.5000", "119.1250", "0.0000")] == \
        ["100.00", "119.50", "119.125", "0.00"]


def test_amount_text_never_drops_significant_digits():
    assert money.amount_text(Decimal("119.125"), "EUR") == "119.125"
    assert money.amount_text(Decimal("119.5"), "TND") == "119.500"
    assert money.amount_text(Decimal("500.0000"), "JPY") == "500"
    assert money.amount_text(Decimal("500"), None) == "500.00"


def test_correction_accepts_iso_currencies_and_flags_excess_precision():
    from backend.app.schemas.invoice_correction import parse_correction_value
    from backend.app.services.invoice_correction_service import check_invoice_values

    assert parse_correction_value("currency", "tnd") == "TND"
    assert parse_correction_value("total_ttc", "119.125") == Decimal("119.125")
    with pytest.raises(ValueError):
        parse_correction_value("currency", "XXQ")
    values = {"invoice_number": "QX-3", "invoice_date": None, "supplier_name": "Zephyr", "customer_name": "Nimbus",
              "subtotal_ht": Decimal("100.125"), "vat_amount": Decimal("19.000"), "total_ttc": Decimal("119.125"),
              "currency": "TND"}
    checks = check_invoice_values(values)
    assert checks.invalid_fields == [] and checks.amounts_consistent is True
    assert check_invoice_values({**values, "currency": "EUR"}).invalid_fields == ["subtotal_ht", "total_ttc"]


@pytest.mark.parametrize("currency,value,accepted", [
    ("EUR", "12.345", False), ("TND", "12.345", True), ("JPY", "12.5", False), (None, "12.3456", True),
])
def test_entry_more_precise_than_its_currency_is_refused_not_rounded(currency, value, accepted):
    from backend.app.services.invoice_correction_service import InvoiceCorrectionInvalid, _require_precision

    if accepted:
        _require_precision("total_ttc", Decimal(value), currency)
    else:
        with pytest.raises(InvoiceCorrectionInvalid):
            _require_precision("total_ttc", Decimal(value), currency)


def test_frontend_currency_table_matches_the_registry():
    source = (Path(__file__).parents[1] / "frontend/app/src/lib/currencies.ts").read_text(encoding="utf-8")
    table = dict(re.findall(r'\b([A-Z]{3}): (\d)', source))
    assert {code: int(units) for code, units in table.items()} == money.MINOR_UNITS


def test_dashboard_amounts_use_the_minor_unit_of_each_currency():
    from backend.app.services.dashboard_sql import MINOR_FACTOR
    from backend.app.services.dashboard_summary import _minor

    assert [_minor(Decimal("12.5"), code) for code in ("EUR", "TND", "JPY")] == [1250, 12500, 13]
    assert "'TND'" in MINOR_FACTOR and "then 1000 " in MINOR_FACTOR and "else 100 end" in MINOR_FACTOR
