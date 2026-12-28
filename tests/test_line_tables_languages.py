"""Tableaux de lignes allemands, espagnols et arabes : en-têtes et totaux (PDF fictifs)."""

import pymupdf
import pytest

from backend.app.services import line_item_extraction_service as lines

TABLES = {
    "de": (["Pos", "Bezeichnung", "Menge", "Einzelpreis", "Betrag"],
           [["1", "Schreibtisch Eiche", "2", "150,00", "300,00"], ["2", "Lampe", "4", "25,00", "100,00"]],
           [("Nettobetrag", "400,00"), ("MwSt 19 %", "76,00"), ("Gesamtbetrag", "476,00")]),
    "es": (["Ref", "Descripción", "Cantidad", "Precio unitario", "Importe"],
           [["A1", "Mesa de roble", "2", "150,00", "300,00"], ["A2", "Lámpara", "4", "25,00", "100,00"]],
           [("Base imponible", "400,00"), ("IVA 21 %", "84,00"), ("Total factura", "484,00")]),
}


def document(tmp_path, header, rows, totals):
    path = tmp_path / "t.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        columns = [50, 100, 300, 370, 480]
        for index, row in enumerate([header, *rows]):
            for x, cell in zip(columns, row):
                page.insert_text((x, 120 + 24 * index), cell, fontsize=10)
        for index, (label, value) in enumerate(totals):
            page.insert_text((300, 240 + 22 * index), label, fontsize=10)
            page.insert_text((480, 240 + 22 * index), value, fontsize=10)
        pdf.save(path)
    return path


@pytest.mark.parametrize("language", sorted(TABLES))
def test_lines_and_totals_are_read(tmp_path, language):
    header, rows, totals = TABLES[language]
    result = lines.extract_line_items(document(tmp_path, header, rows, totals))
    assert [(item["quantity"], item["unit_price"], item["line_total"]) for item in result["lines"]] == [
        ("2", "150.00", "300.00"), ("4", "25.00", "100.00")]
    assert result["totals"]["document_subtotal_ht"] == "400.00"
    assert result["totals"]["document_total_ttc"] == totals[-1][1].replace(",", ".")


@pytest.mark.parametrize("cell, kind", [("الوصف", "description"), ("الكمية", "quantity"), ("سعر الوحدة", "unit_price"),
                                        ("المبلغ", "amount"), ("الضريبة", "vat_rate")])
def test_arabic_headers_are_recognised(cell, kind):
    assert lines.classify_header_cell(cell)[0] == kind
