"""Phase B1 : bons de commande et bons de livraison (PDF à texte natif), documents 100 % synthétiques.

Aucune connexion PostgreSQL (SQLite en mémoire via conftest), aucune écriture en base, aucun document historique.
"""

import random
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from backend.app.api.routes import procurement
from backend.app.services import line_item_extraction_service as a1
from backend.app.services import procurement_extraction_service as service
from backend.app.services.procurement_extraction_service import (
    extract_procurement_document,
    parse_date,
)
from test_line_item_extraction import (
    BASE_URL,
    EN_COLUMNS,
    Builder,
    counts,
    invoice,
    money_text,
    quantity_text,
    scanned_pdf,
    upload,
)


PO, DN = "purchase_order", "delivery_note"
PO_FR = [("Réf.", 40, 90, "l"), ("Désignation", 96, 260, "l"), ("Qté commandée", 266, 330, "r"),
         ("P.U. HT", 336, 390, "r"), ("Montant HT", 396, 470, "r")]
DN_FR = [("Réf.", 40, 90, "l"), ("Désignation", 96, 260, "l"), ("Qté commandée", 266, 330, "r"),
         ("Qté livrée", 336, 390, "r"), ("Reliquat", 396, 450, "r")]


def document(header, columns, rows, footer=(), totals=(), pages=1):
    builder = Builder()
    for page in range(pages):
        if page:
            builder.new_page()
        for line in header:
            builder.text(line)
        builder.y += 10
        builder.table(columns, rows[page] if pages > 1 else rows)
        builder.totals(totals, x_label=300, x_right=470)
        for line in footer:
            builder.text(line)
    return builder.bytes()


def run(tmp_path, data, kind, name="doc.pdf"):
    path = tmp_path / name
    path.write_bytes(data)
    return extract_procurement_document(path, kind)


def field(lines, name):
    return [line[name] for line in lines]


PO_HEADER = ["BON DE COMMANDE N° BC-2026-0142", "Date de commande : 12/03/2026", "Fournisseur : Atelier Synthétique"]
DN_HEADER = ["BON DE LIVRAISON N° BL-2026-0077", "Date de livraison : 2026-03-18", "Votre commande : BC-2026-0142",
             "Fournisseur : Atelier Synthétique"]
PO_ROWS = [["A-100", "Vis inox M6 x 20", "250", "0,12", "30,00"],
           ["B-220", ["Rondelle plate", "zinguée diamètre 6"], "250", "0,04", "10,00"],
           ["C-310", "Cheville nylon", "12,5 kg", "8,40", "105,00"]]
DN_ROWS = [["A-100", "Vis inox M6 x 20", "250", "250", "0"],
           ["B-220", ["Rondelle plate", "zinguée diamètre 6"], "250", "200", "50"],
           ["C-310", "Cheville nylon", "12,5", "12,5", "0"]]
PO_TOTALS = [("Total HT", "145,00 EUR"), ("TVA 20 %", "29,00 EUR"), ("Total TTC", "174,00 EUR")]


# --- Bons de commande -------------------------------------------------------------------------------------

def test_purchase_order_with_several_items(tmp_path):
    result = run(tmp_path, document(PO_HEADER, PO_FR, PO_ROWS, totals=PO_TOTALS), PO)
    assert result["status"] == "complete" and result["confidence"] == "high" and result["warnings"] == []
    assert result["document_type"] == PO and result["persisted"] is False and result["version"] == "B1.2-final"
    assert (result["document_number"], result["document_date"]) == ("BC-2026-0142", "2026-03-12")
    assert result["supplier"] == "Atelier Synthétique" and result["currency"] == "EUR"
    assert result["purchase_order_reference"] is None and result["language"] == "fr"
    lines = result["lines"]
    assert field(lines, "reference") == ["A-100", "B-220", "C-310"]
    assert field(lines, "description") == ["Vis inox M6 x 20", "Rondelle plate zinguée diamètre 6", "Cheville nylon"]
    assert field(lines, "ordered_quantity") == ["250", "250", "12.5"]
    assert field(lines, "unit") == [None, None, "kg"]
    assert field(lines, "unit_price") == ["0.12", "0.04", "8.40"]
    assert field(lines, "line_total") == ["30.00", "10.00", "105.00"]
    assert all("quantity" not in line and "delivered_quantity" not in line for line in lines)
    assert all(line["checks"]["arithmetic"]["status"] == "ok" for line in lines)
    assert result["checks"] == [{"code": "subtotal_ht_vs_lines", "status": "ok", "calculated": "145.00",
                                 "document": "145.00"}]
    assert result["totals"]["document_total_ttc"] == "174.00"
    assert len(lines[1]["source"]["rows"]) == 2 and lines[1]["source"]["page"] == 1


