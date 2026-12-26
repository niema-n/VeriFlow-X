"""Module A1 : extraction des lignes d'articles (PDF à texte natif), factures 100 % synthétiques.

Aucune connexion PostgreSQL (SQLite en mémoire via conftest), aucun modèle OCR, aucun document historique.
"""

import random
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pymupdf
import pytest
from sqlalchemy import func, select

from backend.app.api.routes import documents
from backend.app.models.document import Document
from backend.app.models.extraction_result import ExtractionResult
from backend.app.models.invoice import Invoice
from backend.app.models.invoice_item import InvoiceItem
from backend.app.services import line_item_extraction_service as service
from backend.app.services.line_item_extraction_service import (
    extract_line_items,
    parse_cell,
    read_number,
)


TTF = Path("C:/Windows/Fonts/arial.ttf")
HAS_TTF = TTF.is_file()
needs_ttf = pytest.mark.skipif(not HAS_TTF, reason="police TrueType requise pour €/£ dans le PDF synthétique")
BASE_URL = "/api/v1/documents"

FR_COLUMNS = [("N°", 40, 58, "l"), ("Désignation", 66, 250, "l"), ("Qté", 258, 296, "r"),
              ("P.U. HT", 304, 362, "r"), ("TVA %", 370, 410, "r"), ("Montant HT", 418, 500, "r")]
EN_COLUMNS = [("Item", 40, 240, "l"), ("Qty", 248, 290, "r"), ("Unit Price", 298, 370, "r"),
              ("Amount", 378, 460, "r")]


# --- Générateur de factures synthétiques ----------------------------------------------------------------

class Builder:
    def __init__(self, fontsize=9.0):
        self.pdf = pymupdf.open()
        self.fontsize = fontsize
        self.font = pymupdf.Font(fontfile=str(TTF)) if HAS_TTF else pymupdf.Font("helv")
        self.page, self.y = None, 0.0
        self.new_page()

    def new_page(self):
        self.page, self.y = self.pdf.new_page(), 60.0

    def put(self, x0, x1, align, y, text):
        width = self.font.text_length(text, fontsize=self.fontsize)
        x = x1 - width if align == "r" else x0
        options = {"fontname": "F0", "fontfile": str(TTF)} if HAS_TTF else {"fontname": "helv"}
        self.page.insert_text((x, y), text, fontsize=self.fontsize, **options)

    def text(self, text, x=40):
        self.put(x, 0, "l", self.y, text)
        self.y += self.fontsize * 1.6

    def table(self, columns, rows):
        for label, x0, x1, align in columns:
            self.put(x0, x1, "l" if align == "l" else "r", self.y, label)
        self.y += self.fontsize * 1.8
        step = self.fontsize * 1.25
        for row in rows:
            height = 1
            for (label, x0, x1, align), value in zip(columns, row):
                parts = value if isinstance(value, list) else [value]
                for k, part in enumerate(parts):
                    if part:
                        self.put(x0, x1, align, self.y + k * step, part)
                height = max(height, len(parts))
            self.y += step * (height - 1) + self.fontsize * 1.6
        self.y += self.fontsize

    def totals(self, items, x_label=320, x_right=500):
        for label, value in items:
            self.put(x_label, 0, "l", self.y, label)
            self.put(0, x_right, "r", self.y, value)
            self.y += self.fontsize * 1.5

    def bytes(self):
        if HAS_TTF:
            self.pdf.subset_fonts()
        data = self.pdf.tobytes()
        self.pdf.close()
        return data


def run(tmp_path, data, name="facture.pdf"):
    path = tmp_path / name
    path.write_bytes(data)
    return extract_line_items(path)


def invoice(columns, rows, totals=(), title="FACTURE N° F-2026-001", fontsize=9.0):
    builder = Builder(fontsize)
    builder.text(title)
    builder.text("Fournisseur : Atelier Synthétique")
    builder.y += 10
    builder.table(columns, rows)
    builder.totals(totals)
    return builder.bytes()


def scanned_pdf():
    from PIL import Image
    import io
    with Image.new("RGB", (200, 100), "white") as image:
        stream = io.BytesIO()
        image.save(stream, format="PNG")
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_image(page.rect, stream=stream.getvalue())
        return pdf.tobytes()


def shifted_invoice(qty, price, total):
    builder = Builder(fontsize=8)
    for x, text in [(57, "Designation"), (300, "QTE"), (351, "PU HT"), (422, "TVA"), (471, "TOTAL HT")]:
        builder.put(x, 0, "l", builder.y, text)
    builder.y += 18
    for x, text in [(57, "Pieces de fixation"), (336, qty), (377, price), (439, "20.0%"), (498, total)]:
        if text:
            builder.put(x, 0, "l", builder.y, text)
    builder.y += 10
    builder.put(57, 0, "l", builder.y, "et accessoires")
    return builder.bytes()


