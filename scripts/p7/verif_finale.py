"""Vérification finale sur des documents jamais utilisés pour développer le moteur.

    python -m scripts.p7.verif_finale <dossier_html> <dossier_rendu> <sortie>

Partie A : factures fictives HTML écrites hors de la phase P7 (vérité lue dans le HTML), rendues puis dégradées.
Partie B : cas complexes générés ici (remise, deux taux de TVA, devises, multipage) : même auteur que le moteur.
"""

import html
import json
import re
import shutil
import sys
from decimal import Decimal
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageEnhance


def truth_of(source: str) -> dict:
    text = html.unescape(re.sub(r"<style.*?</style>", "", source, flags=re.S))
    plain = re.sub(r"<[^>]+>", "\n", text)
    pick = lambda pattern: (m.group(1).strip() if (m := re.search(pattern, plain)) else None)
    date = pick(r"Date[^:]*:\s*(\d\d/\d\d/\d{4})")
    money = lambda pattern: (pick(pattern) or "").replace(" ", "").replace(" ", "").replace(",", ".") or None
    cells = [[html.unescape(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.S)]
             for row in re.findall(r"<tr[^>]*>(.*?)</tr>", text, flags=re.S)]
    return {
        "expected": {"invoice_number": pick(r"N°\s*(\S+)"),
                     "invoice_date": "-".join(reversed(date.split("/"))) if date else None,
                     "supplier": pick(r"(?:Émetteur|Fournisseur)[^—:]*[—:]\s*(.+)"),
                     "customer": pick(r"(?:Destinataire|Client)[^:]*:\s*(.+)"),
                     "subtotal_ht": money(r"(?:Sous-total HT|Total HT)[^:]*:\s*([\d \u202f.,]+)"),
                     "vat_amount": money(r"TVA[^:]*:\s*([\d \u202f.,]+)"),
                     "total_ttc": money(r"Total TTC[^:]*:\s*([\d \u202f.,]+)"), "currency": "EUR"},
        "lines": [{"description": row[0], "amount": re.sub(r"[^\d.,]", "", row[-1]).replace(",", ".")}
                  for row in cells if len(row) >= 4],
    }


def degrade(source: Path, target: Path, kind: str):
    image = Image.open(source).convert("RGB")
    if kind == "incline":
        image = image.rotate(4, expand=True, fillcolor=(255, 255, 255))
    elif kind == "contraste":
        image = ImageEnhance.Brightness(ImageEnhance.Contrast(image).enhance(0.35)).enhance(0.85)
    elif kind == "photo":  # perspective, fond sombre, bruit, comme une prise de vue à main levée
        array = np.array(image)
        h, w = array.shape[:2]
        src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        dst = np.float32([[w * .07, h * .05], [w * .96, h * .02], [w * 1.0, h * .97], [w * .02, h * .99]])
        warped = cv2.warpPerspective(array, cv2.getPerspectiveTransform(src, dst), (w, h), borderValue=(70, 60, 50))
        noise = np.random.default_rng(7).normal(0, 7, warped.shape)
        image = Image.fromarray(np.clip(warped + noise, 0, 255).astype(np.uint8))
    image.save(target, quality=88)


def complex_case(path: Path, kind: str) -> dict:
    pdf = pymupdf.open()
    page = pdf.new_page()
    put = lambda x, y, t, s=10: page.insert_text((x, y), t, fontsize=s)
    currency = {"devise_usd": "USD", "devise_mad": "MAD"}.get(kind, "EUR")
    number, when = f"VF-{kind[:3].upper()}-2207", "22/07/2026"
    put(60, 60, "FACTURE", 18)
    for i, row in enumerate(["Fournisseur : Nordtek Composants", "Client : Ferme Atlas",
                             f"Numéro de facture : {number}", f"Date de facture : {when}"]):
        put(60, 90 + 18 * i, row, 11)
    lines = [("Capteur humidité", 4, Decimal("125.00")), ("Passerelle radio", 1, Decimal("480.00")),
             ("Câble blindé 25 m", 6, Decimal("18.50"))]
    if kind == "multipage":
        lines = lines * 1 + [("Boîtier étanche", 3, Decimal("42.00")), ("Alimentation 24 V", 2, Decimal("65.00"))]
    def header(y):
        for x, t in zip((60, 300, 390, 480), ("Désignation", "Quantité", "Prix HT", "Total HT")):
            put(x, y, t)
    header(180)
    y, subtotal = 200, Decimal("0")
    for index, (label, quantity, price) in enumerate(lines):
        if kind == "multipage" and index == 3:
            page = pdf.new_page()
            header(80)
            y = 100
        amount = quantity * price
        subtotal += amount
        for x, t in zip((60, 300, 390, 480), (label, str(quantity), f"{price:.2f}", f"{amount:.2f}")):
            put(x, y, t)
        y += 20
    rows = [("Total HT", subtotal)]
    if kind == "remise":
        discount = Decimal("50.00")
        vat = (subtotal - discount) * Decimal("0.20")
        rows += [("Remise", -discount), ("TVA (20 %)", vat)]
        total = subtotal - discount + vat
    elif kind == "deux_taux":
        a, b = Decimal("500.00") * Decimal("0.20"), (subtotal - Decimal("500.00")) * Decimal("0.10")
        vat = a + b
        rows += [("TVA 20 %", a), ("TVA 10 %", b), ("Total TVA", vat)]
        total = subtotal + vat
    else:
        vat = subtotal * Decimal("0.20")
        rows += [("TVA (20 %)", vat)]
        total = subtotal + vat
    rows.append(("Total TTC", total))
    for label, value in rows:
        y += 20
        put(300, y, f"{label} : {value:.2f} {currency}", 11)
    pdf.save(path)
    return {"expected": {"invoice_number": number, "invoice_date": "2026-07-22", "supplier": "Nordtek Composants",
                         "customer": "Ferme Atlas", "subtotal_ht": f"{subtotal:.2f}", "vat_amount": f"{vat:.2f}",
                         "total_ttc": f"{total:.2f}", "currency": currency},
            "lines": [{"description": l, "amount": f"{q * p:.2f}"} for l, q, p in lines]}


def main(source: Path, rendered: Path, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    documents = []
    variants = [("pdf", "natif"), ("png", "image"), ("jpg", "incline"), ("jpg", "contraste"), ("jpg", "photo")]
    for index, page in enumerate(sorted(source.glob("*.html"))):
        truth = truth_of(page.read_text(encoding="utf-8"))
        # chaque facture en PDF natif, puis une seule variante image (4 familles à tour de rôle)
        for suffix, kind in (variants[0], variants[1 + index % 4]):
            name = f"A-{page.stem}-{kind}.{suffix}"
            if kind == "natif":
                shutil.copy(rendered / f"{page.stem}.pdf", out / name)
            elif kind == "image":
                shutil.copy(rendered / f"{page.stem}.png", out / name)
            else:
                degrade(rendered / f"{page.stem}.png", out / name, kind)
            documents.append({"name": name, "part": "A", "condition": kind, **truth})
    for kind in ("remise", "deux_taux", "devise_usd", "devise_mad", "multipage"):
        name = f"B-{kind}.pdf"
        documents.append({"name": name, "part": "B", "condition": kind, **complex_case(out / name, kind)})
    (out / "verite.json").write_text(json.dumps(documents, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(documents), "documents")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:4]))
