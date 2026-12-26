"""T3 — nouvelle campagne : factures PDF fictives, gabarits inédits, références attendues, DEV et RECETTE séparés.

    python -m scripts.p7.nouvelles_factures <dossier>

Aucune pièce jointe, annotation ni script dans les PDF (vérifié à la génération). Les deux partitions ont des
fournisseurs, clients et gabarits distincts. Même auteur que le moteur : la recette n'est pas un corpus indépendant
au sens scientifique, seulement des documents que le moteur n'a jamais lus.
"""

import hashlib
import json
import random
import sys
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pymupdf

CENT = Decimal("0.01")
MOIS = "January February March April May June July August September October November December".split()


def q(value):
    return Decimal(value).quantize(CENT, ROUND_HALF_UP)


def money(value, style):
    text = f"{value:,.2f}"
    if style == "fr":
        return text.replace(",", " ").replace(".", ",")
    return text


SPLITS = {
    "DEV": {"templates": ("grille", "colonnes"),
            "suppliers": ["Papeterie Nejjar SARL", "Outillage Berrada", "Helio Print Ltd", "Sodima Fournitures"],
            "clients": ["Clinique Les Orangers", "Institut Al Amal", "Northfield Schools Trust"],
            "items": ["Rame papier A3", "Cartouche toner noir", "Agrafeuse métal", "Câble réseau 5 m", "Lampe de bureau",
                      "Tournevis isolé", "Registre comptable"]},
    "RECETTE": {"templates": ("bandeau", "encadre", "liste", "annexe"),
                "suppliers": ["Menara Equipement SARL", "Qualitex Industrie", "Bluewater Supplies Inc", "Ateliers Fassi",
                              "Rivage Distribution", "Kestrel Office Co"],
                "clients": ["Groupe Scolaire Andalous", "Hôtel Kasbah Verte", "Meridian Health Partners", "Coopérative Argane"],
                "items": ["Savon liquide 5 L", "Gants nitrile boîte", "Extincteur CO2", "Chaise empilable",
                          "Ramette couleur", "Multiprise 6 prises", "Peinture blanche 10 L", "Cadenas laiton"]},
}


def spec(rng, pool, template, index, case):
    currency = rng.choice(["MAD", "EUR"]) if template not in ("liste",) else "USD"
    lang = "en" if template in ("liste",) else "fr"
    issued = date(2026, 1, 5) + timedelta(days=rng.randrange(300))
    lines = []
    for label in rng.sample(pool["items"], 7 if template == "annexe" else rng.randrange(2, 5)):
        quantity, price = rng.randrange(1, 13), q(rng.randrange(150, 90000) / 100)
        lines.append({"description": label, "quantity": quantity, "unit_price": price, "amount": q(quantity * price)})
    subtotal = sum(line["amount"] for line in lines)
    vat = q(subtotal * Decimal("0.20"))
    total = subtotal + vat
    if case == "inconsistent":
        total += Decimal("10.00")
    prefix = rng.choice(["FA", "INV", "F", "VT"])
    number = f"{prefix}-{issued.year}/{rng.randrange(100, 99999):05d}"
    return {"template": template, "case": case, "lang": lang, "currency": currency, "date": issued, "number": number,
            "supplier": pool["suppliers"][index % len(pool["suppliers"])], "client": rng.choice(pool["clients"]),
            "lines": lines, "subtotal": subtotal, "vat": vat, "total": total}


class Sheet:
    def __init__(self):
        self.pdf = pymupdf.open()
        self.new()

    def new(self):
        self.page = self.pdf.new_page(width=595, height=842)

    def put(self, x, y, text, size=10, right=False):
        text = str(text)
        if right:
            x -= pymupdf.get_text_length(text, fontsize=size)
        self.page.insert_text((x, y), text, fontsize=size)

    def rule(self, x0, y0, x1, y1):
        self.page.draw_line((x0, y0), (x1, y1), width=0.7)