@pytest.mark.parametrize(("qty", "price", "total", "expected"), [
    ("2", "62,00 EUR", "124,00 EUR", "2"),
    ("2", "62.00 EUR", "124.00 EUR", "2"),
    ("2", "62.00 EUR", "123.00 EUR", None),
    (None, "62.00 EUR", "124.00 EUR", None),
])
def test_shifted_numeric_columns_read_only_printed_values(tmp_path, qty, price, total, expected):
    line, = run(tmp_path, shifted_invoice(qty, price, total))["lines"]
    assert line["description"] == "Pieces de fixation et accessoires"
    assert line["quantity"] == expected
    if expected:
        assert line["unit_price"] == "62.00"
        assert line["vat_rate"] == "20.0"
        assert line["source"]["cells"]["quantity"][0]["text"] == qty
        assert line["source"]["cells"]["quantity"][0]["bbox"][0] == pytest.approx(336, abs=.01)
        assert line["source"]["cells"]["description"][-1]["text"] == "accessoires"
    else:
        assert "missing_quantity" in line["issues"]


def test_ocr_table_preview_requires_printed_values_and_traceable_cells():
    from backend.app.services.ocr_service import group_spatial_blocks

    def block(x, y, text, confidence=.98):
        width = max(6, len(text) * 4)
        polygon = [(x, y), (x + width, y), (x + width, y + 10), (x, y + 10)]
        return polygon, text, confidence

    headers = [block(x, 30, text) for x, text in zip(
        (40, 240, 310, 400), ("Description", "Qty", "Unit Price", "Amount"),
    )]
    rows = [block(40, 50, "Long example"), block(240, 50, "2"), block(310, 50, "5.00"),
            block(400, 50, "10.00"), block(40, 61, "continuation"),
            block(40, 78, "Poor quality"), block(240, 78, "4", .38), block(310, 78, "5.00"),
            block(400, 78, "20.00"), block(40, 95, "Don't infer"), block(310, 95, "5.00"),
            block(400, 95, "25.00")]
    preview = service.extract_spatial_preview(group_spatial_blocks(headers + rows))
    line, = preview["lines"]
    assert line["description"] == "Long example continuation"
    assert line["quantity"] == "2"
    assert line["source"]["cells"]["quantity"][0]["polygon"][0] == (240, 50)
    assert preview["rejected_count"] == 2
    assert preview["requires_review"]


# --- Lecture des nombres --------------------------------------------------------------------------------

@pytest.mark.parametrize("text,value,vote", [
    ("12", "12", None), ("12,50", "12.50", "fr"), ("12.50", "12.50", "en"), ("1 234,56", "1234.56", "fr"),
    ("1 234.56", "1234.56", "en"), ("1.234,56", "1234.56", "fr"), ("1,234.56", "1234.56", "en"),
    ("1.234.567", "1234567", "fr"), ("1,234,567", "1234567", "en"), ("0,125", "0.125", "fr"),
    ("2,5", "2.5", "fr"), ("-15,00", "-15.00", "fr"), ("1234,567", "1234.567", "fr"), ("1 000", "1000", None),
])
def test_read_number_formats(text, value, vote):
    reading = read_number(text)
    assert reading.valid and reading.value == Decimal(value) and reading.vote == vote
    assert isinstance(reading.value, Decimal)


@pytest.mark.parametrize("text,fr,en", [("1,234", "1.234", "1234"), ("1.234", "1234", "1.234"),
                                        ("250,000", "250.000", "250000")])
def test_ambiguous_thousands_need_document_evidence(text, fr, en):
    reading = read_number(text)
    assert reading.value is None and reading.candidates == {"fr": Decimal(fr), "en": Decimal(en)}


@pytest.mark.parametrize("text", ["12,5,0", "1.23.4", "1 23", "--3", "+-3", "1,2.3,4", "1 234 5", ",5"])
def test_invalid_numbers_are_rejected(text):
    assert read_number(text).valid is False


def test_parse_cell_currency_percent_unit():
    cell = parse_cell("1 250,00 €")
    assert cell.number.value == Decimal("1250.00") and cell.currencies == {"EUR"}
    assert parse_cell("20 %").percent and parse_cell("20%").number.value == Decimal("20")
    assert parse_cell("$12.00").ambiguous_symbol and parse_cell("$12.00").currencies == set()
    assert parse_cell("12.00 USD").currencies == {"USD"} and parse_cell("15 DH").currencies == {"MAD"}
    assert parse_cell("2,5 kg").extra == ["kg"]


def test_no_float_arithmetic_in_service():
    source = Path(service.__file__).read_text(encoding="utf-8")
    assert "float(" not in source


# --- Scénarios PDF ----------------------------------------------------------------------------------------

