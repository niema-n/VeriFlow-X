"""SM.34 : corpus générique de dossiers de rapprochement (PDF à texte natif produits par programme).

Aucune valeur ne vient d'un document existant : fournisseurs, articles, quantités, prix, devise, langue et
numérotation sont tirés au hasard à partir d'une graine et d'un lexique. Chaque scénario fixe le résultat
attendu AVANT l'exécution. La lecture des PDF utilise les extractions réelles A1/B1.
"""

import random
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from backend.app.core import money
from backend.app.services import line_item_extraction_service as a1
from backend.app.services import matching_history, matching_service
from backend.app.services import procurement_extraction_service as b1
from test_line_item_extraction import Builder


DEV = {
    "seed": 20261228,
    "suppliers": ["Ateliers Rivière", "Comptoir Atlas", "Northwind Components", "Société Meridian", "Kestrel Supply"],
    "products": [("Roulement à billes", "Ball bearing"), ("Câble blindé", "Shielded cable"),
                 ("Pompe doseuse", "Dosing pump"), ("Filtre à huile", "Oil filter"), ("Plaque acier", "Steel plate"),
                 ("Capteur de niveau", "Level sensor"), ("Papier recyclé", "Recycled paper"),
                 ("Gant nitrile", "Nitrile glove")],
    "currencies": ["EUR", "MAD", "USD", "GBP", "CHF"],
}

LAYOUT = {
    "fr": {"invoice": "FACTURE N° {}", "order": "BON DE COMMANDE N° {}", "note": "BON DE LIVRAISON N° {}",
           "return": "BON DE RETOUR N° {}", "note_return": "BON DE LIVRAISON N° {}", "ref": "Votre commande N° {}",
           "supplier": "Fournisseur : {}", "total": "Total HT", "credit": "AVOIR N° {}", "cancel": "FACTURE ANNULÉE",
           "priced": ["Référence", "Désignation", "Qté", "Prix unitaire", "Montant HT"],
           "delivered": ["Référence", "Désignation", "Qté livrée"], "freight": "Frais de transport"},
    "en": {"invoice": "INVOICE No. {}", "order": "PURCHASE ORDER No. {}", "note": "DELIVERY NOTE No. {}",
           "return": "RETURN NOTE No. {}", "note_return": "DELIVERY NOTE No. {}", "ref": "Purchase Order No. {}",
           "supplier": "Supplier: {}", "total": "Subtotal", "credit": "CREDIT NOTE No. {}", "cancel": "CANCELLED",
           "priced": ["Reference", "Description", "Qty", "Unit price", "Amount"],
           "delivered": ["Reference", "Description", "Delivered qty"], "freight": "Freight charges"},
}
PRICED_X = [(40, 100, "l"), (110, 270, "l"), (275, 320, "r"), (330, 420, "r"), (440, 530, "r")]
DELIVERED_X = [(40, 100, "l"), (110, 270, "l"), (330, 420, "r")]


@dataclass
class Dossier:
    name: str
    expected: str
    code: str | None
    language: str
    currency: str
    supplier: str
    number: str
    invoice: list = field(default_factory=list)      # [ref, désignation, qté, prix, montant|None]
    order: list = field(default_factory=list)
    notes: list = field(default_factory=list)        # [{"lines": [...], "ref": n°, "number": n°, "return": bool}]
    cited: str | None = ""                           # « » : la commande ; None : aucune référence
    invoice_currency: str | None = None
    order_supplier: str | None = None
    require_delivery: bool = False
    credit: bool = False
    cancelled: bool = False
    prior: list | None = None                        # facture précédente sur la même commande


def decimals(currency):
    return money.minor_units(currency)


def printed(value, currency, language):
    text = f"{Decimal(value):.{decimals(currency)}f}"
    return text.replace(".", ",") if language == "fr" else text


def amount_of(qty, price, currency):
    return (Decimal(qty) * Decimal(price)).quantize(Decimal(1).scaleb(-decimals(currency)), rounding=ROUND_HALF_UP)


def priced_pdf(dossier, title, header_lines, rows, currency):
    words = LAYOUT[dossier.language]
    builder = Builder()
    builder.text(title)
    for line in header_lines:
        builder.text(line)
    builder.y += 10
    body, total = [], Decimal(0)
    for ref, desc, qty, price, amount in rows:
        amount = amount_of(qty, price, currency) if amount is None else Decimal(amount)
        total += amount
        body.append([ref or "", desc, str(qty), printed(price, currency, dossier.language),
                     printed(amount, currency, dossier.language)])
    builder.table([(label, *position) for label, position in zip(words["priced"], PRICED_X)], body)
    builder.totals([(words["total"], f"{printed(total, currency, dossier.language)} {currency}")],
                   x_label=330, x_right=530)
    return builder.bytes()