def test_purchase_order_english_headers(tmp_path):
    columns = [("Item", 40, 220, "l"), ("Qty ordered", 228, 290, "r"), ("Unit price", 298, 370, "r"),
               ("Amount", 378, 460, "r")]
    header = ["PURCHASE ORDER", "Purchase Order No. PO-77", "Order date: 2026-04-02", "Supplier: Synthetic Supplies Ltd"]
    rows = [["Toner cartridge", "3", "1,250.00", "3,750.00"], ["Paper ream", "10", "4.50", "45.00"]]
    result = run(tmp_path, document(header, columns, rows, totals=[("Subtotal", "3,795.00 USD")]), PO)
    assert result["status"] == "complete" and result["language"] == "en" and result["number_format"] == "en"
    assert (result["document_number"], result["document_date"], result["currency"]) == ("PO-77", "2026-04-02", "USD")
    assert result["supplier"] == "Synthetic Supplies Ltd"
    assert field(result["lines"], "unit_price") == ["1250.00", "4.50"]
    assert field(result["lines"], "reference") == [None, None]  # absence de colonne référence : jamais inventée


def test_purchase_order_without_amount_column_is_partial(tmp_path):
    columns = [("Désignation", 40, 240, "l"), ("Qté", 248, 290, "r"), ("P.U. HT", 298, 370, "r")]
    result = run(tmp_path, document(PO_HEADER, columns, [["Vis", "10", "1,00"]]), PO)
    line = result["lines"][0]
    assert result["status"] == "partial" and line["confidence"] == "medium"
    assert line["line_total"] is None and "missing_line_total" not in line["issues"]
    assert line["checks"]["arithmetic"]["reason"] == "pas de colonne montant"


def test_purchase_order_arithmetic_and_subtotal_errors_are_flagged(tmp_path):
    rows = [["A-1", "Vis", "10", "1,00", "12,00"]]
    result = run(tmp_path, document(PO_HEADER, PO_FR, rows, totals=[("Total HT", "15,00")]), PO)
    assert result["status"] == "partial" and result["lines"][0]["confidence"] == "low"
    assert result["lines"][0]["line_total"] == "12.00"  # jamais corrigé
    assert result["checks"][0]["status"] == "mismatch"
    assert any("subtotal_ht_vs_lines" in w for w in result["warnings"])


def test_delivered_column_is_never_read_as_ordered_quantity(tmp_path):
    # Un tableau de livraison soumis comme bon de commande n'est pas réinterprété : abstention.
    result = run(tmp_path, document(PO_HEADER, DN_FR, DN_ROWS), PO)
    assert result["status"] == "abstained" and result["abstention_reason"] == "no_table_header"
    columns = [("Désignation", 40, 240, "l"), ("Qté livrée", 248, 300, "r")]
    result = run(tmp_path, document(PO_HEADER, columns, [["Vis", "10"]]), PO, "b.pdf")
    assert result["status"] == "abstained" and result["lines"] == []


# --- Bons de livraison ------------------------------------------------------------------------------------

def test_delivery_note_without_any_price(tmp_path):
    result = run(tmp_path, document(DN_HEADER, DN_FR, DN_ROWS, footer=["Nombre de colis : 3"]), DN)
    assert result["status"] == "complete" and result["confidence"] == "high" and result["warnings"] == []
    assert (result["document_number"], result["document_date"]) == ("BL-2026-0077", "2026-03-18")
    assert result["purchase_order_reference"] == "BC-2026-0142" and result["totals"] is None
    lines = result["lines"]
    assert field(lines, "delivered_quantity") == ["250", "200", "12.5"]
    assert field(lines, "ordered_quantity") == ["250", "250", "12.5"]
    assert field(lines, "backorder_quantity") == ["0", "50", "0"]
    assert field(lines, "unit_price") == [None] * 3 and field(lines, "line_total") == [None] * 3
    assert all(line["checks"] == {"backorder": "ok", "over_delivery": False, "arithmetic": "not_checkable"}
               for line in lines)
    assert result["currency"] is None