@needs_ttf
def test_single_line_french_invoice(tmp_path):
    result = run(tmp_path, invoice(FR_COLUMNS, [["1", "Prestation de conseil", "3", "450,00", "20 %", "1 350,00"]],
                                   [("Total HT", "1 350,00 €"), ("TVA 20 %", "270,00 €"),
                                    ("Total TTC", "1 620,00 €")]))
    assert result["status"] == "complete" and result["requires_review"] is False
    assert result["currency"] == "EUR" and result["number_format"] == "fr"
    [line] = result["lines"]
    assert line == {**line, "line_number": 1, "line_number_source": "document",
                    "description": "Prestation de conseil", "quantity": "3", "unit_price": "450.00",
                    "line_total": "1350.00", "vat_rate": "20", "vat_amount_calculated": "270.00",
                    "confidence": "high", "issues": []}
    assert line["checks"]["arithmetic"]["status"] == "ok"
    assert [c["status"] for c in result["checks"]] == ["ok", "ok", "ok", "ok"]
    assert line["source"]["rows"][0]["text"] == "1 Prestation de conseil 3 450,00 20 % 1 350,00"
    assert result["persisted"] is False


@needs_ttf
def test_multiple_lines_multiline_descriptions_and_multiple_vat(tmp_path):
    rows = [["1", ["Ramette papier A4", "80 g, carton de 5"], "2", "24,50", "20 %", "49,00"],
            ["2", "Stylo bille bleu", "10", "1,20", "20 %", "12,00"],
            ["3", ["Livre technique", "édition 2026", "relié"], "1", "35,00", "5,5 %", "35,00"]]
    result = run(tmp_path, invoice(FR_COLUMNS, rows, [("Total HT", "96,00 €"), ("TVA 20 %", "12,20 €"),
                                                     ("TVA 5,5 %", "1,93 €"), ("Total TTC", "110,13 €")]))
    assert result["status"] == "complete"
    lines = result["lines"]
    assert [l["description"] for l in lines] == ["Ramette papier A4 80 g, carton de 5", "Stylo bille bleu",
                                                 "Livre technique édition 2026 relié"]
    assert [len(l["source"]["rows"]) for l in lines] == [2, 1, 3]
    assert result["totals"]["vat_breakdown_calculated"] == [{"rate": "5.5", "amount": "1.93"},
                                                           {"rate": "20", "amount": "12.20"}]
    assert {c["code"]: c["status"] for c in result["checks"]} == {
        "subtotal_ht_vs_lines": "ok", "vat_5.5%": "ok", "vat_20%": "ok", "vat_total_vs_lines": "ok",
        "total_ttc_vs_subtotal_plus_vat": "ok"}


def test_english_invoice_usd(tmp_path):
    rows = [["Annual software licence", "2", "1,250.00", "2,500.00"],
            ["Support hours", "7.5", "80.00", "600.00"]]
    result = run(tmp_path, invoice([*EN_COLUMNS[:3], ("Amount (USD)", 378, 460, "r")], rows,
                                   [("Subtotal", "3,100.00"), ("VAT 20%", "620.00"), ("Total", "3,720.00 USD")],
                                   title="INVOICE No. INV-2026-77"))
    # Lignes vérifiées par le sous-total : complet. La TVA du document reste non contrôlable (aucun taux par ligne).
    assert result["status"] == "complete"
    assert result["number_format"] == "en" and result["currency"] == "USD"
    assert [(l["quantity"], l["unit_price"], l["line_total"]) for l in result["lines"]] == [
        ("2", "1250.00", "2500.00"), ("7.5", "80.00", "600.00")]
    assert all(l["confidence"] == "high" and l["vat_rate"] is None for l in result["lines"])
    checks = {c["code"]: c["status"] for c in result["checks"]}
    assert checks["subtotal_ht_vs_lines"] == "ok" and checks["total_ttc_vs_subtotal_plus_vat"] == "ok"
    assert checks["vat_total_vs_lines"] == "not_checkable"


def test_moroccan_dirham_with_space_thousands(tmp_path):
    columns = [("Réf.", 40, 90, "l"), ("Désignation", 96, 250, "l"), ("Qté", 258, 296, "r"),
               ("Unité", 304, 340, "l"), ("Prix unitaire HT", 346, 420, "r"), ("Total HT", 428, 500, "r")]
    rows = [["CAB-25", "Câble 3G2,5 mm²", "120", "m", "8,75", "1 050,00"],
            ["DISJ-16", "Disjoncteur 16 A", "12", "pce", "65,00", "780,00"]]
    result = run(tmp_path, invoice(columns, rows, [("Total HT", "1 830,00 DH"), ("TVA 20 %", "366,00 DH"),
                                                   ("Total TTC", "2 196,00 DH")]))
    assert result["currency"] == "MAD" and result["status"] == "complete"
    first, second = result["lines"]
    assert (first["reference"], first["description"], first["unit"]) == ("CAB-25", "Câble 3G2,5 mm²", "m")
    assert (second["reference"], second["unit"], second["line_total"]) == ("DISJ-16", "pce", "780.00")
    assert [l["line_number_source"] for l in result["lines"]] == ["sequence", "sequence"]
    assert [l["line_number"] for l in result["lines"]] == [1, 2]
    assert result["checks"][0]["status"] == "ok"


