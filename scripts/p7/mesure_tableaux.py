"""DÉVELOPPEMENT — tableaux de lignes tirés au sort (PDF natifs fictifs) : reconnaissance, lignes et champs.

    python -m scripts.p7.mesure_tableaux <dossier> [graine] [nombre]

Le générateur est écrit par l'auteur des règles : il mesure la tenue aux variations prévues, il ne qualifie rien.
"""

import json
import random
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pymupdf

from backend.app.services import line_item_extraction_service as lines

HEADERS = {
    "fr": {"reference": ["Réf.", "Référence article", "Code article", "Code produit"],
           "description": ["Désignation", "Libellé article", "Désignation des articles", "Produit"],
           "quantity": ["Qté", "Quantité", "Qté facturée"],
           "unit_price": ["PU HT", "Prix unitaire", "Prix unitaire HT", "Prix net HT"],
           "amount": ["Montant HT", "Total HT", "Montant net HT", "Montant"],
           "totals": ["Total HT", "Sous total", "Total TTC", "Net à payer"]},
    "en": {"reference": ["Item ref", "Product code", "SKU", "Article No.", "Part number"],
           "description": ["Description", "Item description", "Product", "Details"],
           "quantity": ["Qty", "Quantity", "Invoiced quantity"],
           "unit_price": ["Unit price", "Net price", "Price each", "Unit cost"],
           "amount": ["Amount", "Net amount", "Line total", "Extended price"],
           "totals": ["Net total", "Subtotal", "Grand total", "Order total", "Amount due"]},
    "de": {"reference": ["Artikelnummer", "Art.-Nr.", "Materialnummer"],
           "description": ["Bezeichnung", "Artikelbezeichnung", "Leistung"],
           "quantity": ["Menge", "Anzahl"],
           "unit_price": ["Einzelpreis", "Einzelpreis netto", "Preis je Einheit"],
           "amount": ["Betrag", "Gesamtpreis", "Gesamtpreis netto"],
           "totals": ["Nettobetrag", "Zwischensumme", "Gesamtbetrag", "Gesamtsumme"]},
    "es": {"reference": ["Ref. artículo", "Código artículo", "Referencia"],
           "description": ["Descripción", "Concepto", "Descripción del artículo"],
           "quantity": ["Cantidad", "Cantidad facturada"],
           "unit_price": ["Precio unitario", "Precio neto", "Precio unit."],
           "amount": ["Importe", "Importe neto", "Total línea"],
           "totals": ["Base imponible", "Total factura", "Importe total"]},
}
KINDS = ("reference", "description", "quantity", "unit_price", "amount")
WIDTHS = {"reference": 85, "description": 150, "quantity": 80, "unit_price": 95, "amount": 95}
PRODUCTS = ["Bureau", "Chaise", "Lampe", "Classeur", "Cable", "Moniteur", "Armoire", "Etagere", "Clavier", "Souris"]


def money(value: Decimal, english: bool) -> str:
    text = f"{value:,.2f}"
    return text if english else text.replace(",", " ").replace(".", ",")


def build(seed: int, path: Path):
    rng = random.Random(seed)
    language = rng.choices(("fr", "en", "de", "es"), weights=(5, 2, 2, 2))[0]
    pool = HEADERS[language]
    order = list(KINDS)
    if rng.random() < 0.5:
        rng.shuffle(order)
    credit = rng.random() < 0.12
    truth = []
    for index in range(rng.randrange(2, 7)):
        quantity = rng.randrange(1, 40) * (-1 if credit else 1)
        price = Decimal(rng.randrange(100, 90000)) / 100
        truth.append({"reference": f"{rng.choice('ABCDEF')}{rng.choice('GHJKLM')}-{rng.randrange(100, 999)}",
                      "description": f"{rng.choice(PRODUCTS)} modele {rng.choice('XYZW')}{index}",
                      "quantity": str(quantity), "unit_price": f"{price:.2f}", "line_total": f"{quantity * price:.2f}"})
    english = language == "en"
    x, positions = 30, []
    for kind in order:
        positions.append(x)
        x += WIDTHS[kind]
    with pymupdf.open() as doc:
        page = doc.new_page(width=595, height=842)
        for at, kind in zip(positions, order):
            page.insert_text((at, 120), rng.choice(pool[kind]), fontsize=9)
        for row, item in enumerate(truth):
            shown = {"reference": item["reference"], "description": item["description"], "quantity": item["quantity"],
                     "unit_price": money(Decimal(item["unit_price"]), english),
                     "amount": money(Decimal(item["line_total"]), english)}
            for at, kind in zip(positions, order):
                page.insert_text((at, 146 + 20 * row), shown[kind], fontsize=9)
        total = sum(Decimal(item["line_total"]) for item in truth)
        page.insert_text((300, 160 + 20 * len(truth)), rng.choice(pool["totals"]), fontsize=10)
        page.insert_text((480, 160 + 20 * len(truth)), money(total, english) + " EUR", fontsize=10)
        doc.save(path)
    return language, truth


def main() -> None:
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    start = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 300
    totals: dict[str, Counter] = {}
    for seed in range(start, start + count):
        path = folder / "t.pdf"
        language, truth = build(seed, path)
        found = lines.extract_line_items(path)["lines"]
        tally = totals.setdefault(language, Counter())
        # deux articles peuvent porter la même référence : la désignation les distingue
        by_item = {(line.get("reference"), line.get("description")): line for line in found}
        tally["documents"] += 1
        tally["tableaux_reconnus"] += bool(found)
        tally["lignes_attendues"] += len(truth)
        tally["lignes_parasites"] += sum(line.get("reference") not in {t["reference"] for t in truth} for line in found)
        for item in truth:
            line = by_item.get((item["reference"], item["description"]))
            if line is None:
                tally["lignes_manquantes"] += 1
                continue
            wrong = [k for k in item if line.get(k) is not None and line.get(k) != item[k]]
            empty = [k for k in item if line.get(k) is None]
            tally["lignes_exactes"] += not wrong and not empty
            tally["champs_faux"] += len(wrong)
            tally["champs_vides"] += len(empty)
            tally["champs_exacts"] += len(item) - len(wrong) - len(empty)
    print(json.dumps({language: dict(tally) for language, tally in sorted(totals.items())}, ensure_ascii=False))


if __name__ == "__main__":
    main()