def lines_table(sheet, s, y, headers, lines, style):
    for x, header, right in zip((60, 355, 450, 545), headers, (False, True, True, True)):
        sheet.put(x, y, header, 10, right)
    sheet.rule(55, y + 6, 550, y + 6)
    for line in lines:
        y += 20
        sheet.put(60, y, line["description"])
        sheet.put(355, y, line["quantity"], right=True)
        sheet.put(450, y, money(line["unit_price"], style), right=True)
        sheet.put(545, y, money(line["amount"], style), right=True)
    return y + 10


def totals(sheet, s, y, labels, style, x_label=350):
    for offset, (label, value) in enumerate(zip(labels, (s["subtotal"], s["vat"], s["total"]))):
        sheet.put(x_label, y + 20 * offset, label, 11)
        sheet.put(545, y + 20 * offset, f"{money(value, style)} {s['currency']}", 11, True)


def draw(s):
    sheet = Sheet()
    when = s["date"].strftime("%d/%m/%Y")
    client = None if s["case"] == "missing" else s["client"]
    t = s["template"]
    fr = ("Désignation", "Qté", "PU HT", "Montant HT")
    if t == "grille":
        sheet.put(60, 60, "FACTURE", 20)
        for x, label, value in ((60, "Numéro de facture", s["number"]), (250, "Date de facture", when), (420, "Devise", s["currency"])):
            sheet.put(x, 100, label, 9)
            sheet.put(x, 118, value, 12)
        sheet.put(60, 160, f"Fournisseur : {s['supplier']}", 11)
        if client:
            sheet.put(60, 180, f"Client : {client}", 11)
        y = lines_table(sheet, s, 230, fr, s["lines"], "fr")
        totals(sheet, s, y + 25, ("Total HT", "TVA 20 %", "Total TTC"), "fr")
    elif t == "colonnes":
        sheet.put(200, 50, "FACTURE", 18)
        sheet.put(60, 100, "Fournisseur", 9)
        sheet.put(60, 116, s["supplier"], 11)
        if client:
            sheet.put(330, 100, "Client", 9)
            sheet.put(330, 116, client, 11)
        sheet.put(60, 160, f"Facture N° {s['number']}", 11)
        sheet.put(330, 160, f"Date : {when}", 11)
        y = lines_table(sheet, s, 215, ("Article", "Quantité", "Prix HT", "Total HT"), s["lines"], "en")
        totals(sheet, s, y + 25, ("Sous-total HT", "Montant TVA (20 %)", "Total à payer TTC"), "en")
    elif t == "bandeau":
        sheet.page.draw_rect((40, 35, 555, 75), fill=(0.15, 0.25, 0.4))
        sheet.page.insert_text((60, 62), "FACTURE", fontsize=18, color=(1, 1, 1))
        sheet.put(60, 110, f"Émetteur : {s['supplier']}", 12)
        if client:
            sheet.put(60, 130, f"Facturé à : {client}", 11)
        sheet.put(350, 110, f"N° facture : {s['number']}", 11)
        sheet.put(350, 130, f"Date d'émission : {when}", 11)
        y = lines_table(sheet, s, 190, fr, s["lines"], "fr")
        totals(sheet, s, y + 25, ("Total HT", "Total TVA", "Net à payer"), "fr")
    elif t == "encadre":
        sheet.put(60, 60, s["supplier"], 15)
        sheet.put(60, 78, "Zone industrielle, lot 14", 9)
        sheet.page.draw_rect((340, 45, 555, 120), width=0.8)
        sheet.put(350, 65, "FACTURE", 13)
        sheet.put(350, 85, f"Référence facture : {s['number']}", 10)
        sheet.put(350, 105, f"Date facture : {when}", 10)
        if client:
            sheet.put(60, 150, f"Client : {client}", 11)
        y = lines_table(sheet, s, 200, ("Libellé", "Qté", "Prix unitaire", "Montant"), s["lines"], "fr")
        totals(sheet, s, y + 30, ("Montant HT", "TVA (20 %)", "Montant TTC"), "fr")
    elif t == "liste":
        sheet.put(60, 60, "INVOICE", 20)
        rows = [f"Vendor: {s['supplier']}", f"Invoice Number: {s['number']}",
                f"Invoice Date: {MOIS[s['date'].month - 1]} {s['date'].day}, {s['date'].year}"]
        if client:
            rows.append(f"Bill To: {client}")
        for index, row in enumerate(rows):
            sheet.put(60, 100 + 20 * index, row, 11)
        y = lines_table(sheet, s, 220, ("Item", "Qty", "Unit Price", "Amount"), s["lines"], "en")
        totals(sheet, s, y + 25, ("Subtotal", "VAT (20%)", "Total Due"), "en")
    else:  # annexe : tableau sur deux pages, en-tête répété
        sheet.put(60, 60, "FACTURE", 18)
        sheet.put(60, 90, f"Fournisseur : {s['supplier']}", 11)
        if client:
            sheet.put(60, 108, f"Client : {client}", 11)
        sheet.put(60, 126, f"Numéro de facture : {s['number']}", 11)
        sheet.put(60, 144, f"Date de facture : {when}", 11)
        lines_table(sheet, s, 200, fr, s["lines"][:4], "fr")
        sheet.new()
        y = lines_table(sheet, s, 80, fr, s["lines"][4:], "fr")
        totals(sheet, s, y + 30, ("Total HT", "TVA 20 %", "Total TTC"), "fr")
    return sheet.pdf