def test_delivery_note_minimal_table_quantity_is_delivered(tmp_path):
    columns = [("Désignation", 40, 240, "l"), ("Qté", 248, 290, "r"), ("Unité", 298, 340, "l")]
    rows = [["Sable 0/4", "2,5", "t"], ["Ciment CEM II", "40", "sacs"]]
    result = run(tmp_path, document(DN_HEADER, columns, rows), DN)
    assert result["columns"] == ["description", "delivered_quantity", "unit"]
    assert field(result["lines"], "delivered_quantity") == ["2.5", "40"]
    assert field(result["lines"], "unit") == ["t", "sacs"]
    assert field(result["lines"], "ordered_quantity") == [None, None]  # jamais déduite de la quantité livrée
    assert field(result["lines"], "backorder_quantity") == [None, None]
    assert all(line["checks"]["backorder"] == "not_checkable" for line in result["lines"])
    # Pas de fin de tableau explicite : complet mais revue demandée.
    assert result["status"] == "complete" and result["requires_review"] is True


def test_delivery_note_units_inside_quantity_cell(tmp_path):
    columns = [("Désignation", 40, 240, "l"), ("Qté livrée", 248, 310, "r")]
    result = run(tmp_path, document(DN_HEADER, columns, [["Câble", "12,5 m"], ["Gaine", "3 rouleaux"]]), DN)
    first, second = result["lines"]
    assert (first["delivered_quantity"], first["unit"], first["confidence"]) == ("12.5", "m", "high")
    assert second["delivered_quantity"] == "3" and second["unit"] is None
    assert second["confidence"] == "low" and "unexpected_text" in second["issues"]


def test_delivery_note_english(tmp_path):
    columns = [("Item code", 40, 100, "l"), ("Description", 106, 260, "l"), ("Qty shipped", 266, 330, "r"),
               ("Backorder", 336, 400, "r")]
    header = ["DELIVERY NOTE", "Delivery Note No. DN-5512", "Delivery date: 03/25/2026", "PO Ref: PO-77"]
    rows = [["TN-1", "Toner cartridge", "2", "1"], ["PR-9", "Paper ream", "10", ""]]
    result = run(tmp_path, document(header, columns, rows, footer=["Received by: ________"]), DN)
    assert result["language"] == "en" and result["document_number"] == "DN-5512"
    assert result["document_date"] == "2026-03-25" and result["purchase_order_reference"] == "PO-77"
    assert field(result["lines"], "reference") == ["TN-1", "PR-9"]
    assert field(result["lines"], "backorder_quantity") == ["1", None]  # « 0 » explicite ≠ cellule vide


def test_absent_value_is_not_zero(tmp_path):
    rows = [["A-1", "Vis", "10", "10", "0"], ["A-2", "Écrou", "10", "10", ""]]
    result = run(tmp_path, document(DN_HEADER, DN_FR, rows), DN)
    assert field(result["lines"], "backorder_quantity") == ["0", None]
    assert result["lines"][1]["checks"]["backorder"] == "not_checkable"


def test_missing_delivered_quantity_is_low_confidence(tmp_path):
    rows = [["A-1", "Vis", "10", "", "10"], ["A-2", "Écrou", "10", "10", "0"]]
    result = run(tmp_path, document(DN_HEADER, DN_FR, rows), DN)
    first = result["lines"][0]
    assert first["delivered_quantity"] is None and first["confidence"] == "low"
    assert "missing_quantity" in first["issues"] and result["status"] == "partial"


