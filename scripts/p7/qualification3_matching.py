"""SM.36, qualification de clôture (voir « Troisième gel et protocole » dans docs/v3/SM-gel-qualification.md).

Usage (depuis la racine) : python scripts/p7/qualification3_matching.py <dossier de travail jetable>
"""

import json
import random
import statistics
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts" / "p7")]

import matching_corpus as corpus  # noqa: E402
import qualification_matching as first  # noqa: E402  (scénarios ajoutés, mêmes attendus)
from test_line_item_extraction import Builder  # noqa: E402

LEXICON = {
    "seed": 90417736,
    "suppliers": ["Comptoirs Belvédère", "Juniper Marine Supply", "Ateliers du Gué", "Solstice Lab Equipment",
                  "Maison Ferrand", "Cobalt Rail Services"],
    "products": [("Détecteur de fumée", "Smoke detector"), ("Cordage polyester", "Polyester rope"),
                 ("Bac de rétention", "Spill tray"), ("Pipette jaugée", "Volumetric pipette"),
                 ("Traverse bois", "Timber sleeper"), ("Hublot étanche", "Watertight porthole"),
                 ("Nappe jetable", "Disposable tablecloth"), ("Ressort de rappel", "Return spring"),
                 ("Peinture antirouille", "Anti rust paint"), ("Balance de précision", "Precision scale"),
                 ("Store occultant", "Blackout blind"), ("Manille forgée", "Forged shackle"),
                 ("Agrafes cuivrées", "Coppered staples"), ("Sonde thermique", "Thermal probe")],
    "currencies": ["SAR", "JOD", "ISK", "INR", "SGD", "HUF", "EGP", "VND"],
}

HEADERS = {
    "fr": [(["Référence", "Désignation", "Quantité", "Prix HT", "Montant HT"],
            ["Référence", "Désignation", "Qté livrée"], "Total HT"),
           (["N° article", "Désignation", "Qté", "P.U.", "Montant"],
            ["N° article", "Désignation", "Quantité livrée"], "Montant total HT"),
           (["Ref", "Article", "Quantité", "Prix unit. HT", "Total HT"], ["Ref", "Article", "Qté expédiée"],
            "Total net HT")],
    "en": [(["Item code", "Description", "Qty", "Unit price", "Total"],
            ["Item code", "Description", "Delivered qty"], "Subtotal"),
           (["Product code", "Item", "Quantity", "Rate", "Amount"], ["Product code", "Item", "Qty shipped"],
            "Total amount"),
           (["Stock code", "Goods description", "Qty", "Price", "Value"],
            ["Stock code", "Goods description", "Received qty"], "Net amount")],
}
BASE = {
    "fr": {**corpus.LAYOUT["fr"], "ref": "Votre commande : {}", "supplier": "Fournisseur : {}",
           "freight": "Frais de manutention"},
    "en": {**corpus.LAYOUT["en"], "ref": "Order reference {}", "supplier": "Vendor: {}", "freight": "Handling fee"},
}
PRICED = {"a": [(40, 100, "l"), (110, 270, "l"), (275, 320, "r"), (330, 420, "r"), (440, 530, "r")],
          "b": [(30, 95, "l"), (100, 260, "l"), (270, 330, "r"), (345, 430, "r"), (450, 560, "r")],
          "unit": [(30, 95, "l"), (100, 245, "l"), (250, 300, "r"), (310, 350, "l"), (360, 450, "r"),
                   (465, 560, "r")]}
DELIVERED = {"a": [(40, 100, "l"), (110, 270, "l"), (330, 420, "r")],
             "b": [(30, 95, "l"), (100, 260, "l"), (300, 400, "r")],
             "unit": [(30, 95, "l"), (100, 245, "l"), (270, 340, "r"), (360, 400, "l")]}
STYLE: dict = {}


def layout(index):
    return {language: {**BASE[language], "priced": HEADERS[language][index % 3][0],
                       "delivered": HEADERS[language][index % 3][1], "total": HEADERS[language][index % 3][2]}
            for language in BASE}