def scanned(pdf):
    """Version « scannée » : uniquement des images des pages (aucun texte natif)."""
    out = pymupdf.open()
    for page in pdf:
        target = out.new_page(width=page.rect.width, height=page.rect.height)
        target.insert_image(target.rect, stream=page.get_pixmap(dpi=170).tobytes("png"))
    return out


def inspect(path):
    with pymupdf.open(path) as pdf:
        problems = []
        if pdf.embfile_count():
            problems.append("pièce jointe")
        if any(list(page.annots() or []) or page.get_links() for page in pdf):
            problems.append("annotation ou lien")
    content = path.read_bytes()
    if any(marker in content for marker in (b"/JavaScript", b"/JS ", b"/EmbeddedFile", b"/Launch", b"/OpenAction")):
        problems.append("contenu actif")
    return problems


def main(target: Path):
    manifest = target / "references.json"
    if manifest.exists():
        raise SystemExit("Campagne déjà générée : refus d'écraser des documents figés.")
    documents = []
    for split, pool in SPLITS.items():
        rng = random.Random(f"T3-{split}-2026-12-26")
        count = 8 if split == "DEV" else 16
        (target / split.lower()).mkdir(parents=True, exist_ok=True)
        for index in range(count):
            template = pool["templates"][index % len(pool["templates"])]
            case = {5: "inconsistent", 6: "missing"}.get(index % 8, "normal")
            s = spec(rng, pool, template, index, case)
            pdf = draw(s)
            scan = index % 4 == 3 or (split == "RECETTE" and index in (5, 10))
            if scan:
                pdf = scanned(pdf)
            name = f"{split.lower()}-{index:02d}-{template}{'-scan' if scan else ''}.pdf"
            path = target / split.lower() / name
            pdf.save(path, garbage=4, deflate=True)
            problems = inspect(path)
            assert not problems, (name, problems)
            expected = {"invoice_number": s["number"], "invoice_date": s["date"].isoformat(), "supplier": s["supplier"],
                        "customer": None if case == "missing" else s["client"], "subtotal_ht": str(s["subtotal"]),
                        "vat_amount": str(s["vat"]), "total_ttc": str(s["total"]), "currency": s["currency"]}
            documents.append({"id": name[:-4], "split": split, "path": f"{split.lower()}/{name}", "template": template,
                              "case": case, "scan": scan, "expected": expected,
                              "lines": [{"description": l["description"], "quantity": str(l["quantity"]),
                                         "amount": str(l["amount"])} for l in s["lines"]],
                              "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    manifest.write_text(json.dumps(documents, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(documents)} factures, 0 pièce jointe ni contenu actif ; références : {manifest}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