def note_pdf(dossier, note):
    words = LAYOUT[dossier.language]
    builder = Builder()
    builder.text(words["return" if note.get("return") else "note"].format(note["number"]))
    builder.text(words["ref"].format(note["ref"]))
    builder.text(words["supplier"].format(dossier.order_supplier or dossier.supplier))
    builder.y += 10
    builder.table([(label, *position) for label, position in zip(words["delivered"], DELIVERED_X)],
                  [[ref or "", desc, str(qty)] for ref, desc, qty in note["lines"]])
    return builder.bytes()


def run(dossier, folder, history=None):
    """Écrit les PDF, les relit avec les extractions réelles et lance le moteur."""
    words = LAYOUT[dossier.language]
    folder.mkdir(parents=True, exist_ok=True)

    def save(name, content):
        path = folder / name
        path.write_bytes(content)
        return path

    if dossier.prior is not None and history is None:
        previous = run(Dossier(**{**dossier.__dict__, "invoice": dossier.prior, "prior": None, "credit": False,
                                  "number": dossier.number + "-A"}), folder / "anterieure")
        history = {(a["purchase_order_document_id"], a["article_key"]): Decimal(a["quantity"])
                   for a in previous["allocations"]}
    cited = dossier.number if dossier.cited == "" else dossier.cited
    header = [] if cited is None else [words["ref"].format(cited)]
    if dossier.cancelled:
        header.append(words["cancel"])
    title = words["credit" if dossier.credit else "invoice"].format("F-" + dossier.number)
    currency = dossier.invoice_currency or dossier.currency
    invoice = save("facture.pdf", priced_pdf(dossier, title, header, dossier.invoice, currency))
    order = save("commande.pdf", priced_pdf(
        dossier, words["order"].format(dossier.number),
        [words["supplier"].format(dossier.order_supplier or dossier.supplier)], dossier.order, dossier.currency))
    notes = []
    for index, note in enumerate(dossier.notes):
        path = save(f"livraison{index}.pdf", note_pdf(dossier, note))
        extraction = b1.extract_procurement_document(path, b1.DELIVERY_NOTE)
        marks = matching_history.document_marks(path)
        notes.append({"document_id": 10 + index, "extraction": extraction, "supplier": extraction.get("supplier"),
                      "kind": "return" if marks["return"] else "delivery", "cancelled": marks["cancelled"]})
    marks = matching_history.document_marks(invoice)
    order_extraction = b1.extract_procurement_document(order, b1.PURCHASE_ORDER)
    return matching_service.match_documents(
        {"document_id": 1, "extraction": a1.extract_line_items(invoice),
         "order_reference": matching_service.read_invoice_order_reference(invoice), "supplier": dossier.supplier,
         "kind": "credit_note" if marks["credit_note"] else "invoice", "cancelled": marks["cancelled"]},
        {"document_id": 2, "extraction": order_extraction, "supplier": order_extraction.get("supplier")},
        notes, history=history, require_delivery=dossier.require_delivery)


# --- Scénarios ----------------------------------------------------------------------------------------------

