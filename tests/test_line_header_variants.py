"""En-têtes de colonnes : variantes génériques (casse, ponctuation, abréviations, ordre), PDF et pages OCR fictifs."""

import itertools

import pymupdf
import pytest

from backend.app.services import line_item_extraction_service as lines

REFERENCES = ["Item ref", "Item Ref.", "ITEM-REF", "Item reference", "Item code", "ItemCode", "Item number",
              "Product code", "Product Ref", "SKU", "SKU #", "Part No", "Part number", "P/N", "Stock code",
              "Référence article", "Réf. article", "REF. ART.", "Art. réf", "Code article", "Code produit",
              "Référence de l'article", "Référence produit", "N° article", "Réf", "Code",
              "Artikelnummer", "Art.-Nr.", "Artikel Nr", "Materialnummer",
              "Referencia", "Ref. artículo", "Código artículo", "Código de producto"]
OTHERS = {
    "description": ["Item description", "Product Description", "Libellé article", "Désignation des articles",
                    "Artikelbezeichnung", "Descripción del artículo", "Descripcién", "Item", "Article", "Désignation"],
    "quantity": ["Q'ty", "Qté facturée", "Invoiced quantity", "Qty.", "Menge", "Cantidad"],
    "unit": ["Unit of measure", "U.O.M.", "Unité", "Mengeneinheit", "Unidad de medida"],
    "unit_price": ["Unit cost", "Price each", "P.U. HT", "Prix unitaire net", "Einzelpreis netto", "Precio unit."],
    "discount": ["Remise %", "Discount rate", "Rabatt", "Dto."],
    "vat_rate": ["TVA %", "Taux TVA", "Tx TVA", "MwSt-Satz", "Tipo de IVA"],
    "amount": ["Line amount", "Total price", "Extended price", "Montant net HT", "Total ligne HT", "Importe neto"],
}
NOT_ITEM_REFERENCES = ["Ref commande", "Order ref", "Invoice No", "Votre référence", "Our ref", "Bon de commande",
                       "Delivery note ref", "N° facture", "Référence client", "Bestellnummer"]


@pytest.mark.parametrize("label", REFERENCES)
def test_item_reference_variants(label):
    assert lines.classify_header_cell(label)[0] == "reference"


@pytest.mark.parametrize("kind, label", [(k, v) for k, values in OTHERS.items() for v in values])
def test_other_column_variants(kind, label):
    assert lines.classify_header_cell(label)[0] == kind


@pytest.mark.parametrize("label", NOT_ITEM_REFERENCES)
def test_documentary_references_are_not_item_columns(label):
    assert lines.classify_header_cell(label)[0] != "reference"


CELLS = {"reference": ("Item ref", "AB-1"), "description": ("Description", "Bureau chêne"),
         "quantity": ("Qty", "2"), "unit_price": ("Unit price", "150,00"), "amount": ("Amount", "300,00")}


def table(tmp_path, order, header=None):
    path = tmp_path / "t.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for column, kind in zip((50, 140, 300, 370, 480), order):
            label, value = CELLS[kind]
            page.insert_text((column, 120), header if header and kind == "reference" else label, fontsize=10)
            page.insert_text((column, 146), value, fontsize=10)
        pdf.save(path)
    return lines.extract_line_items(path)["lines"]


@pytest.mark.parametrize("order", [order for index, order in enumerate(itertools.permutations(CELLS)) if index % 17 == 0])
def test_reference_column_is_read_wherever_it_stands(tmp_path, order):
    (line,) = table(tmp_path, order)
    assert (line["reference"], line["quantity"], line["line_total"]) == ("AB-1", "2", "300.00")


@pytest.mark.parametrize("header", ["Référence article", "Code article", "Product code", "SKU", "Código artículo",
                                    "Artikelnummer"])
def test_table_is_no_longer_rejected_for_its_reference_header(tmp_path, header):
    (line,) = table(tmp_path, list(CELLS), header)
    assert line["reference"] == "AB-1" and line["unit_price"] == "150.00"