def test_over_delivery_and_backorder_mismatch_are_reported_not_corrected(tmp_path):
    rows = [["A-1", "Vis", "10", "12", "0"], ["A-2", "Écrou", "10", "4", "3"]]
    result = run(tmp_path, document(DN_HEADER, DN_FR, rows), DN)
    over, mismatch = result["lines"]
    assert over["checks"]["over_delivery"] is True and over["delivered_quantity"] == "12"
    assert mismatch["checks"]["backorder"] == "mismatch" and mismatch["backorder_quantity"] == "3"
    assert mismatch["confidence"] == "medium" and result["status"] == "partial"


def test_valued_delivery_note_checks_arithmetic(tmp_path):
    columns = [("Désignation", 40, 220, "l"), ("Qté livrée", 228, 290, "r"), ("P.U. HT", 298, 360, "r"),
               ("Montant HT", 368, 440, "r")]
    rows = [["Vis", "10", "1,50", "15,00"], ["Écrou", "4", "2,00", "9,00"]]
    result = run(tmp_path, document(DN_HEADER, columns, rows), DN)
    ok, wrong = result["lines"]
    assert ok["checks"]["arithmetic"] == "ok" and ok["unit_price"] == "1.50"
    assert wrong["checks"]["arithmetic"] == "mismatch" and wrong["confidence"] == "low"


def test_delivery_note_without_order_reference_is_partial(tmp_path):
    header = ["BON DE LIVRAISON N° BL-9", "Date de livraison : 2026-03-18"]
    result = run(tmp_path, document(header, DN_FR, DN_ROWS), DN)
    assert result["purchase_order_reference"] is None and result["status"] == "partial"
    assert any("commande associé absent" in w for w in result["warnings"])


@pytest.mark.parametrize("label", ["Réf. commande : BC-2026-0142", "N° de commande : BC-2026-0142",
                                   "Commande N° BC-2026-0142", "Votre commande : BC-2026-0142"])
def test_explicit_order_reference_labels(tmp_path, label):
    header = ["BON DE LIVRAISON N° BL-2026-0077", label]
    assert run(tmp_path, document(header, DN_FR, DN_ROWS), DN)["purchase_order_reference"] == "BC-2026-0142"


def test_related_invoice_reference_and_no_guess_from_unlabelled_text(tmp_path):
    header = ["BON DE LIVRAISON N° BL-2026-0077", "Facture N° F-2026-001", "Commande non livrée : BC-1234"]
    result = run(tmp_path, document(header, DN_FR, DN_ROWS), DN)
    assert result["related_references"] == {"invoice": "F-2026-001"}
    assert result["purchase_order_reference"] is None  # « non livrée » n'est pas un libellé de numéro


def test_conflicting_document_numbers_are_not_chosen(tmp_path):
    header = ["BON DE LIVRAISON N° BL-1", "Bon de livraison N° BL-2", "Votre commande : BC-1"]
    result = run(tmp_path, document(header, DN_FR, DN_ROWS), DN)
    assert result["document_number"] is None and result["status"] == "partial"
    assert any("document_number" in w for w in result["warnings"])


# --- Ambiguïtés --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("raw,language,expected", [
    ("2026-03-18", None, ("2026-03-18", None)), ("18/03/2026", None, ("2026-03-18", None)),
    ("03/18/2026", "en", ("2026-03-18", None)), ("03/04/2026", "fr", ("2026-04-03", None)),
    ("03/04/2026", "en", (None, "ambiguous")), ("03/04/2026", None, (None, "ambiguous")),
    ("05/05/2026", "en", ("2026-05-05", None)), ("31/02/2026", "fr", (None, "invalid")),
])
def test_parse_date(raw, language, expected):
    assert parse_date(raw, language) == expected


def test_ambiguous_date_is_not_read(tmp_path):
    columns = [("Description", 40, 240, "l"), ("Qty delivered", 248, 310, "r")]
    header = ["Delivery Note No. DN-1", "Delivery date: 03/04/2026", "PO Ref: PO-1"]
    result = run(tmp_path, document(header, columns, [["Widget", "2"]]), DN)
    assert result["document_date"] is None
    assert any("ambiguë" in w for w in result["warnings"])