def build(scenario, rng, lexicon):
    language = rng.choice(["fr", "en"])
    currency = rng.choice(lexicon["currencies"])
    column = 0 if language == "fr" else 1
    products = rng.sample(lexicon["products"], 4)
    refs = [f"{rng.choice('ABCDEFGHKMNPRSTVX')}{rng.choice('ABCDEFGHKMNPRSTVX')}-{rng.randint(100, 9999)}"
            for _ in range(4)]
    size = rng.randint(2, 3)
    scale = 1 if decimals(currency) == 0 else Decimal("0.01")
    lines = [(refs[i], products[i][column], rng.randint(2, 40) * 5,
              (Decimal(rng.randint(150, 9000)) * scale).quantize(Decimal(1).scaleb(-decimals(currency))))
             for i in range(size)]
    number = f"{rng.choice(['BC', 'PO', 'CMD'])}-{rng.randint(2027, 2031)}-{rng.randint(1000, 99999)}"
    supplier, other = rng.sample(lexicon["suppliers"], 2)
    ordered = [[r, d, q, p, None] for r, d, q, p in lines]
    invoiced = [list(row) for row in ordered]
    delivered = [(r, d, q) for r, d, q, _ in lines]

    def note(items, ref=number, suffix=1, returned=False):
        return {"lines": items, "ref": ref, "number": f"{'BR' if returned else 'BL'}-{number[-4:]}-{suffix}",
                "return": returned}

    base = dict(name=scenario, language=language, currency=currency, supplier=supplier, number=number,
                invoice=invoiced, order=ordered, notes=[note(delivered)])
    first_ref, first_desc, first_qty, first_price = lines[0]

    def result(expected, code=None, **changes):
        return Dossier(**{**base, "expected": expected, "code": code, **changes})

    def edit(rows, index, position, value):
        rows = [list(row) for row in rows]
        rows[index][position] = value
        return rows

    if scenario == "nominal":
        return result("consistent")
    if scenario == "two_way":
        return result("consistent", notes=[])
    if scenario == "split_delivery":
        half = first_qty // 2
        return result("consistent", notes=[
            note([(first_ref, first_desc, half), *delivered[1:]]),
            note([(first_ref, first_desc, first_qty - half)], suffix=2)])
    if scenario == "partial_delivery":
        part = first_qty - 1
        return result("consistent", invoice=edit(invoiced, 0, 2, part),
                      notes=[note([(first_ref, first_desc, part), *delivered[1:]])])
    if scenario == "price_up":
        return result("discrepancies", "unit_price_discrepancy",
                      invoice=edit(invoiced, 0, 3, first_price + (1 if scale == 1 else Decimal("0.35"))))
    if scenario == "above_delivered":
        return result("discrepancies", "invoiced_vs_delivered_discrepancy",
                      notes=[note([(first_ref, first_desc, first_qty - 2), *delivered[1:]])])
    if scenario == "over_delivery":
        return result("discrepancies", "delivered_vs_ordered_discrepancy",
                      notes=[note([(first_ref, first_desc, first_qty + 5), *delivered[1:]])])
    if scenario == "unordered_article":
        return result("discrepancies", "invoiced_not_ordered",
                      invoice=invoiced + [[refs[3], products[3][column], 3, first_price, None]])
    if scenario == "freight":
        return result("review_required", "additional_charge",
                      invoice=invoiced + [["", LAYOUT[language]["freight"], 1, first_price, None]])
    if scenario == "note_other_order":
        return result("blocked", "delivery_note_other_order",
                      notes=[note(delivered), note(delivered, ref=number + "9", suffix=2)])
    if scenario == "invoice_other_order":
        return result("blocked", "invoice_other_order", cited=number + "7")
    if scenario == "no_order_reference":
        return result("review_required", cited=None)
    if scenario == "double_invoicing":
        return result("discrepancies", "invoiced_vs_ordered_discrepancy", prior=invoiced)
    if scenario == "currency_mismatch":
        return result("discrepancies", "currency_mismatch",
                      invoice_currency=rng.choice([c for c in lexicon["currencies"]
                                                   if c != currency and decimals(c) == decimals(currency)]
                                                  or [currency]))
    if scenario == "supplier_mismatch":
        return result("discrepancies", "supplier_mismatch", order_supplier=other)
    if scenario == "missing_delivery":
        return result("review_required", "missing_delivery_note", notes=[], require_delivery=True)
    if scenario == "credit_note":
        credited = [[first_ref, first_desc, -2, first_price, None]]
        return result("consistent", invoice=credited, prior=invoiced, credit=True, notes=[])
    if scenario == "return_note":
        return result("discrepancies", "invoiced_vs_delivered_discrepancy",
                      notes=[note(delivered), note([(first_ref, first_desc, 3)], suffix=2, returned=True)])
    if scenario == "line_amount_error":
        wrong = amount_of(first_qty, first_price, currency) + (10 if scale == 1 else Decimal("7.50"))
        return result("discrepancies", "amount_discrepancy", invoice=edit(invoiced, 0, 4, wrong))
    if scenario == "duplicate_note":
        return result("review_required", "duplicate_delivery_note", notes=[note(delivered), note(delivered)])
    if scenario == "cancelled_invoice":
        return result("blocked", "document_cancelled", cancelled=True)
    if scenario == "no_reference_column":
        anonymous = [[None, d, q, p, None] for _, d, q, p in lines]
        return result("review_required", invoice=anonymous, order=anonymous,
                      notes=[note([(None, d, q) for _, d, q, _ in lines])])
    raise ValueError(scenario)


SCENARIOS = ("nominal", "two_way", "split_delivery", "partial_delivery", "price_up", "above_delivered",
             "over_delivery", "unordered_article", "freight", "note_other_order", "invoice_other_order",
             "no_order_reference", "double_invoicing", "currency_mismatch", "supplier_mismatch", "missing_delivery",
             "credit_note", "return_note", "line_amount_error", "duplicate_note", "cancelled_invoice",
             "no_reference_column")


def corpus(lexicon, repetitions):
    rng = random.Random(lexicon["seed"])
    return [build(scenario, rng, lexicon) for _ in range(repetitions) for scenario in SCENARIOS]


def evaluate_corpus(dossiers, folder):
    rows = []
    for index, dossier in enumerate(dossiers):
        result = run(dossier, folder / str(index))
        codes = {a["code"] for a in result["anomalies"]}
        rows.append({"scenario": dossier.name, "language": dossier.language, "currency": dossier.currency,
                     "expected": dossier.expected, "got": result["status"],
                     "status_ok": result["status"] == dossier.expected,
                     "code_ok": dossier.code is None or dossier.code in codes,
                     "false_consistent": result["status"] == "consistent" and dossier.expected != "consistent",
                     "abstained": result["status"] == "not_matchable", "codes": sorted(codes),
                     "why": [j for line in result["lines"] for j in line["justification"]
                             if line["status"] != "matched"][:4] or result.get("reasons")})
    return rows


def report(rows):
    total = len(rows)
    return {"dossiers": total, "statut_attendu": sum(r["status_ok"] for r in rows),
            "anomalie_attendue": sum(r["code_ok"] for r in rows),
            "faux_coherents": sum(r["false_consistent"] for r in rows),
            "abstentions": sum(r["abstained"] for r in rows)}