@needs_ttf
def test_pound_sterling_symbol(tmp_path):
    rows = [["Consulting day", "2", "£650.00", "£1,300.00"]]
    result = run(tmp_path, invoice(EN_COLUMNS, rows, [("Subtotal", "£1,300.00"), ("Total", "£1,300.00")]))
    assert result["currency"] == "GBP" and result["lines"][0]["currency"] == "GBP"
    assert result["lines"][0]["line_total"] == "1300.00"


def test_dollar_without_code_is_not_identified(tmp_path):
    rows = [["Widget", "4", "$10.00", "$40.00"]]
    result = run(tmp_path, invoice(EN_COLUMNS, rows, [("Subtotal", "$40.00")]))
    assert result["currency"] is None
    assert any("« $ »" in w for w in result["warnings"])
    assert result["lines"][0]["line_total"] == "40.00"


def test_conflicting_currencies_are_not_chosen(tmp_path):
    rows = [["Article A", "1", "10.00 EUR", "10.00 EUR"], ["Article B", "1", "10.00 USD", "10.00 USD"]]
    result = run(tmp_path, invoice(EN_COLUMNS, rows, [("Subtotal", "20.00")]))
    assert result["currency"] is None
    assert any("Plusieurs devises" in w for w in result["warnings"])


def test_percent_discount_is_applied(tmp_path):
    columns = [("Désignation", 40, 230, "l"), ("Qté", 238, 276, "r"), ("PU HT", 284, 340, "r"),
               ("Remise %", 348, 400, "r"), ("Montant HT", 408, 480, "r")]
    rows = [["Chaise de bureau", "4", "120,00", "10", "432,00"],
            ["Lampe LED", "3", "19,99", "", "59,97"]]
    result = run(tmp_path, invoice(columns, rows, [("Total HT", "491,97 EUR")]))
    first, second = result["lines"]
    assert first["discount_percent"] == "10" and first["checks"]["arithmetic"]["expected_line_total"] == "432.00"
    assert second["discount_percent"] is None and second["confidence"] == "high"
    assert result["checks"][0]["status"] == "ok"


def test_discount_without_explicit_kind_is_not_guessed(tmp_path):
    columns = [("Désignation", 40, 230, "l"), ("Qté", 238, 276, "r"), ("PU HT", 284, 340, "r"),
               ("Remise", 348, 400, "r"), ("Montant HT", 408, 480, "r")]
    result = run(tmp_path, invoice(columns, [["Chaise", "4", "120,00", "48,00", "432,00"]]))
    [line] = result["lines"]
    assert line["discount_percent"] is None and "discount_kind_unknown" in line["issues"]
    assert line["checks"]["arithmetic"]["status"] == "not_checkable" and line["confidence"] == "medium"
    assert result["status"] == "partial"


def test_decimal_quantities_and_units_in_quantity_column(tmp_path):
    columns = [("Désignation", 40, 230, "l"), ("Quantité", 238, 300, "r"), ("P.U.", 308, 360, "r"),
               ("Montant", 368, 440, "r")]
    rows = [["Farine T55", "2,5 kg", "1,90", "4,75"], ["Safran", "0,125 g", "16,00", "2,00"],
            ["Main d'œuvre", "1,75 h", "42,00", "73,50"]]
    result = run(tmp_path, invoice(columns, rows, [("Total HT", "80,25")]))
    assert [(l["quantity"], l["unit"]) for l in result["lines"]] == [("2.5", "kg"), ("0.125", "g"), ("1.75", "h")]
    assert all(l["checks"]["arithmetic"]["status"] == "ok" for l in result["lines"])
    assert result["number_format"] == "fr"


@needs_ttf
def test_calculation_errors_are_flagged_not_corrected(tmp_path):
    rows = [["1", "Câble réseau", "3", "12,00", "20 %", "38,00"],
            ["2", "Switch 8 ports", "1", "49,90", "20 %", "49,90"]]
    result = run(tmp_path, invoice(FR_COLUMNS, rows, [("Total HT", "90,00 €"), ("TVA 20 %", "17,58 €"),
                                                     ("Total TTC", "105,48 €")]))
    first, second = result["lines"]
    assert first["line_total"] == "38.00"  # valeur du document conservée
    assert first["checks"]["arithmetic"] == {"status": "mismatch", "expected_line_total": "36.00",
                                             "difference": "2.00"}
    assert first["confidence"] == "low" and second["confidence"] == "high"
    checks = {c["code"]: c for c in result["checks"]}
    assert checks["subtotal_ht_vs_lines"]["status"] == "mismatch"
    assert checks["subtotal_ht_vs_lines"]["calculated"] == "87.90"
    assert checks["total_ttc_vs_subtotal_plus_vat"]["status"] == "mismatch"
    assert result["status"] == "partial" and result["requires_review"] is True
    assert any("Ligne 1 : confiance low" in w for w in result["warnings"])