def test_ambiguous_quantity_is_not_read(tmp_path):
    columns = [("Description", 40, 240, "l"), ("Qty delivered", 248, 310, "r")]
    header = ["Delivery Note No. DN-1", "PO Ref: PO-1"]
    result = run(tmp_path, document(header, columns, [["Bolt", "1,500"], ["Nut", "20"]]), DN)
    bolt = result["lines"][0]
    assert bolt["delivered_quantity"] is None and "ambiguous_number" in bolt["issues"]
    assert bolt["confidence"] == "low" and result["status"] == "partial"


def test_title_type_mismatch_is_warned(tmp_path):
    columns = [("Désignation", 40, 240, "l"), ("Qté", 248, 290, "r"), ("P.U. HT", 298, 360, "r"),
               ("Montant HT", 368, 440, "r")]
    data = invoice(columns, [["Vis", "10", "1,00", "10,00"]], [("Total HT", "10,00")])  # « FACTURE N° … »
    result = run(tmp_path, data, PO)
    assert result["status"] == "partial" and any("type de document à vérifier" in w for w in result["warnings"])


# --- Tableaux et pages ------------------------------------------------------------------------------------

def test_multiple_pages_with_repeated_header(tmp_path):
    rows = [[["A-1", "Vis", "10", "10", "0"]], [["A-2", "Écrou", "5", "5", "0"]]]
    result = run(tmp_path, document(DN_HEADER, DN_FR, rows, footer=["Observations : néant"], pages=2), DN)
    assert field(result["lines"], "reference") == ["A-1", "A-2"]
    assert [line["source"]["page"] for line in result["lines"]] == [1, 2]
    assert result["status"] == "complete" and result["warnings"] == []


def test_table_continued_without_header_is_not_guessed(tmp_path):
    builder = Builder()
    for line in DN_HEADER:
        builder.text(line)
    builder.table(DN_FR, [["A-1", "Vis", "10", "10", "0"]])
    builder.new_page()
    builder.text("A-2   Écrou   5   5   0")
    result = run(tmp_path, builder.bytes(), DN)
    assert field(result["lines"], "reference") == ["A-1"]
    assert result["requires_review"] is True and any("sans fin explicite" in w for w in result["warnings"])


def test_text_after_table_is_not_merged(tmp_path):
    result = run(tmp_path, document(DN_HEADER, DN_FR, DN_ROWS, footer=["Signature du client"]), DN)
    assert result["lines"][-1]["description"] == "Cheville nylon"


@pytest.mark.parametrize("data,kind,reason", [
    (lambda: scanned_pdf(), DN, "no_native_text"),
    (lambda: document(DN_HEADER, [("Objet", 40, 200, "l")], [["Courrier sans tableau"]]), DN, "no_table_header"),
    (lambda: document(DN_HEADER, DN_FR, [], footer=["Nombre de colis : 0"]), DN, "no_line_items"),
    (lambda: document(PO_HEADER, [("Désignation", 40, 200, "l"), ("Montant", 210, 280, "r")], [["Vis", "1,00"]]),
     PO, "no_table_header"),
])
def test_uninterpretable_documents_abstain(tmp_path, data, kind, reason):
    result = run(tmp_path, data(), kind)
    assert result["status"] == "abstained" and result["abstention_reason"] == reason
    assert result["lines"] == [] and result["requires_review"] is True and result["confidence"] == "low"


def test_unsupported_type_is_refused():
    with pytest.raises(ValueError):
        service.extract_procurement_from_pages([], "invoice")


def test_extraction_is_deterministic(tmp_path):
    data = document(DN_HEADER, DN_FR, DN_ROWS)
    assert run(tmp_path, data, DN, "a.pdf") == run(tmp_path, data, DN, "b.pdf")


def test_reuses_a1_engine_without_altering_it(tmp_path):
    source = Path(service.__file__).read_text(encoding="utf-8")
    assert "float(" not in source and "class ProcurementExtraction(Extraction)" in source
    # Socle A1 réutilisé, pas recopié : aucune primitive A1 n'est redéfinie dans B1.
    for name in ("read_number", "parse_cell", "group_rows", "assign", "resolve", "number_format",
                 "split_label_value", "build_line", "read_totals", "collect_totals", "cell"):
        assert f"def {name}(" not in source
    assert a1.VERSION == "A1.2-final"
    # Le moteur facture A1 continue d'ignorer un tableau de livraison sans montant.
    data = document(DN_HEADER, DN_FR, DN_ROWS)
    path = tmp_path / "bl.pdf"
    path.write_bytes(data)
    assert a1.extract_line_items(path)["abstention_reason"] == "no_table_header"