def style(index):
    return {"shape": ("a", "b", "unit")[(index // 3) % 3], "thousands": index % 2 == 0,
            "font": (8.0, 9.0, 10.0)[(index // 5) % 3]}


def printed(value, currency, language):
    text = f"{Decimal(value):{',' if STYLE['thousands'] else ''}.{corpus.decimals(currency)}f}"
    return text.replace(",", " ").replace(".", ",") if language == "fr" else text


def unit_word(language):
    return "pcs" if language == "en" else "u"


def priced_pdf(dossier, title, header_lines, rows, currency):
    words = corpus.LAYOUT[dossier.language]
    builder = Builder(fontsize=STYLE["font"])
    builder.text(title)
    for line in header_lines:
        builder.text(line)
    builder.y += 10
    body, total = [], Decimal(0)
    for ref, desc, qty, price, amount in rows:
        amount = corpus.amount_of(qty, price, currency) if amount is None else Decimal(amount)
        total += amount
        row = [ref or "", desc, str(qty), printed(price, currency, dossier.language),
               printed(amount, currency, dossier.language)]
        if STYLE["shape"] == "unit":
            row.insert(3, unit_word(dossier.language))
        body.append(row)
    labels = list(words["priced"])
    if STYLE["shape"] == "unit":
        labels.insert(3, "Unité" if dossier.language == "fr" else "UoM")
    builder.table([(label, *position) for label, position in zip(labels, PRICED[STYLE["shape"]])], body)
    builder.totals([(words["total"], f"{printed(total, currency, dossier.language)} {currency}")],
                   x_label=330, x_right=545)
    return builder.bytes()


def note_pdf(dossier, note):
    words = corpus.LAYOUT[dossier.language]
    builder = Builder(fontsize=STYLE["font"])
    builder.text(words["return" if note.get("return") else "note"].format(note["number"]))
    builder.text(words["ref"].format(note["ref"]))
    builder.text(words["supplier"].format(dossier.order_supplier or dossier.supplier))
    builder.y += 10
    labels, body = list(words["delivered"]), [[ref or "", desc, str(qty)] for ref, desc, qty in note["lines"]]
    if STYLE["shape"] == "unit":
        labels.append("Unité" if dossier.language == "fr" else "UoM")
        body = [[*row, unit_word(dossier.language)] for row in body]
    builder.table([(label, *position) for label, position in zip(labels, DELIVERED[STYLE["shape"]])], body)
    return builder.bytes()


def enlarge(dossier, rng):
    """Ajoute 0 à 5 lignes saines (commande, facture, livraison) : elles ne changent pas le résultat attendu."""
    column = 0 if dossier.language == "fr" else 1
    used = {row[1] for row in [*dossier.order, *dossier.invoice]}
    free = [p[column] for p in LEXICON["products"] if not any(p[column] in text for text in used)]
    anonymous = all(row[0] is None for row in dossier.order)
    scale = 1 if corpus.decimals(dossier.currency) == 0 else Decimal("0.01")
    for number, description in enumerate(rng.sample(free, min(rng.randint(0, 5), len(free)))):
        ref = None if anonymous else f"XT-{7000 + number}"
        qty = rng.randint(2, 40) * 5
        price = (Decimal(rng.randint(150, 9000)) * scale).quantize(Decimal(1).scaleb(-corpus.decimals(dossier.currency)))
        row = [ref, description, qty, price, None]
        dossier.order = [*dossier.order, row]
        if not dossier.credit:
            dossier.invoice = [*dossier.invoice, row]
        if dossier.prior is not None and dossier.name != "successive_invoices":
            dossier.prior = [*dossier.prior, row]
        targets = dossier.notes if dossier.name == "duplicate_note" else dossier.notes[:1]
        for note in targets:
            note["lines"] = [*note["lines"], (ref, description, qty)]
    return dossier


def dossiers():
    corpus.LAYOUT = layout(0)
    rng = random.Random(LEXICON["seed"])
    built = []
    for _ in range(4):
        built += [corpus.build(scenario, rng, LEXICON) for scenario in corpus.SCENARIOS]
        built += list(first.extra_scenarios(rng, LEXICON))
    return [enlarge(dossier, rng) for dossier in built]


def main(folder: Path):
    built = dossiers()
    corpus.priced_pdf, corpus.note_pdf = priced_pdf, note_pdf
    rows, durations = [], []
    for index, dossier in enumerate(built):
        corpus.LAYOUT = layout(index)
        STYLE.update(style(index))
        start = time.perf_counter()
        try:
            row = corpus.evaluate_corpus([dossier], folder / str(index))[0]
        except Exception as error:  # un plantage est un échec du dossier, jamais un dossier retiré
            row = {"scenario": dossier.name, "language": dossier.language, "currency": dossier.currency,
                   "expected": dossier.expected, "got": f"ERREUR {type(error).__name__}: {error}"[:200],
                   "status_ok": False, "code_ok": False, "false_consistent": False, "abstained": False, "codes": [],
                   "why": None}
        durations.append(time.perf_counter() - start)
        rows.append({**row, "index": index, "columns": corpus.LAYOUT[dossier.language]["priced"], **STYLE,
                     "lines": len(dossier.order)})
    wrong = [r for r in rows if not (r["status_ok"] and r["code_ok"])]
    print(json.dumps({"bilan": {**corpus.report(rows), "secondes_medianes": round(statistics.median(durations), 3),
                                "secondes_max": round(max(durations), 3)}, "ecarts": wrong},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
