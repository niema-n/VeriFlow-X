"""Structures de tableaux (PDF et mots fictifs) : en-têtes fusionnés ou sur deux lignes, totaux, avoirs, ambiguïtés."""

import pymupdf
import pytest

from backend.app.services import line_item_extraction_service as lines
from backend.app.services import procurement_extraction_service as procurement

X = (40, 110, 286, 370, 470)


def pdf(tmp_path, header, rows, totals=(), x=X, header_x=None):
    path = tmp_path / "t.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        for at, cell in zip(header_x or x, header):
            page.insert_text((at, 120), cell, fontsize=10)
        for index, row in enumerate(rows):
            for at, cell in zip(x, row):
                page.insert_text((at, 146 + 22 * index), cell, fontsize=10)
        for index, (label, value) in enumerate(totals):
            page.insert_text((330, 146 + 22 * (len(rows) + index) + 8), label, fontsize=10)
            page.insert_text((470, 146 + 22 * (len(rows) + index) + 8), value, fontsize=10)
        doc.save(path)
    return path


ROWS = [["AB-1", "Bureau chêne", "2", "150,00", "300,00"], ["CD-2", "Chaise noire", "4", "25,00", "100,00"]]


def values(result):
    return [(line.get("reference"), line["quantity"], line["line_total"]) for line in result["lines"]]


EXPECTED = [("AB-1", "2", "300.00"), ("CD-2", "4", "100.00")]


@pytest.mark.parametrize("header", [
    ["Réf.", "Désignation", "Qté", "PU HT", "Total HT"],
    ["Code article", "Libellé article", "Quantité", "Prix net HT", "Montant net HT"],
    ["Article No.", "Description", "Quantity", "Net price", "Net amount"],
    ["SKU", "Product", "Qty", "Gross unit price", "Gross amount"],
    ["Ref", "Bezeichnung", "Menge", "Einzelpreis netto", "Gesamtpreis netto"],
    ["Ref", "Descripción", "Cantidad", "Precio neto", "Importe neto"],
])
def test_price_and_amount_columns_in_four_languages(tmp_path, header):
    assert values(lines.extract_line_items(pdf(tmp_path, header, ROWS))) == EXPECTED


@pytest.mark.parametrize("header, at", [
    (["Référence article", "Libellé", "Quantité", "PU HT", "Total HT"], (40, 124, 286, 393, 470)),   # fusionnés
    (["Item reference", "Product", "Qty", "Unit price", "Amount"], (40, 114, 286, 370, 470)),
])
def test_headers_too_close_to_be_separate_cells(tmp_path, header, at):
    result = lines.extract_line_items(pdf(tmp_path, header, ROWS, x=(40, at[1], *at[2:])))
    assert values(result) == EXPECTED


@pytest.mark.parametrize("label", ["Total HT", "Net total", "Total net", "Order total", "Gross total", "Sub total",
                                   "Zwischensumme", "Gesamtbetrag", "Total factura", "Total TTC", "Amount due"])
def test_a_totals_row_is_never_an_item_line(tmp_path, label):
    result = lines.extract_line_items(pdf(tmp_path, ["Réf", "Désignation", "Qté", "PU HT", "Total HT"], ROWS,
                                          totals=[(label, "400,00 EUR")]))
    assert values(result) == EXPECTED
    assert not any("sans désignation" in w for w in result["warnings"])


def test_an_amount_alone_is_reported_and_never_becomes_an_empty_line(tmp_path):
    result = lines.extract_line_items(pdf(tmp_path, ["Réf", "Désignation", "Qté", "PU HT", "Total HT"],
                                          [*ROWS, ["", "", "", "", "999,00"]]))
    assert len(result["lines"]) == 2 and any("non retenue" in w for w in result["warnings"])


def test_header_written_on_two_lines(tmp_path):
    path = tmp_path / "two.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        for at, top, bottom in zip(X, ("", "", "", "Prix", "Montant"), ("Réf", "Désignation", "Qté", "unitaire", "HT")):
            page.insert_text((at, 110), top, fontsize=10) if top else None
            page.insert_text((at, 122), bottom, fontsize=10)
        for index, row in enumerate(ROWS):
            for at, cell in zip(X, row):
                page.insert_text((at, 150 + 22 * index), cell, fontsize=10)
        doc.save(path)
    assert values(lines.extract_line_items(path)) == EXPECTED


def test_credit_note_quantities_are_accepted_when_the_amount_is_negative(tmp_path):
    result = lines.extract_line_items(pdf(tmp_path, ["Réf", "Désignation", "Qté", "PU HT", "Total HT"],
                                          [["AB-1", "Retour bureau", "-2", "150,00", "-300,00"]]))
    (line,) = result["lines"]
    assert line["quantity"] == "-2" and "out_of_range" not in line["issues"]


def test_three_decimal_price_is_resolved_only_by_the_arithmetic(tmp_path):
    header = ["Réf", "Désignation", "Qté", "PU HT", "Total HT"]
    (line,) = lines.extract_line_items(pdf(tmp_path, header, [["AB-1", "Vis", "1000", "12.345", "12345"]]))["lines"]
    assert line["unit_price"] == "12.345"
    (line,) = lines.extract_line_items(pdf(tmp_path, header, [["AB-1", "Vis", "2", "12.345", "999"]]))["lines"]
    assert line["unit_price"] is None


def test_delivery_note_with_merged_header(tmp_path):
    result = procurement.extract_procurement_document(
        pdf(tmp_path, ["Référence article", "Libellé", "Quantité livrée"], [["AB-1", "Bureau", "2"]],
            x=(40, 124, 370)), "delivery_note")
    assert result["lines"][0]["delivered_quantity"] == "2" and result["lines"][0]["reference"] == "AB-1"


def test_a_prose_sentence_is_not_a_header(tmp_path):
    path = pdf(tmp_path, ["Merci de régler le montant total avant la fin du mois"], ROWS, x=X, header_x=(40,))
    assert lines.extract_line_items(path)["lines"] == []


@pytest.mark.parametrize("label", ["Total TTC", "Net à payer", "Importe total"])
def test_a_total_falling_under_the_quantity_column_is_not_a_line(tmp_path, label):
    order = ["Montant HT", "PU HT", "Désignation", "Réf", "Qté"]           # quantité tout à droite
    rows = [[r[4], r[3], r[1], r[0], r[2]] for r in ROWS]
    result = lines.extract_line_items(pdf(tmp_path, order, rows, totals=[(label, "400,00 EUR")],
                                          x=(40, 130, 230, 350, 470)))
    assert values(result) == EXPECTED