def test_line_vat_amount_column_is_checked(tmp_path):
    columns = [("Description", 40, 210, "l"), ("Qty", 218, 250, "r"), ("Unit price", 258, 310, "r"),
               ("VAT %", 318, 350, "r"), ("VAT amount", 358, 410, "r"), ("Amount", 418, 480, "r")]
    rows = [["Router", "2", "100.00", "20", "40.00", "200.00"], ["Cable", "5", "4.00", "20", "5.00", "20.00"]]
    result = run(tmp_path, invoice(columns, rows))
    first, second = result["lines"]
    assert first["checks"]["vat"] == "ok" and second["checks"]["vat"] == "mismatch"
    assert "vat_amount_mismatch" in second["issues"] and second["confidence"] == "low"


def test_ambiguous_number_resolved_by_document_format(tmp_path):
    columns = [("Désignation", 40, 230, "l"), ("Qté", 238, 276, "r"), ("PU", 284, 340, "r"),
               ("Montant", 348, 420, "r")]
    result = run(tmp_path, invoice(columns, [["Vis inox", "1,250", "2,00", "2,50"]], [("Total HT", "2,50")]))
    assert result["number_format"] == "fr"
    assert result["lines"][0]["quantity"] == "1.250" and result["lines"][0]["confidence"] == "high"


def test_ambiguous_number_without_evidence_is_not_read(tmp_path):
    columns = [("Désignation", 40, 230, "l"), ("Qté", 238, 276, "r"), ("PU", 284, 340, "r"),
               ("Montant", 348, 420, "r")]
    result = run(tmp_path, invoice(columns, [["Vis inox", "1,250", "2", "2,500"]]))
    [line] = result["lines"]
    assert result["number_format"] == "unknown"
    assert line["quantity"] is None and line["line_total"] is None
    assert "ambiguous_number" in line["issues"] and line["confidence"] == "low"


def test_mixed_formats_are_reported(tmp_path):
    columns = [("Item", 40, 230, "l"), ("Qty", 238, 276, "r"), ("Price", 284, 340, "r"), ("Amount", 348, 420, "r")]
    rows = [["A", "1", "12,50", "12,50"], ["B", "1", "7.25", "7.25"], ["C", "1", "1,000", "1,000"]]
    result = run(tmp_path, invoice(columns, rows))
    assert result["number_format"] == "mixed"
    assert result["lines"][2]["quantity"] == "1" and result["lines"][2]["unit_price"] is None
    assert any("mélangés" in w for w in result["warnings"])


def test_invalid_values_and_missing_amount(tmp_path):
    columns = [("Désignation", 40, 230, "l"), ("Qté", 238, 276, "r"), ("PU", 284, 340, "r"),
               ("Montant", 348, 420, "r")]
    rows = [["Article illisible", "2", "1O,OO", "20,00"], ["Article sans montant", "1", "5,00", ""]]
    result = run(tmp_path, invoice(columns, rows))
    first, second = result["lines"]
    assert first["unit_price"] is None and {"invalid_number", "unexpected_text"} <= set(first["issues"])
    assert first["checks"]["arithmetic"]["status"] == "not_checkable" and first["confidence"] == "low"
    assert second["line_total"] is None and "missing_line_total" in second["issues"]
    assert result["status"] == "partial"


def test_typographic_dashes_and_negative_amounts():
    words = [service.Word(40, 10, 90, 20, "Sous­total"), service.Word(300, 10, 340, 20, "−5,00")]
    label, value = service.split_label_value(service.group_rows(words, 1)[0])
    assert (label, value) == ("Sous-total", "-5,00") and read_number(value).value == Decimal("-5.00")


def test_global_discount_is_not_supported(tmp_path):
    columns = [("Désignation", 40, 230, "l"), ("Qté", 238, 276, "r"), ("PU", 284, 340, "r"),
               ("Montant HT", 348, 420, "r")]
    result = run(tmp_path, invoice(columns, [["Article", "2", "50,00", "100,00"]],
                                   [("Sous-total", "100,00"), ("Remise 5 %", "-5,00"), ("Total HT", "95,00")]))
    assert result["status"] == "partial"
    assert any("Remise globale" in w for w in result["warnings"])
    assert result["totals"]["document_subtotal_ht"] is None  # deux sous-totaux différents : ambigu


def test_missing_totals_keep_lines_but_not_complete(tmp_path):
    result = run(tmp_path, invoice(EN_COLUMNS, [["Widget", "2", "5.00", "10.00"]]))
    assert result["status"] == "partial" and result["lines"][0]["confidence"] == "high"
    assert result["checks"][0] == {"code": "subtotal_ht_vs_lines", "status": "not_checkable",
                                   "calculated": "10.00", "document": None}