# --- Mesure sur corpus généré et jeu de stress -------------------------------------------------------------

NAMES = ["Vis inox M6", "Écrou frein M8", "Rondelle plate", "Cheville nylon", "Câble 3G1,5", "Gaine ICTA",
         "Ramette papier", "Toner noir", "Disque SSD 1 To", "Sable 0/4", "Ciment CEM II", "Plaque de plâtre"]


def generated(seed, kind, stress=None):
    rnd = random.Random(seed * 7 + (kind == DN))
    fmt = rnd.choice(["fr", "en"])
    thousands = rnd.choice([" ", "."]) if fmt == "fr" else ","
    with_ref, with_prices = rnd.random() < 0.6, kind == PO or rnd.random() < 0.3
    with_ordered = kind == DN and rnd.random() < 0.6
    with_backorder = with_ordered and rnd.random() < 0.6
    truth = []
    for _ in range(rnd.randint(1, 8)):
        delivered = Decimal(rnd.choice(["1", "2", "5", "10", "12", "40", "2.5", "0.75", "12.5"]))
        ordered = delivered + Decimal(rnd.choice(["0", "0", "1", "5"]))
        price = Decimal(rnd.randint(5, 250000)) / 100
        quantity = delivered if kind == DN else ordered
        truth.append({"reference": f"R-{rnd.randint(100, 999)}" if with_ref else None,
                      "description": rnd.choice(NAMES), "quantity": quantity,
                      "ordered": ordered if (kind == PO or with_ordered) else None,
                      "backorder": ordered - delivered if with_backorder else None,
                      "unit_price": price if with_prices else None,
                      "line_total": (quantity * price).quantize(Decimal("0.01"), ROUND_HALF_UP) if with_prices else None})
    fr = fmt == "fr"
    labels = {"ref": "Réf." if fr else "Item code", "desc": "Désignation" if fr else "Description",
              "qty": ("Qté livrée" if fr else "Qty delivered") if kind == DN else
                     rnd.choice(["Qté", "Qté commandée"] if fr else ["Qty", "Qty ordered"]),
              "ordered": "Qté commandée" if fr else "Qty ordered", "backorder": "Reliquat" if fr else "Backorder",
              "pu": "P.U. HT" if fr else "Unit price", "amount": "Montant HT" if fr else "Amount"}
    keys = (["ref"] if with_ref else []) + ["desc"] + (["ordered"] if with_ordered else []) + ["qty"] \
        + (["backorder"] if with_backorder else []) + (["pu", "amount"] if with_prices else [])
    columns, x = [], 40
    for key in keys:
        width = {"ref": 46, "desc": 130}.get(key, 54)  # 8 colonnes au plus dans la largeur A4
        columns.append((labels[key], x, x + width, "l" if key in ("ref", "desc") else "r"))
        x += width + rnd.randint(6, 10)
    rows = []
    for item in truth:
        values = {"ref": item["reference"], "desc": item["description"], "qty": quantity_text(item["quantity"], fmt),
                  "ordered": quantity_text(item["ordered"], fmt) if item["ordered"] is not None else "",
                  "backorder": quantity_text(item["backorder"], fmt) if item["backorder"] is not None else "",
                  "pu": money_text(item["unit_price"], fmt, thousands) if with_prices else "",
                  "amount": money_text(item["line_total"], fmt, thousands) if with_prices else ""}
        rows.append([values[k] for k in keys])
    number = f"{'BC' if kind == PO else 'BL'}-2026-{rnd.randint(1000, 9999)}"
    order_ref = f"BC-2026-{rnd.randint(1000, 9999)}"
    header = ([f"BON DE COMMANDE N° {number}" if fr else f"Purchase Order No. {number}"] if kind == PO else
              [f"BON DE LIVRAISON N° {number}" if fr else f"Delivery Note No. {number}",
               f"Votre commande : {order_ref}" if fr else f"PO Ref: {order_ref}"])
    footer = ["Nombre de colis : 2" if fr else "Packages: 2"] if kind == DN else []
    totals = []
    if with_prices and kind == PO:
        subtotal = sum((t["line_total"] for t in truth), Decimal("0"))
        totals = [("Total HT" if fr else "Subtotal", money_text(subtotal, fmt, thousands))]
    expected = {"document_number": number, "purchase_order_reference": order_ref if kind == DN else None}
    if stress in ("blank_quantity", "garbled_quantity"):
        rows[0][keys.index("qty")] = "" if stress == "blank_quantity" else "1O"
        truth[0]["quantity"] = None
        if kind == PO:  # sur un bon de commande, la quantité est la quantité commandée
            truth[0]["ordered"] = None
    elif stress == "wrong_total" and with_prices:
        position = keys.index("amount")
        truth[0]["line_total"] += Decimal("1.00")
        rows[0][position] = money_text(truth[0]["line_total"], fmt, thousands)
    elif stress == "no_reference":
        header = header[:1]
        expected["purchase_order_reference"] = None
        if kind == PO:
            header, expected["document_number"] = ["BON DE COMMANDE" if fr else "PURCHASE ORDER"], None
    elif stress == "no_header":
        columns = [(label, x0, x1, "l") for label, x0, x1, _ in columns]
        columns[0] = ("Objet", columns[0][1], columns[0][2], "l")
        columns = [(c[0] if i == 0 else f"Col {i}", *c[1:]) for i, c in enumerate(columns)]
    data = document(header, columns, rows, footer=footer, totals=totals)
    return data, truth, expected


