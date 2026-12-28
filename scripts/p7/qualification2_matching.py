"""SM.36, seconde qualification (voir « Second gel » dans docs/v3/SM-gel-qualification.md).

Nouveau lexique et nouveaux intitulés de colonnes, écrits sans lire les motifs ajoutés à l'extraction.
Usage (depuis la racine) : python scripts/p7/qualification2_matching.py <dossier de travail jetable>
"""

import json
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts" / "p7")]

import matching_corpus as corpus  # noqa: E402
import qualification_matching as first  # noqa: E402  (mise en page et scénarios ajoutés, mêmes attendus)

LEXICON = {
    "seed": 5550123,
    "suppliers": ["Forges de l'Estran", "Aldebaran Medical", "Papeterie Montclar", "Quillon Agrochemie",
                  "Sable et Fils", "Verdant Office Systems"],
    "products": [("Compresse stérile", "Sterile gauze pad"), ("Chaise de bureau", "Office chair"),
                 ("Engrais granulé", "Granular fertiliser"), ("Seringue graduée", "Graduated syringe"),
                 ("Classeur à levier", "Lever arch file"), ("Tôle galvanisée", "Galvanised sheet"),
                 ("Masque filtrant", "Filter mask"), ("Écran incurvé", "Curved monitor"),
                 ("Bidon alimentaire", "Food grade drum"), ("Charnière acier", "Steel hinge"),
                 ("Lingette désinfectante", "Disinfectant wipe"), ("Onduleur monophasé", "Single phase inverter")],
    "currencies": ["OMR", "BHD", "KRW", "CLP", "NOK", "DKK", "CZK", "MXN"],
}

# Intitulés courants, fixés avant exécution : (colonnes chiffrées, colonnes du bon de livraison).
HEADERS = {
    "fr": [(["Réf.", "Désignation article", "Qté", "Prix unitaire HT", "Montant HT"],
            ["Réf.", "Désignation article", "Qté livrée"]),
           (["Référence article", "Libellé", "Quantité", "PU HT", "Total HT"],
            ["Référence article", "Libellé", "Quantité livrée"]),
           (["Code article", "Produit", "Qté", "Prix unitaire", "Montant"], ["Code article", "Produit", "Qté reçue"])],
    "en": [(["Part number", "Item description", "Qty", "Unit cost", "Line total"],
            ["Part number", "Item description", "Qty delivered"]),
           (["SKU", "Product", "Quantity", "Price each", "Extended amount"], ["SKU", "Product", "Quantity shipped"]),
           (["Article No.", "Description", "Quantity", "Net price", "Net amount"],
            ["Article No.", "Description", "Qty received"])],
}
BASE = {
    "fr": {**corpus.LAYOUT["fr"], "ref": "Commande N° {}", "total": "Total HT", "freight": "Frais d'expédition"},
    "en": {**corpus.LAYOUT["en"], "ref": "Order No. {}", "total": "Net total", "freight": "Delivery charge"},
}


def layout(index):
    return {language: {**BASE[language], "priced": HEADERS[language][index % 3][0],
                       "delivered": HEADERS[language][index % 3][1]} for language in BASE}


def dossiers():
    corpus.LAYOUT = layout(0)
    rng = random.Random(LEXICON["seed"])
    built = []
    for _ in range(4):
        built += [corpus.build(scenario, rng, LEXICON) for scenario in corpus.SCENARIOS]
        built += list(first.extra_scenarios(rng, LEXICON))
    return built


def main(folder: Path):
    built = dossiers()
    corpus.priced_pdf = first.priced_pdf
    rows, durations = [], []
    for index, dossier in enumerate(built):
        corpus.LAYOUT = layout(index)
        first.STYLE["swap"] = (index // 3) % 2 == 1
        start = time.perf_counter()
        try:
            row = corpus.evaluate_corpus([dossier], folder / str(index))[0]
        except Exception as error:  # un plantage est un échec du dossier, jamais un dossier retiré
            row = {"scenario": dossier.name, "language": dossier.language, "currency": dossier.currency,
                   "expected": dossier.expected, "got": f"ERREUR {type(error).__name__}: {error}"[:200],
                   "status_ok": False, "code_ok": False, "false_consistent": False, "abstained": False, "codes": [],
                   "why": None}
        durations.append(time.perf_counter() - start)
        rows.append({**row, "columns": corpus.LAYOUT[dossier.language]["priced"], "swapped": first.STYLE["swap"]})
    wrong = [r for r in rows if not (r["status_ok"] and r["code_ok"])]
    print(json.dumps({"bilan": {**corpus.report(rows), "secondes_medianes": round(statistics.median(durations), 3),
                                "secondes_max": round(max(durations), 3)}, "ecarts": wrong},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