def test_table_continued_with_repeated_header(tmp_path):
    builder = Builder()
    builder.text("FACTURE N° F-2")
    builder.table(EN_COLUMNS, [["Item A", "1", "10.00", "10.00"], ["Item B", "2", "5.00", "10.00"]])
    builder.new_page()
    builder.table(EN_COLUMNS, [["Item C", "3", "1.00", "3.00"]])
    builder.totals([("Subtotal", "23.00")])
    result = run(tmp_path, builder.bytes())
    assert [l["description"] for l in result["lines"]] == ["Item A", "Item B", "Item C"]
    assert [l["source"]["page"] for l in result["lines"]] == [1, 1, 2]
    assert result["checks"][0]["status"] == "ok"
    assert any("page 1" in w for w in result["warnings"])  # page 1 sans totaux : signalé


def test_table_continued_without_header_is_not_guessed(tmp_path):
    builder = Builder()
    builder.table(EN_COLUMNS, [["Item A", "1", "10.00", "10.00"]])
    builder.new_page()
    builder.text("Item B        2        5.00        10.00")
    result = run(tmp_path, builder.bytes())
    assert [l["description"] for l in result["lines"]] == ["Item A"]
    assert result["status"] == "partial"


def test_overflowing_description_stays_whole(tmp_path):
    columns = [("Désignation", 40, 230, "l"), ("Qté", 238, 276, "r"), ("P.U. HT", 284, 340, "r"),
               ("Montant HT", 348, 420, "r")]
    long = "Ramette papier A4 qualité supérieure extra blanche recyclée"
    result = run(tmp_path, invoice(columns, [[long, "2", "24,50", "49,00"]], [("Total HT", "49,00")]))
    [line] = result["lines"]
    assert (line["description"], line["quantity"], line["confidence"]) == (long, "2", "high")


def test_text_after_table_is_not_merged_into_last_line(tmp_path):
    builder = Builder()
    builder.table(EN_COLUMNS, [["Item A", "1", "10.00", "10.00"]])
    builder.y += 40
    builder.text("Payment within 30 days, bank transfer only.")
    result = run(tmp_path, builder.bytes())
    assert result["lines"][0]["description"] == "Item A"
    assert any("Texte ignoré" in w for w in result["warnings"])


@pytest.mark.parametrize("data,reason", [
    (lambda: scanned_pdf(), "no_native_text"),
    (lambda: invoice([("Objet", 40, 200, "l")], [["Lettre de relance sans tableau"]]), "no_table_header"),
    (lambda: invoice(EN_COLUMNS, [], [("Total", "0.00")]), "no_line_items"),
])
def test_uninterpretable_documents_abstain(tmp_path, data, reason):
    result = run(tmp_path, data())
    assert result["status"] == "abstained" and result["abstention_reason"] == reason
    assert result["lines"] == [] and result["requires_review"] is True and result["warnings"]


def test_too_many_pages_abstain(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "MAX_PAGES", 1)
    builder = Builder()
    builder.new_page()
    result = run(tmp_path, builder.bytes())
    assert result["abstention_reason"] == "too_many_pages"


def test_extraction_is_deterministic(tmp_path):
    data = invoice(EN_COLUMNS, [["Widget", "2", "5.00", "10.00"]], [("Subtotal", "10.00")])
    assert run(tmp_path, data, "a.pdf") == run(tmp_path, data, "b.pdf")


# --- Précision mesurée sur un corpus synthétique généré --------------------------------------------------

def money_text(value, fmt, thousands):
    text = f"{value:,.2f}"
    if fmt == "en":
        return text
    return text.replace(",", "\u0001").replace(".", ",").replace("\u0001", thousands)


def quantity_text(value, fmt):
    text = format(value.normalize(), "f")
    return text.replace(".", ",") if fmt == "fr" else text