def observed_line(kind, line):
    quantity = line["delivered_quantity"] if kind == DN else line["ordered_quantity"]
    decimal = lambda v: Decimal(v) if v is not None else None  # noqa: E731
    return {"reference": line["reference"], "description": line["description"], "quantity": decimal(quantity),
            "ordered": decimal(line["ordered_quantity"]), "unit_price": decimal(line["unit_price"]),
            "line_total": decimal(line["line_total"]),
            **({"backorder": decimal(line["backorder_quantity"])} if kind == DN else {})}


def measure(tmp_path, kind, cases=60, stress=None):
    stats = {"documents": cases, "complete": 0, "partial": 0, "abstained": 0, "lines_expected": 0,
             "lines_found": 0, "line_count_mismatch": 0, "fields_compared": 0, "fields_wrong": 0,
             "high_lines": 0, "silent_line_errors": 0, "silent_document_errors": 0}
    for seed in range(cases):
        data, truth, expected = generated(seed, kind, stress)
        result = run(tmp_path, data, kind, f"{kind}-{stress}-{seed}.pdf")
        stats[result["status"]] += 1
        stats["lines_expected"] += len(truth)
        stats["lines_found"] += len(result["lines"])
        if result["status"] != "abstained" and len(result["lines"]) != len(truth):
            # Ligne perdue ou fusionnée : comparaison ligne à ligne impossible ; erreur silencieuse si « complete ».
            stats["line_count_mismatch"] += 1
            stats["silent_document_errors"] += result["status"] == "complete"
            continue
        for want, got in zip(truth, result["lines"]):
            seen = observed_line(kind, got)
            wrong = [k for k in seen if k in want and seen[k] != want[k]]
            stats["fields_compared"] += len([k for k in seen if k in want])
            stats["fields_wrong"] += len(wrong)
            if got["confidence"] == "high":
                stats["high_lines"] += 1
                stats["silent_line_errors"] += bool(wrong)
        if result["status"] == "complete" and any(result[k] != v for k, v in expected.items()):
            stats["silent_document_errors"] += 1
    return stats


@pytest.mark.parametrize("kind", [PO, DN])
def test_measured_accuracy_on_generated_corpus(tmp_path, kind):
    stats = measure(tmp_path, kind)
    print(f"\nMESURE B1 {kind}", stats)
    assert stats["lines_found"] == stats["lines_expected"] and stats["abstained"] == 0
    assert stats["fields_wrong"] == 0 and stats["silent_line_errors"] == 0
    assert stats["silent_document_errors"] == 0


