from decimal import Decimal

import pymupdf

from scripts.v3_p14ter.benchmark import line_scores
from scripts.v3_p14ter.pipeline import Page, amount, analyze, geometry, printed_totals, reconstruct


def block(x, y, width, text, confidence=.98):
    box = (x, y, x + width, y + 10)
    return dict(text=text, layout_box=box, confidence=confidence,
                polygon=[box[:2], (box[2], box[1]), box[2:], (box[0], box[3])])


def fixture_page(*rows):
    return Page(1, 600, 800, "easyocr", list(rows))


def test_borderless_multiline_and_missing_quantity():
    page = fixture_page(
        [block(40, 100, 75, "Description"), block(260, 100, 25, "Qty"),
         block(350, 100, 55, "Unit price"), block(475, 100, 30, "Amount")],
        [block(40, 120, 95, "Professional support"), block(265, 120, 10, "2"),
         block(360, 120, 44, "1 234,50"), block(470, 120, 45, "2 469,00")],
        [block(40, 132, 66, "(annual plan)")],
        [block(40, 150, 75, "Installation"), block(360, 150, 36, "100,00"),
         block(475, 150, 36, "100,00")],
        [block(350, 175, 37, "Subtotal"), block(475, 175, 45, "2 569,00")],
    )
    first, second = reconstruct(page, *geometry(page))
    assert first["description"] == "Professional support (annual plan)"
    assert first["line_total"] == "2469.00"
    assert first["source"]["cells"]["description"][-1]["ocr_confidence"] == .98
    assert second["description"] == "Installation"
    assert second["quantity"] is None and second["line_total"] is None


def test_compact_row_requires_isolation_and_arithmetic():
    page = fixture_page(
        [block(40, 90, 185, "2 × Consulting @ 12.00"), block(475, 90, 28, "24.00")],
        [block(40, 110, 185, "3 × Consulting @ 12.00"), block(475, 110, 28, "30.00")],
        [block(40, 130, 185, "1 × Consulting @ 12.00"), block(475, 130, 28, "12.00", .3)],
    )
    line, = reconstruct(page, *geometry(page))
    assert (line["description"], line["quantity"], line["line_total"]) == ("Consulting", "2.00", "24.00")


def test_totals_respect_confidence_conflict_and_header_iban():
    page = fixture_page(
        [block(40, 110, 185, "IBAN: X123")],
        [block(350, 340, 55, "Subtotal"), block(470, 340, 65, "CHF 1'234.50")],
        [block(350, 360, 55, "VAT (20 %)"), block(475, 360, 45, "246.90", .3)],
        [block(350, 380, 55, "Total"), block(475, 380, 45, "1,481.40")],
        [block(350, 405, 65, "Amount due"), block(475, 405, 45, "1,441.40")],
    )
    assert printed_totals([page], {1: {}}) == dict(subtotal_ht=Decimal("1234.50"), vat_amount=None,
                                                   total_ttc=None)
    assert amount("1,234") is None


def test_native_end_to_end_and_inconsistent_financial_abstention(tmp_path):
    source = tmp_path / "invoice.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        for y, label, raw in [(80, "Invoice No:", "DEV-1202"), (100, "Invoice Date:", "25 February 2026"),
                              (370, "Subtotal", "100.00 EUR"), (390, "VAT 20%", "20.00 EUR"),
                              (410, "Total", "121.00 EUR")]:
            page.insert_text((40, y), label)
            page.insert_text((150 if y < 150 else 220, y), raw)
        doc.save(source)
    result = analyze(source)
    assert result["pages"][0].source == "pymupdf"
    assert result["pages"][0].rows[0][0]["confidence"] is None
    assert result["fields"]["invoice_date"] == "2026-02-25"
    assert result["fields"]["total_ttc"] is None
    assert result["fields"]["requires_review"]


def test_line_score_is_multiset_with_separate_amount_check():
    gold = [["Écran 24 pouces", "2", "140.00"], ["Écran 24 pouces", "1", "70"]]
    lines = [dict(description="Ecran 24 pouces", line_total=value) for value in ("70.00", "70.00", None)]
    assert line_scores(gold, lines) == dict(expected=2, predicted=3, tp=2, correct_amounts=1,
                                            unsupported_amounts=1, missing_amounts=1)