def generated_case(seed):
    rnd = random.Random(seed)
    fmt = rnd.choice(["fr", "en"])
    currency = rnd.choice(["EUR", "MAD", "USD", "GBP"])
    thousands = rnd.choice([" ", "."]) if fmt == "fr" else ","
    with_discount, with_vat = rnd.random() < 0.3, rnd.random() < 0.6
    names = ["Ramette papier", "Toner noir", "Câble HDMI 2 m", "Clavier sans fil", "Écran 24 pouces",
             "Prestation d'installation", "Licence annuelle", "Support technique", "Disque SSD 1 To",
             "Chaise ergonomique", "Bureau réglable", "Lampe de bureau LED"]
    lines, truth = rnd.randint(1, 8), []
    for _ in range(lines):
        quantity = Decimal(rnd.choice(["1", "2", "3", "5", "10", "12", "2.5", "0.75", "1.25"]))
        price = Decimal(rnd.randint(50, 250000)) / 100
        discount = Decimal(rnd.choice(["0", "5", "10", "15"])) if with_discount else Decimal("0")
        rate = Decimal(rnd.choice(["20", "10", "5.5", "14", "7"])) if with_vat else None
        total = (quantity * price * (100 - discount) / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
        description = [rnd.choice(names)] + (["réf. fournisseur " + str(rnd.randint(1000, 9999))]
                                             if rnd.random() < 0.25 else [])
        truth.append({"description": " ".join(description), "quantity": quantity, "unit_price": price,
                      "discount": discount if with_discount and discount else None, "vat_rate": rate,
                      "line_total": total, "parts": description})
    labels = ({"desc": "Désignation", "qty": "Qté", "pu": "P.U. HT", "disc": "Remise %", "vat": "TVA %",
               "amount": "Montant HT"} if fmt == "fr" else
              {"desc": "Description", "qty": "Qty", "pu": "Unit price", "disc": "Disc. %", "vat": "VAT %",
               "amount": f"Amount ({currency})"})
    columns, x = [(labels["desc"], 40, 220, "l")], 230
    for key in ("qty", "pu") + (("disc",) if with_discount else ()) + (("vat",) if with_vat else ()) + ("amount",):
        width = 70 if key in ("pu", "amount") else 48
        columns.append((labels[key], x, x + width, "r"))
        x += width + rnd.randint(8, 16)
    rows = []
    for item in truth:
        row = [item["parts"], quantity_text(item["quantity"], fmt), money_text(item["unit_price"], fmt, thousands)]
        if with_discount:
            row.append(format(item["discount"], "f") if item["discount"] else "")
        if with_vat:
            row.append(quantity_text(item["vat_rate"], fmt) + " %")
        row.append(money_text(item["line_total"], fmt, thousands))
        rows.append(row)
    subtotal = sum((t["line_total"] for t in truth), Decimal("0"))
    code = {"EUR": "EUR", "MAD": "MAD", "USD": "USD", "GBP": "GBP"}[currency]
    totals = [("Total HT" if fmt == "fr" else "Subtotal", money_text(subtotal, fmt, thousands) + " " + code)]
    data = invoice(columns, rows, totals, fontsize=rnd.choice([8.0, 9.0, 10.0]))
    return data, truth, currency


FIELDS = ("description", "quantity", "unit_price", "discount", "vat_rate", "line_total")


def measure(tmp_path, cases=60):
    expected_lines = found_lines = matched_lines = 0
    correct = dict.fromkeys(FIELDS, 0)
    currency_ok = 0
    for seed in range(cases):
        data, truth, currency = generated_case(seed)
        result = run(tmp_path, data, f"c{seed}.pdf")
        expected_lines += len(truth)
        found_lines += len(result["lines"])
        currency_ok += result["currency"] == currency
        for want, got in zip(truth, result["lines"]):
            matched_lines += 1
            observed = {"description": got["description"],
                        "quantity": Decimal(got["quantity"]) if got["quantity"] else None,
                        "unit_price": Decimal(got["unit_price"]) if got["unit_price"] else None,
                        "discount": Decimal(got["discount_percent"]) if got["discount_percent"] else None,
                        "vat_rate": Decimal(got["vat_rate"]) if got["vat_rate"] else None,
                        "line_total": Decimal(got["line_total"]) if got["line_total"] else None}
            for name in FIELDS:
                correct[name] += observed[name] == want[name]
    return {"documents": cases, "lines_expected": expected_lines, "lines_found": found_lines,
            "field_accuracy": {name: correct[name] / matched_lines for name in FIELDS},
            "currency_accuracy": currency_ok / cases}


def test_measured_accuracy_on_generated_corpus(tmp_path):
    metrics = measure(tmp_path)
    print("\nMESURE A1", metrics)
    assert metrics["lines_found"] == metrics["lines_expected"]
    assert all(value == 1.0 for value in metrics["field_accuracy"].values()), metrics
    if HAS_TTF:
        assert metrics["currency_accuracy"] == 1.0


# --- Route HTTP en lecture seule -------------------------------------------------------------------------

def upload(client, content, name="facture.pdf", document_type="invoice"):
    response = client.post(f"{BASE_URL}/upload", files={"file": (name, content, "application/octet-stream")},
                           data={"document_type": document_type, "supplier": "Fournisseur synthétique"})
    assert response.status_code == 201, response.text
    return response.json()


def counts(isolated_app):
    with isolated_app["sessions"]() as session:
        return tuple(session.scalar(select(func.count()).select_from(model))
                     for model in (Document, Invoice, InvoiceItem, ExtractionResult))


def test_route_returns_preview_without_any_write(client, isolated_app):
    data = invoice(EN_COLUMNS, [["Widget", "2", "5.00", "10.00"], ["Gadget", "1", "7.50", "7.50"]],
                   [("Subtotal", "17.50 EUR")])
    document = upload(client, data)
    before = counts(isolated_app)
    response = client.get(f"{BASE_URL}/{document['id']}/line-items")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["document_id"] == document["id"] and body["supplier"] == "Fournisseur synthétique"
    extraction = body["extraction"]
    assert extraction["status"] == "complete" and extraction["persisted"] is False
    assert [l["line_total"] for l in extraction["lines"]] == ["10.00", "7.50"]
    assert extraction["checks"][0]["status"] == "ok" and extraction["currency"] == "EUR"
    assert counts(isolated_app) == before == (1, 0, 0, 0)
    with isolated_app["sessions"]() as session:
        assert session.get(Document, document["id"]).status == "registered"
    isolated_app["getter"].assert_not_called()  # jamais d'OCR


def test_route_abstains_on_scanned_pdf(client, isolated_app):
    document = upload(client, scanned_pdf())
    response = client.get(f"{BASE_URL}/{document['id']}/line-items")
    assert response.status_code == 200
    assert response.json()["extraction"]["abstention_reason"] == "no_native_text"
    isolated_app["getter"].assert_not_called()


def test_route_refuses_images_and_non_invoices(client):
    from PIL import Image
    import io
    with Image.new("RGB", (60, 30), "white") as image:
        stream = io.BytesIO()
        image.save(stream, format="PNG")
    image_document = upload(client, stream.getvalue(), "scan.png")
    response = client.get(f"{BASE_URL}/{image_document['id']}/line-items")
    assert response.status_code == 415
    order = upload(client, invoice(EN_COLUMNS, [["Widget", "1", "1.00", "1.00"]]), document_type="purchase_order")
    response = client.get(f"{BASE_URL}/{order['id']}/line-items")
    assert response.status_code == 422 and response.json() == {"detail": "Cette opération est réservée aux factures."}


def test_route_missing_document_or_file(client, isolated_app):
    assert client.get(f"{BASE_URL}/99999/line-items").status_code == 404
    document = upload(client, invoice(EN_COLUMNS, [["Widget", "1", "1.00", "1.00"]]))
    (isolated_app["storage"] / document["filename"]).unlink()
    assert client.get(f"{BASE_URL}/{document['id']}/line-items").status_code == 404


def test_route_failure_is_sanitized(client, monkeypatch):
    document = upload(client, invoice(EN_COLUMNS, [["Widget", "1", "1.00", "1.00"]]))

    def fail(_path):
        raise RuntimeError("chemin interne privé")
    monkeypatch.setattr(documents, "extract_line_items", fail)
    response = client.get(f"{BASE_URL}/{document['id']}/line-items")
    assert response.status_code == 422
    assert response.json() == {"detail": "Impossible d'extraire les lignes du document."}


def test_openapi_keeps_existing_routes_and_adds_preview(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "get" in paths[f"{BASE_URL}/{{document_id}}/line-items"]
    for suffix in ("download", "text", "ocr", "extract", "fields", "saved-fields"):
        assert "get" in paths[f"{BASE_URL}/{{document_id}}/{suffix}"]
    assert "post" in paths[f"{BASE_URL}/{{document_id}}/analyze-and-save"]

@pytest.mark.parametrize("second_confidence, expected", [(.98, 2), (.40, 0)])
def test_contextual_spatial_recovers_a_merged_header_without_inventing_cells(second_confidence, expected):
    from backend.app.services.ocr_service import group_spatial_blocks

    def block(x, y, width, text, confidence=.98):
        return ([(x, y), (x + width, y), (x + width, y + 12), (x, y + 12)], text, confidence)

    detections = [block(20, 15, 370, "Description Qty Unit Price Total"),
                  block(20, 36, 110, "Total Care brackets"), block(201, 36, 9, "2"),
                  block(263, 36, 32, "12,50"), block(366, 36, 36, "25,00"),
                  block(20, 50, 80, "matte finish"), block(20, 69, 75, "Pine board"),
                  block(201, 69, 9, "4", second_confidence), block(263, 69, 32, "10,00"),
                  block(366, 69, 36, "40,00"), block(20, 89, 75, "Wrong sum"),
                  block(201, 89, 9, "3"), block(263, 89, 32, "15,00"), block(366, 89, 36, "44,00")]
    rows = group_spatial_blocks(detections)
    assert service.extract_spatial_preview(rows)["lines"] == []
    report = service.extract_spatial_preview(rows, contextual=True, page_number=3)
    assert len(report["lines"]) == expected
    if expected:
        first, second = report["lines"]
        assert first["description"] == "Total Care brackets matte finish"
        assert first["quantity"] == "2" and first["line_total"] == "25.00"
        assert second["description"] == "Pine board"
        assert {row["page"] for row in first["source"]["rows"]} == {3}
        assert first["source"]["cells"]["quantity"][0]["polygon"][0] == (201.0, 36.0)