@pytest.mark.parametrize("kind", [PO, DN])
@pytest.mark.parametrize("stress", ["blank_quantity", "garbled_quantity", "wrong_total", "no_reference",
                                    "no_header"])
def test_stress_set_has_no_silent_error(tmp_path, kind, stress):
    stats = measure(tmp_path, kind, cases=25, stress=stress)
    print(f"\nSTRESS B1 {kind} {stress}", stats)
    assert stats["silent_line_errors"] == 0 and stats["silent_document_errors"] == 0
    if stress in ("blank_quantity", "garbled_quantity"):
        assert stats["complete"] == 0
    if stress == "no_header":
        assert stats["abstained"] == stats["documents"]
    if stress == "no_reference" and kind == DN:
        assert stats["complete"] == 0


# --- Route HTTP en lecture seule -------------------------------------------------------------------------

def test_route_previews_purchase_order_without_any_write(client, isolated_app):
    document_row = upload(client, document(PO_HEADER, PO_FR, PO_ROWS, totals=PO_TOTALS), "bc.pdf", PO)
    before = counts(isolated_app)
    response = client.get(f"{BASE_URL}/{document_row['id']}/procurement-lines")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["document_type"] == PO and body["extraction"]["status"] == "complete"
    assert body["extraction"]["persisted"] is False
    assert counts(isolated_app) == before == (1, 0, 0, 0)
    isolated_app["getter"].assert_not_called()


def test_route_previews_delivery_note(client, isolated_app):
    document_row = upload(client, document(DN_HEADER, DN_FR, DN_ROWS), "bl.pdf", DN)
    response = client.get(f"{BASE_URL}/{document_row['id']}/procurement-lines")
    assert response.status_code == 200
    extraction = response.json()["extraction"]
    assert extraction["document_type"] == DN and extraction["purchase_order_reference"] == "BC-2026-0142"
    assert counts(isolated_app) == (1, 0, 0, 0)


def test_route_refuses_invoices_and_images(client):
    facture = upload(client, invoice(EN_COLUMNS, [["Widget", "1", "1.00", "1.00"]]))
    response = client.get(f"{BASE_URL}/{facture['id']}/procurement-lines")
    assert response.status_code == 422 and "/line-items" in response.json()["detail"]
    from PIL import Image
    import io
    with Image.new("RGB", (60, 30), "white") as image:
        stream = io.BytesIO()
        image.save(stream, format="PNG")
    scan = upload(client, stream.getvalue(), "bl.png", DN)
    assert client.get(f"{BASE_URL}/{scan['id']}/procurement-lines").status_code == 415
    # La route facture A1 continue de refuser un bon de livraison.
    order = upload(client, document(DN_HEADER, DN_FR, DN_ROWS), "bl.pdf", DN)
    assert client.get(f"{BASE_URL}/{order['id']}/line-items").status_code == 422


def test_route_missing_document_or_file(client, isolated_app):
    assert client.get(f"{BASE_URL}/99999/procurement-lines").status_code == 404
    document_row = upload(client, document(DN_HEADER, DN_FR, DN_ROWS), "bl.pdf", DN)
    (isolated_app["storage"] / document_row["filename"]).unlink()
    assert client.get(f"{BASE_URL}/{document_row['id']}/procurement-lines").status_code == 404


def test_route_failure_is_sanitized(client, monkeypatch):
    document_row = upload(client, document(DN_HEADER, DN_FR, DN_ROWS), "bl.pdf", DN)

    def fail(_path, _kind):
        raise RuntimeError("chemin interne privé")
    monkeypatch.setattr(procurement.procurement_extraction_service, "extract_procurement_document", fail)
    response = client.get(f"{BASE_URL}/{document_row['id']}/procurement-lines")
    assert response.status_code == 422
    assert response.json() == {"detail": "Impossible d'extraire les lignes du document."}


def test_openapi_adds_read_only_route_and_keeps_existing(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths[f"{BASE_URL}/{{document_id}}/procurement-lines"]) == {"get"}
    for suffix in ("line-items", "line-items/saved", "extract", "fields", "saved-fields"):
        assert "get" in paths[f"{BASE_URL}/{{document_id}}/{suffix}"]
