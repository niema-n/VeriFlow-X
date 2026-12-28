"""SM.36 : qualification sur un corpus écrit APRÈS le gel du moteur (voir docs/v3/SM-gel-qualification.md).

Usage (depuis la racine) : python scripts/p7/qualification_matching.py <dossier de travail jetable>
"""

import json
import random
import statistics
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import matching_corpus as corpus  # noqa: E402
from test_line_item_extraction import Builder  # noqa: E402

LEXICON = {
    "seed": 771903,
    "suppliers": ["Manufacture Halcyon", "Brightwater Logistics", "Établissements Vauquelin", "Orsini Fratelli",
                  "Tamarack Industrial", "Cristallerie du Haut-Val"],
    "products": [("Vérin pneumatique", "Pneumatic cylinder"), ("Courroie crantée", "Timing belt"),
                 ("Disjoncteur tétrapolaire", "Four pole breaker"), ("Résine époxy", "Epoxy resin"),
                 ("Palette consignée", "Returnable pallet"), ("Lampe torche", "Flashlight"),
                 ("Ruban isolant", "Insulating tape"), ("Raccord laiton", "Brass fitting"),
                 ("Cartouche toner", "Toner cartridge"), ("Meule abrasive", "Grinding wheel"),
                 ("Tuyau silicone", "Silicone hose"), ("Boîtier étanche", "Sealed enclosure")],
    "currencies": ["KWD", "JPY", "PLN", "SEK", "TND", "AED", "ZAR", "XOF"],
}

# Autres libellés et autre ordre de colonnes (désignation avant référence, une fois sur deux).
LABELS = {
    "fr": {**corpus.LAYOUT["fr"], "invoice": "FACTURE n° {}", "order": "BON DE COMMANDE N° {}",
           "ref": "Réf. commande : {}", "total": "Total hors taxes",
           "priced": ["Code", "Libellé", "Quantité", "P.U. HT", "Montant"],
           "delivered": ["Code", "Libellé", "Quantité livrée"], "freight": "Frais de port et emballage"},
    "en": {**corpus.LAYOUT["en"], "invoice": "INVOICE # {}", "order": "PURCHASE ORDER # {}",
           "ref": "PO No. {}", "total": "Total excl. VAT",
           "priced": ["Item ref", "Description", "Quantity", "Unit price", "Amount"],
           "delivered": ["Item ref", "Description", "Qty shipped"], "freight": "Shipping"},
}
DESCRIPTION_FIRST = [(40, 200, "l"), (210, 270, "l"), (275, 320, "r"), (330, 420, "r"), (440, 530, "r")]
STYLE = {"swap": False}


def priced_pdf(dossier, title, header_lines, rows, currency):
    words = corpus.LAYOUT[dossier.language]
    builder = Builder()
    builder.text(title)
    for line in header_lines:
        builder.text(line)
    builder.y += 10
    body, total = [], Decimal(0)
    for ref, desc, qty, price, amount in rows:
        amount = corpus.amount_of(qty, price, currency) if amount is None else Decimal(amount)
        total += amount
        body.append([ref or "", desc, str(qty), corpus.printed(price, currency, dossier.language),
                     corpus.printed(amount, currency, dossier.language)])
    labels, positions = list(words["priced"]), corpus.PRICED_X
    if STYLE["swap"]:
        positions = DESCRIPTION_FIRST
        labels[0], labels[1] = labels[1], labels[0]
        body = [[row[1], row[0], *row[2:]] for row in body]
    builder.table([(label, *position) for label, position in zip(labels, positions)], body)
    builder.totals([(words["total"], f"{corpus.printed(total, currency, dossier.language)} {currency}")],
                   x_label=330, x_right=530)
    return builder.bytes()


def extra_scenarios(rng, lexicon):
    """Cas absents du corpus de développement. Chaque attendu est fixé ici, avant exécution."""
    base = corpus.build("nominal", rng, lexicon)
    base.name = "successive_invoices"
    half = [[r, d, q // 2, p, a] for r, d, q, p, a in base.order]
    rest = [[r, d, q - q // 2, p, a] for r, d, q, p, a in base.order]
    base.invoice, base.prior = rest, half
    yield base

    down = corpus.build("nominal", rng, lexicon)
    down.name, down.expected, down.code = "price_down", "discrepancies", "unit_price_discrepancy"
    step = Decimal(1).scaleb(-corpus.decimals(down.currency))
    down.invoice = [list(row) for row in down.invoice]
    down.invoice[0][3] -= step * 20
    yield down

    typo = corpus.build("no_reference_column", rng, lexicon)
    typo.name = "plural_description"
    typo.invoice = [[r, d + "s", q, p, a] for r, d, q, p, a in typo.invoice]
    yield typo

    material = corpus.build("nominal", rng, lexicon)
    material.name, material.expected, material.code = "different_material", "discrepancies", "invoiced_not_ordered"
    anonymous = [[None, f"{d} inox", q, p, a] for _, d, q, p, a in material.order]
    material.order = anonymous
    material.invoice = [[r, d.replace("inox", "zinc"), q, p, a] for r, d, q, p, a in anonymous]
    material.notes[0]["lines"] = [(None, d, q) for _, d, q, _, _ in anonymous]
    yield material


def dossiers():
    rng = random.Random(LEXICON["seed"])
    built = []
    for repetition in range(4):
        built += [corpus.build(scenario, rng, LEXICON) for scenario in corpus.SCENARIOS]
        built += list(extra_scenarios(rng, LEXICON))
    return built


def main(folder: Path):
    corpus.LAYOUT = LABELS
    corpus.priced_pdf = priced_pdf
    rows, durations = [], []
    for index, dossier in enumerate(dossiers()):
        STYLE["swap"] = index % 2 == 1
        start = time.perf_counter()
        try:
            row = corpus.evaluate_corpus([dossier], folder / str(index))[0]
        except Exception as error:  # un plantage est un échec du dossier, jamais un dossier retiré
            row = {"scenario": dossier.name, "language": dossier.language, "currency": dossier.currency,
                   "expected": dossier.expected, "got": f"ERREUR {type(error).__name__}: {error}"[:200],
                   "status_ok": False, "code_ok": False, "false_consistent": False, "abstained": False, "codes": [],
                   "why": None}
        durations.append(time.perf_counter() - start)
        rows.append({**row, "columns_swapped": STYLE["swap"]})
    wrong = [r for r in rows if not (r["status_ok"] and r["code_ok"])]
    print(json.dumps({"bilan": {**corpus.report(rows), "secondes_medianes": round(statistics.median(durations), 3),
                                "secondes_max": round(max(durations), 3)}, "ecarts": wrong},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
