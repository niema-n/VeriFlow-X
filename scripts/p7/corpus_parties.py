"""Corpus de DÉVELOPPEMENT pour le fournisseur et le client sans libellé : factures fictives et pièges.

    python -m scripts.p7.corpus_parties <dossier> <graine> [nombre]

La vérité attendue est « None » quand le nom n'est pas déterminable : toute valeur affirmée est alors fausse.
"""

import json
import random
import sys
from pathlib import Path

import pymupdf

from backend.app.services import document_analysis_service

HEADS = ["Atelier", "Comptoir", "Verrerie", "Menuiserie", "Transports", "Imprimerie", "Cooperative", "Papeterie"]
TAILS = ["Belvedere", "Horizon", "Lagune", "Citadelle", "Palmeraie", "Falaise", "Oliveraie", "Sablon"]
FIRST = ["Karim", "Salma", "Youssef", "Imane", "Hamid", "Nadia", "Rachid", "Leila"]
LAST = ["Ouazzani", "Berrada", "Tazi", "Bennani", "Alaoui", "Chraibi", "Filali", "Sqalli"]
STREETS = ["rue des Amandiers", "avenue du Phare", "boulevard des Tanneurs", "impasse du Puits", "route de la Gare"]
CITIES = ["90000 Tanger", "10000 Rabat", "20250 Casablanca", "40000 Marrakech", "30000 Fes"]


def build(seed: int):
    rng = random.Random(seed)
    company = f"{rng.choice(HEADS)} {rng.choice(TAILS)}"
    legal = f"{company} {rng.choice(['SARL', 'SA', 'SAS'])}"
    person = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    address = [f"{rng.randrange(2, 90)} {rng.choice(STREETS)}", rng.choice(CITIES)]
    supplier_style = ("header", "organisation", "logo_footer", "logo_web")[seed % 4]
    customer_style = ("block", "civility", "company", "absent")[(seed // 4) % 4]
    trap = ("none", "bank", "site", "adviser", "items")[seed % 5]
    rows, truth = [], {"supplier": None, "customer": None}

    def block(x, y, lines, size=11):
        rows.extend((x, y + 16 * index, line, size) for index, line in enumerate(lines))

    if supplier_style == "header":
        domain = company.split()[1].lower()
        block(40, 50, [legal, f"{rng.randrange(2, 90)} {rng.choice(STREETS)}", f"www.{domain}.ma"])
        truth["supplier"] = legal
    elif supplier_style == "organisation":
        name = f"Societe Regionale des Eaux du {company.split()[1]} SA"
        block(40, 50, [name, f"www.sre{company.split()[1][0].lower()}.ma", "Centre de relation clientele 0800 000 000"])
        block(40, 800, [f"Siege social : {rng.choice(STREETS)} {rng.choice(CITIES)}"], 9)
        truth["supplier"] = name   # imprimé en en-tête, et le domaine reprend ses initiales
    elif supplier_style == "logo_footer":
        block(40, 790, [f"{legal} - Capital social 100 000 DH - Siege social {rng.choice(CITIES)}"], 9)
        truth["supplier"] = legal
    else:
        block(40, 100, [f"www.{company.split()[1].lower()}.ma"])

    if customer_style in ("block", "civility"):
        shown = person if customer_style == "block" else f"M. {person}"
        block(350, 150, [shown, *address])
        truth["customer"] = person
    elif customer_style == "company":
        block(350, 150, [f"Clinique {rng.choice(TAILS)} SARL", *address, f"ICE {rng.randrange(10**14, 10**15)}"])

    if trap == "bank":
        block(350, 330, [f"Banque {rng.choice(TAILS)}", "Agence Centre", f"12 {rng.choice(STREETS)}"])
    elif trap == "site":
        block(40, 330, [f"Chantier {rng.choice(TAILS)}", f"7 {rng.choice(STREETS)}", rng.choice(CITIES)])
    elif trap == "adviser":
        block(40, 150, [f"{rng.choice(FIRST)} {rng.choice(LAST)}", "Conseiller commercial", "Tel 0600 000 000"])
    elif trap == "items":
        block(40, 440, ["Chaise Ergonomique Noire", "Lot de 10 pour la route 450,00"])

    number = f"F{rng.randrange(10**6, 10**7)}"
    block(40, 250, [f"Facture N° {number}", f"Date : {rng.randrange(1, 28):02d}/{rng.randrange(1, 13):02d}/2026"])
    ht = rng.randrange(100, 900)
    block(350, 560, [f"Total HT {ht},00 MAD", f"TVA 20% {ht // 5},{(ht % 5) * 2}0 MAD",
                     f"Total TTC {ht + ht // 5},{(ht % 5) * 2}0 MAD"])
    return rows, truth, {"supplier_style": supplier_style, "customer_style": customer_style, "trap": trap}


def render(rows, seed: int, path: Path) -> None:
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=595, height=842)
        for x, y, text, size in rows:
            page.insert_text((x, y), text, fontsize=size, fontname=("helv", "tiro")[seed % 2])
        page.get_pixmap(dpi=(200, 150)[(seed // 2) % 2]).save(path)


def main() -> None:
    folder, start = Path(sys.argv[1]), int(sys.argv[2])
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 40
    folder.mkdir(parents=True, exist_ok=True)
    totals = {name: {"exact": 0, "abstention": 0, "faux": 0, "absent_correct": 0} for name in ("supplier", "customer")}
    records = []
    for seed in range(start, start + count):
        rows, truth, kind = build(seed)
        path = folder / f"parties-{seed}.png"
        render(rows, seed, path)
        fields = document_analysis_service.analyze(path)["fields"]
        for name, expected in truth.items():
            found = fields.get(name)
            verdict = ("absent_correct" if found is None and expected is None else
                       "abstention" if found is None else
                       "exact" if expected and found.casefold() == expected.casefold() else "faux")
            totals[name][verdict] += 1
            if verdict == "faux":
                print(f"FAUX {path.name} {name}: {found!r} (attendu {expected!r}) {kind}", flush=True)
        records.append({"file": path.name, "truth": truth, "found": {n: fields.get(n) for n in truth}, **kind})
    (folder / f"resultat-{start}.json").write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
    print("graine", start, "documents", count, totals, flush=True)


if __name__ == "__main__":
    main()
