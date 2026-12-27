"""DOC.35 / DOC.38 — corpus annoté NEUF : mises en page, fournisseurs et articles jamais utilisés pour le développement.

    python -m scripts.p7.corpus_gele evaluation <dossier>   30 documents dégradés + références (refuse d'écraser)
    python -m scripts.p7.corpus_gele photos <dossier>       6 factures à IMPRIMER puis photographier + références

Documents fictifs. Même auteur que le moteur : « indépendant » signifie jamais lu ni ajusté, pas tiers.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pymupdf

from scripts.p7.nouvelles_factures import MOIS, Sheet, inspect, money, q

SUPPLIERS = ["Verrerie Tamelloult", "Cordage & Fils Ouazzani", "Meridian Bearings Ltd", "Orchard Labware Inc",
             "Faience Ziz SARL", "Hydraulique Sebou", "Brightwater Textiles", "Menuiserie Aït Baha"]
CLIENTS = ["Lycée Ibn Tofail", "Coopérative Tifaouine", "Harbour View Clinic", "Maison Rurale Imlil", "Atlas Robotics Lab"]
ITEMS = ["Bocal verre 1 L", "Corde chanvre 20 m", "Roulement 6204", "Bécher gradué", "Carrelage émaillé",
         "Raccord laiton 3/4", "Tissu coton écru", "Étagère pin", "Joint torique", "Vanne d'arrêt", "Panneau MDF"]
TEMPLATES = ("colonne_droite", "ticket", "ventile", "anglais_deux", "bordereau")
CONDITIONS = ("clean", "noise", "blur_contrast", "rotation", "perspective", "lowres", "scan")


def specification(rng: random.Random, index: int, template: str) -> dict:
    english = template == "anglais_deux"
    currency = rng.choice(["GBP", "USD"]) if english else rng.choice(["MAD", "EUR"])
    issued = date(2026, 2, 1) + timedelta(days=rng.randrange(280))
    lines = [{"description": label, "quantity": (quantity := rng.randrange(2, 15)),
              "unit_price": (price := q(rng.randrange(120, 60000) / 100)), "amount": q(quantity * price)}
             for label in rng.sample(ITEMS, rng.randrange(2, 5))]
    subtotal = sum(line["amount"] for line in lines)
    discount = q(subtotal * Decimal("0.05")) if template == "bordereau" else Decimal("0")
    if template == "ventile":
        split = max(1, len(lines) // 2)
        bases = {Decimal(20): sum(l["amount"] for l in lines[:split]), Decimal(10): sum(l["amount"] for l in lines[split:])}
    else:
        bases = {Decimal(20): subtotal - discount}
    vats = {rate: q(base * rate / 100) for rate, base in bases.items()}
    vat = sum(vats.values())
    case = "inconsistent" if index % 10 == 7 else "missing" if index % 10 == 9 else "normal"
    total = subtotal - discount + vat + (Decimal("12.00") if case == "inconsistent" else 0)
    return {"template": template, "case": case, "currency": currency, "date": issued, "lines": lines,
            "number": f"{rng.choice(['FC', 'SI', 'NF', 'DOC'])}{issued.year % 100}-{rng.randrange(1000, 99999)}",
            "supplier": SUPPLIERS[index % len(SUPPLIERS)], "client": rng.choice(CLIENTS), "subtotal": subtotal,
            "discount": discount, "bases": bases, "vats": vats, "vat": vat, "total": total}


def draw(s: dict):
    sheet = Sheet()
    t, client = s["template"], None if s["case"] == "missing" else s["client"]
    when = s["date"].strftime("%d/%m/%Y")
    style = "en" if t == "anglais_deux" else "fr"
    amount = lambda value: f"{money(value, style)} {s['currency']}"

    def table(y, headers, xs):
        for x, header, right in zip(xs, headers, (False, True, True, True)):
            sheet.put(x, y, header, 10, right)
        sheet.rule(xs[0] - 4, y + 6, 548, y + 6)
        for line in s["lines"]:
            y += 21
            sheet.put(xs[0], y, line["description"])
            sheet.put(xs[1], y, line["quantity"], right=True)
            sheet.put(xs[2], y, money(line["unit_price"], style), right=True)
            sheet.put(xs[3], y, money(line["amount"], style), right=True)
        return y + 12

    def rows(y, pairs, x=330, step=21):
        for offset, (label, value) in enumerate(pairs):
            sheet.put(x, y + step * offset, label, 11)
            sheet.put(545, y + step * offset, value, 11, True)
        return y + step * len(pairs)

    if t == "colonne_droite":
        sheet.put(52, 62, s["supplier"], 16)
        sheet.put(52, 80, "Route de Safi, km 7", 9)
        sheet.put(360, 62, "FACTURE", 17)
        sheet.put(360, 90, f"N° de facture : {s['number']}")
        sheet.put(360, 108, f"Date : {when}")
        if client:
            sheet.put(52, 140, f"Adressée à : {client}", 11)
        y = table(195, ("Produit", "Qté", "P.U. HT", "Total HT"), (52, 330, 440, 545))
        rows(y + 22, (("Total HT", amount(s["subtotal"])), ("TVA 20 %", amount(s["vat"])), ("Total TTC", amount(s["total"]))))
    elif t == "ticket":
        sheet.put(170, 50, s["supplier"], 14)
        sheet.put(170, 70, f"Facture n° {s['number']}", 11)
        sheet.put(170, 88, f"Émise le {when}", 11)
        if client:
            sheet.put(170, 106, f"Client : {client}", 11)
        y = table(150, ("Article", "Qté", "Prix", "Montant"), (110, 330, 400, 480))
        rows(y + 20, (("Montant HT", amount(s["subtotal"])), ("Montant TVA (20 %)", amount(s["vat"])),
                      ("Net à payer", amount(s["total"]))), x=260)
    elif t == "ventile":
        sheet.put(60, 55, "FACTURE", 20)
        sheet.put(60, 85, f"Fournisseur : {s['supplier']}", 11)
        sheet.put(60, 103, f"Numéro de facture : {s['number']}", 11)
        sheet.put(60, 121, f"Date de facture : {when}", 11)
        if client:
            sheet.put(60, 139, f"Client : {client}", 11)
        y = table(185, ("Désignation", "Qté", "PU HT", "Montant HT"), (60, 335, 445, 545))
        y = rows(y + 22, (("Total HT", amount(s["subtotal"])),))
        for rate in sorted(s["bases"], reverse=True):
            sheet.put(60, y + 6, f"Base HT {rate} % : {amount(s['bases'][rate])}", 11)
            sheet.put(330, y + 6, f"TVA {rate} % : {amount(s['vats'][rate])}", 11)
            y += 21
        rows(y + 14, (("Total TVA", amount(s["vat"])), ("Total TTC", amount(s["total"]))))
    elif t == "anglais_deux":
        sheet.put(55, 55, "TAX INVOICE", 18)
        sheet.put(55, 92, "Supplier", 9)
        sheet.put(55, 108, s["supplier"], 11)
        sheet.put(330, 92, f"Invoice No: {s['number']}", 11)
        sheet.put(330, 110, f"Issue date: {s['date'].day} {MOIS[s['date'].month - 1]} {s['date'].year}", 11)
        if client:
            sheet.put(55, 140, f"Bill To: {client}", 11)
        y = table(190, ("Description", "Qty", "Unit Price", "Line Total"), (55, 330, 440, 545))
        rows(y + 22, (("Net total", amount(s["subtotal"])), ("VAT 20%", amount(s["vat"])), ("Amount due", amount(s["total"]))))
    else:  # bordereau : remise avant TVA
        sheet.put(60, 55, "FACTURE", 16)
        sheet.put(60, 80, f"Émetteur : {s['supplier']}", 11)
        sheet.put(330, 80, f"Réf. facture : {s['number']}", 11)
        sheet.put(330, 98, f"Date de facturation : {when}", 11)
        if client:
            sheet.put(60, 98, f"Destinataire : {client}", 11)
        y = table(150, ("Libellé", "Quantité", "Prix unitaire", "Montant"), (60, 345, 450, 545))
        rows(y + 22, (("Total HT", amount(s["subtotal"])), ("Remise 5 %", f"-{amount(s['discount'])}"),
                      ("TVA 20 %", amount(s["vat"])), ("Total TTC", amount(s["total"]))))
    return sheet.pdf


def expected(s: dict) -> dict:
    return {"invoice_number": s["number"], "invoice_date": s["date"].isoformat(), "supplier": s["supplier"],
            "customer": None if s["case"] == "missing" else s["client"], "subtotal_ht": str(s["subtotal"]),
            "vat_amount": str(s["vat"]), "total_ttc": str(s["total"]), "currency": s["currency"]}


def evaluation(target: Path, count: int = 30) -> None:
    import numpy as np
    from PIL import Image

    from scripts.p7.corpus import degrade

    manifest = target / "manifeste.json"
    if manifest.exists():
        raise SystemExit("Corpus déjà figé : refus de l'écraser.")
    target.mkdir(parents=True, exist_ok=True)
    rng = random.Random("DOC35-2026-12-27")
    documents = []
    for index in range(count):
        template, condition = TEMPLATES[index % len(TEMPLATES)], CONDITIONS[index % len(CONDITIONS)]
        s = specification(rng, index, template)
        pdf = draw(s)
        text = "\n".join(page.get_text("text", sort=True) for page in pdf)
        pixels = pdf[0].get_pixmap(dpi=150, alpha=False)
        image = Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples)
        if condition not in ("clean", "scan"):
            image = degrade(image, condition, rng)
        if condition == "scan":
            out = pymupdf.open()
            page = out.new_page(width=595, height=842)
            page.insert_image(page.rect, stream=pixels.tobytes("png"))
            path = target / f"gele-{index:02d}.pdf"
            out.save(path, garbage=4, deflate=True)
        elif condition == "clean":
            path = target / f"gele-{index:02d}.png"
            image.save(path)
        else:
            path = target / f"gele-{index:02d}.jpg"
            image.save(path, quality=85)
        documents.append({"id": path.stem, "file": path.name, "template": template, "condition": condition,
                          "case": s["case"], "expected": expected(s), "text": text,
                          "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    manifest.write_text(json.dumps(documents, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(documents), "documents figés dans", target)


def photos(target: Path) -> None:
    bundle, references = target / "a-imprimer.pdf", target / "references.json"
    if bundle.exists():
        raise SystemExit("Kit déjà généré : refus de l'écraser.")
    (target / "recues").mkdir(parents=True, exist_ok=True)
    rng = random.Random("DOC38-2026-12-27")
    out, documents = pymupdf.open(), []
    for number, template in enumerate(("colonne_droite", "ticket", "ventile", "anglais_deux", "bordereau", "colonne_droite"), 1):
        s = specification(rng, number + 1, template)
        page_pdf = draw(s)
        page_pdf[0].insert_text((520, 830), f"P{number}", fontsize=9)  # repère pour associer la photo
        out.insert_pdf(page_pdf)
        documents.append({"id": f"P{number}", "template": template, "expected": expected(s)})
    out.save(bundle, garbage=4, deflate=True)
    out.close()
    assert not inspect(bundle)
    references.write_text(json.dumps(documents, ensure_ascii=False, indent=1), encoding="utf-8")
    print("6 pages à imprimer :", bundle)


if __name__ == "__main__":
    {"evaluation": evaluation, "photos": photos}[sys.argv[1]](Path(sys.argv[2]))
