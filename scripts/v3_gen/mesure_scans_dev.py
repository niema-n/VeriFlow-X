"""GEN.12 — mesure de DÉVELOPPEMENT sur scans et photographies SIMULÉS (Tesseract seul, aucune écriture en base).

Les factures sont tirées au hasard (graine fixée) par ce script, écrit par l'auteur des règles : le résultat mesure
la chaîne OCR + extraction sur ce générateur, pas la qualification sur des documents réels inconnus.

    python -B scripts/v3_gen/mesure_scans_dev.py [sortie.json]
"""

import json
import random
import sys
import tempfile
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pymupdf
from PIL import Image, ImageChops, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.core import money  # noqa: E402
from backend.app.services import document_analysis_service as analysis  # noqa: E402

LABELS = {
    "fr": ("FACTURE", "Numéro de facture :", "Date de facture :", "Fournisseur :", "Client :", "Total HT :", "TVA :",
           "Total TTC :"),
    "en": ("INVOICE", "Invoice number:", "Invoice date:", "Supplier:", "Customer:", "Subtotal:", "VAT:", "Grand total:"),
    "de": ("RECHNUNG", "Rechnungsnummer:", "Rechnungsdatum:", "Lieferant:", "Kunde:", "Nettobetrag:", "MwSt:",
           "Gesamtbetrag:"),
    "es": ("FACTURA", "Número de factura:", "Fecha de factura:", "Proveedor:", "Cliente:", "Base imponible:", "IVA:",
           "Total factura:"),
}
STYLES = {"fr": (" ", ","), "de": (".", ","), "en": (",", ".")}
STYLE_OF = {"fr": "fr", "en": "en", "de": "de", "es": "de"}
CURRENCIES = ("EUR", "USD", "CHF", "MAD", "TND", "JPY")
FIRST = ("Comptoir", "Atelier", "Maison", "Studio", "Groupe", "Bureau", "Depot", "Relais")
SECOND = ("Aurora", "Boreal", "Cypres", "Delta", "Erable", "Falaise", "Granit", "Horizon", "Iris", "Jasmin")


def draw(rng, language, currency):
    units = money.minor_units(currency)
    ht = Decimal(rng.randrange(1_000, 900_000)).scaleb(-units if units else 0)
    vat = money.round_money(ht * rng.choice((7, 10, 14, 19, 20)) / 100, currency)
    truth = {"invoice_number": f"{rng.choice('ABCDEFGHJKLMNPRSTUVWXYZ')}{rng.choice('ABCDEFGHJKLMNPRSTUVWXYZ')}-{rng.randrange(10000, 99999)}",
             "invoice_date": f"2026-{rng.randrange(1, 13):02d}-{rng.randrange(13, 29):02d}",
             "supplier": f"{rng.choice(FIRST)} {rng.choice(SECOND)}", "currency": currency,
             "customer": f"{rng.choice(FIRST)} {rng.choice(SECOND)}"}
    while truth["customer"] == truth["supplier"]:
        truth["customer"] = f"{rng.choice(FIRST)} {rng.choice(SECOND)}"
    for key, value in zip(("subtotal_ht", "vat_amount", "total_ttc"), (ht, vat, ht + vat)):
        truth[key] = money.amount_text(value, currency)
    return truth


def printed(value, style):
    thousands, decimal = STYLES[style]
    whole, _, fraction = value.partition(".")
    return f"{int(whole):,}".replace(",", thousands) + (decimal + fraction if fraction else "")


def render(truth, language, before):
    title, *labels = LABELS[language]
    year, month, day = truth["invoice_date"].split("-")
    values = [truth["invoice_number"], f"{day}.{month}.{year}" if language == "de" else f"{day}/{month}/{year}",
              truth["supplier"], truth["customer"]]
    for key in ("subtotal_ht", "vat_amount", "total_ttc"):
        text = printed(truth[key], STYLE_OF[language])
        values.append(f"{truth['currency']} {text}" if before else f"{text} {truth['currency']}")
    pdf = pymupdf.open()
    page = pdf.new_page(width=595, height=842)
    page.insert_text((60, 80), title, fontsize=18)
    for index, (label, value) in enumerate(zip(labels, values)):
        y = 140 + 34 * index
        page.insert_text((60, y), label, fontsize=12)
        page.insert_text((300, y), value, fontsize=12)
    pixmap = page.get_pixmap(dpi=200)
    return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)


def degrade(rng, image):
    """Photographie simulée : inclinaison, flou léger, éclairage inégal, bruit, compression."""
    image = image.convert("L").rotate(rng.uniform(-2.5, 2.5), expand=True, fillcolor=255)
    image = image.filter(ImageFilter.GaussianBlur(rng.uniform(0.6, 1.1)))
    shade = Image.linear_gradient("L").resize(image.size).point(lambda v: 255 - int(v * 0.30))
    image = ImageChops.multiply(image, shade)
    noise = Image.effect_noise(image.size, 14)
    return ImageChops.add(image, noise, scale=1.0, offset=-128)


def main():
    rng = random.Random(20261228)
    results, durations = Counter(), []
    detail = []
    fields = ("invoice_number", "invoice_date", "supplier", "customer", "subtotal_ht", "vat_amount", "total_ttc",
              "currency")
    with tempfile.TemporaryDirectory() as folder:
        index = 0
        for language in LABELS:
            for currency in CURRENCIES:
                truth = draw(rng, language, currency)
                clean = render(truth, language, before=index % 2 == 0)
                for kind, image, name in (("scan", clean, f"{index}-scan.png"),
                                          ("photo", degrade(rng, clean), f"{index}-photo.jpg")):
                    path = Path(folder) / name
                    image.save(path, **({"quality": 60} if name.endswith(".jpg") else {}))
                    started = time.perf_counter()
                    try:
                        read = analysis.analyze(path, engine="tesseract")
                        read = read.get("fields", read)
                    except Exception as error:  # un échec est compté, pas masqué
                        read = {"error": type(error).__name__}
                    durations.append(time.perf_counter() - started)
                    for field in fields:
                        value = read.get(field)
                        outcome = "abstention" if value is None else "exact" if str(value) == truth[field] else "faux"
                        results[kind, outcome] += 1
                        if outcome != "exact":
                            detail.append({"kind": kind, "language": language, "currency": currency, "field": field,
                                           "outcome": outcome, "expected": truth[field], "read": value,
                                           "error": read.get("error")})
                index += 1
    durations.sort()
    summary = {kind: {outcome: results[kind, outcome] for outcome in ("exact", "faux", "abstention")}
               for kind in ("scan", "photo")}
    report = {"documents": len(durations), "fields_per_document": len(fields), "summary": summary,
              "seconds": {"median": round(durations[len(durations) // 2], 2), "max": round(durations[-1], 2)},
              "not_exact": detail}
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "not_exact"}, ensure_ascii=False))
    for (kind, language, currency, outcome), count in sorted(Counter(
            (item["kind"], item["language"], item["currency"], item["outcome"]) for item in detail).items()):
        print(kind, language, currency, outcome, count)
    for item in [item for item in detail if item["outcome"] == "faux"][:25]:
        print("FAUX", item["kind"], item["language"], item["currency"], item["field"], item["expected"], "->", item["read"])


if __name__ == "__main__":
    main()
