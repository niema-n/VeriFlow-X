"""P7 — corpus synthétique diversifié de factures (vérité connue par construction, aucune donnée réelle).

Deux partitions étanches : DEV (gabarits D1-D6) et EVAL (gabarits E1-E6), avec fournisseurs, clients, articles,
libellés et graines distincts. Toutes les variantes d'un document source (PDF natif, PNG, JPG dégradé, PDF scanné)
restent dans la même partition. Limite assumée : les deux partitions ont le même auteur ; EVAL n'est donc pas un
jeu indépendant (IEB v1, produit par un tiers, complète l'évaluation).

Usage : python -B scripts/p7/corpus.py <dossier_de_sortie>
"""
from __future__ import annotations

import hashlib
import io
import json
import random
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image

FONTS = Path("C:/Windows/Fonts")
FACES = {"arial": "arial.ttf", "times": "times.ttf", "cour": "cour.ttf", "calibri": "calibri.ttf",
         "verdana": "verdana.ttf", "georgia": "georgia.ttf", "tahoma": "tahoma.ttf", "consola": "consola.ttf"}
CENT = Decimal("0.01")

PARTIES = {
    "DEV": {"suppliers": ["Comptoir des Fournitures SARL", "Imprimerie du Littoral SAS", "Northwind Office Supply Inc.",
                          "Maghreb Services Techniques SARL", "Harbor Tools Ltd", "Menuiserie Delorme SA"],
            "clients": ["Société Horizon Rabat", "Cabinet Lemaire", "Blue Ridge Clinic", "Groupe Tazi Distribution"],
            "items": ["Ramettes de papier A4", "Cartouches d'encre noire", "Chaise de bureau ergonomique",
                      "Maintenance du réseau", "Cordless drill kit", "Safety gloves", "Planches de chêne",
                      "Toner laser", "Câbles HDMI 2 m", "Consulting hours"]},
    "EVAL": {"suppliers": ["Atelier Vermeil SARL", "Transports Oukacha SA", "Cedar Valley Hardware LLC",
                           "Lumière Electrique SAS", "Kestrel Logistics Ltd", "Sahara Informatique SARL",
                           "Brightwater Catering Co", "Papeterie Saint-Aubin SARL"],
             "clients": ["Clinique Al Amal", "Mairie de Valbrune", "Oakfield Academy", "Coopérative Argania"],
             "items": ["Disjoncteur 16A", "Gasoil livraison", "Galvanised wire roll", "Ecran 24 pouces",
                       "Plateau repas", "Palette europe", "Installation électrique", "Clavier sans fil",
                       "Rouleau de câble 100 m", "Catering service", "Visite technique", "Ampoules LED"]},
}


def q(value) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def fmt(value: Decimal, style: str) -> str:
    text = f"{value:,.2f}"
    if style == "en":
        return text
    if style == "fr":
        return text.replace(",", " ").replace(".", ",")
    if style == "fr_dot":
        return text.replace(",", "_").replace(".", ",").replace("_", ".")
    return text.replace(",", "")  # plain


class Sheet:
    """Une ou plusieurs pages A4 ; chaque texte posé est aussi conservé comme vérité de lecture."""

    def __init__(self, face: str):
        self.face = str(FONTS / FACES[face])
        self.font = pymupdf.Font(fontfile=self.face)
        self.doc = pymupdf.open()
        self.page = None
        self.texts = []
        self.new_page()

    def new_page(self):
        self.page = self.doc.new_page(width=595, height=842)

    def put(self, x, y, text, size=10, align="left"):
        width = self.font.text_length(text, fontsize=size)
        if align == "right":
            x -= width
        elif align == "center":
            x -= width / 2
        self.page.insert_text((x, y), text, fontsize=size, fontname="F0", fontfile=self.face)
        self.texts.append(text)

    def line(self, x0, y0, x1, y1):
        self.page.draw_line((x0, y0), (x1, y1), width=0.6)

    def box(self, x0, y0, x1, y1):
        self.page.draw_rect(pymupdf.Rect(x0, y0, x1, y1), width=0.6)


def make_lines(rng, items, count, discount=False):
    lines = []
    for name in rng.sample(items, count):
        quantity = Decimal(rng.randint(1, 12))
        price = q(Decimal(rng.randint(350, 180000)) / 100)
        lines.append({"description": name, "quantity": str(quantity), "unit_price": str(price),
                      "amount": str(q(quantity * price))})
    return lines


def table(sheet, y, headers, lines, columns, style, currency_suffix="", bordered=False, size=10, row_h=18):
    """columns : liste (clé, x, alignement). Retourne le y sous le tableau."""
    top = y - 12
    for (key, x, align), header in zip(columns, headers):
        sheet.put(x, y, header, size, align)
    y += row_h
    if bordered:
        sheet.line(45, y - 13, 550, y - 13)
    for line in lines:
        for key, x, align in columns:
            if key == "description":
                text = line["description"]
            elif key == "quantity":
                text = line["quantity"]
            else:
                text = fmt(Decimal(line[key]), style) + currency_suffix
            sheet.put(x, y, text, size, align)
        for extra in line.get("continuation", []):
            y += row_h - 5
            sheet.put(columns[0][1], y, extra, size - 1)
        y += row_h
        if bordered:
            sheet.line(45, y - 13, 550, y - 13)
    if bordered:
        sheet.box(45, top, 550, y - 13)
        for (_, x, align), (_, nx, nalign) in zip(columns, columns[1:]):
            boundary = nx - 8 if nalign == "left" else x + 8 if align == "left" and nalign != "right" else nx - 78
            sheet.line(boundary, top, boundary, y - 13)
    return y + 6


def base_fields(number, iso, supplier, customer, subtotal, tax, total, currency):
    return {"invoice_number": number, "invoice_date": iso, "supplier": supplier, "customer": customer,
            "subtotal_ht": None if subtotal is None else str(subtotal),
            "vat_amount": None if tax is None else str(tax),
            "total_ttc": None if total is None else str(total), "currency": currency}


MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December"]
MONTHS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
             "novembre", "décembre"]


def context(rng, split):
    pool = PARTIES[split]
    month, day = rng.randint(1, 12), rng.randint(1, 28)
    return {"supplier": rng.choice(pool["suppliers"]), "client": rng.choice(pool["clients"]), "items": pool["items"],
            "day": day, "month": month, "year": 2026, "iso": f"2026-{month:02d}-{day:02d}",
            "dmy": f"{day:02d}/{month:02d}/2026", "serial": rng.randint(12, 9870)}


def totals_of(lines, rate):
    subtotal = q(sum(Decimal(line["amount"]) for line in lines))
    tax = q(subtotal * Decimal(rate) / 100)
    return subtotal, tax, subtotal + tax


# ----------------------------------------------------------------------------------------------- gabarits DEV

def d1(rng, ctx, case):
    s = Sheet("arial")
    number = f"FAC-2026-{ctx['serial']:04d}"
    lines = make_lines(rng, ctx["items"], 3)
    st, tax, total = totals_of(lines, 20)
    if case == "inconsistent":
        total += Decimal("15.00")
    s.put(50, 60, "FACTURE", 20)
    s.put(50, 100, f"Fournisseur : {ctx['supplier']}")
    s.put(50, 118, f"Client : {ctx['client']}")
    if case != "missing":
        s.put(50, 150, f"Numéro de facture : {number}")
    s.put(50, 168, f"Date de facture : {ctx['dmy']}")
    cols = [("description", 50, "left"), ("quantity", 300, "right"), ("unit_price", 420, "right"),
            ("amount", 540, "right")]
    y = table(s, 215, ["Désignation", "Quantité", "Prix HT", "Total HT"], lines, cols, "plain", " MAD")
    s.put(50, y + 20, f"Total HT : {st} MAD")
    s.put(50, y + 40, f"TVA (20 %) : {tax} MAD")
    s.put(50, y + 60, f"Total TTC : {total} MAD")
    return s, base_fields(None if case == "missing" else number, ctx["iso"], ctx["supplier"], ctx["client"],
                          st, tax, total, "MAD"), lines, "fr"


def d2(rng, ctx, case):
    s = Sheet("calibri")
    number = f"F{ctx['serial']:05d}"
    lines = make_lines(rng, ctx["items"], 4)
    st, tax, total = totals_of(lines, 20)
    if case == "inconsistent":
        tax += Decimal("9.00")
    s.put(50, 60, ctx["supplier"], 16)
    s.put(50, 78, "12 rue des Tanneurs, 69002 Lyon", 9)
    s.put(545, 60, "FACTURE", 18, "right")
    for i, (label, value) in enumerate((("Fournisseur", ctx["supplier"]), ("Client", ctx["client"]),
                                        ("Numéro de facture", number), ("Date de facture", ctx["dmy"]))):
        if case == "missing" and label == "Date de facture":
            continue
        s.put(50, 120 + 18 * i, label, 11)
        s.put(230, 120 + 18 * i, value, 11)
    cols = [("description", 52, "left"), ("quantity", 320, "right"), ("unit_price", 430, "right"),
            ("amount", 545, "right")]
    y = table(s, 230, ["Désignation", "Qté", "Prix unitaire HT", "Montant HT"], lines, cols, "fr", " €", bordered=True)
    for i, (label, value) in enumerate((("Total HT", st), ("TVA 20 %", tax), ("Total TTC", total))):
        s.put(360, y + 20 + 20 * i, label, 11)
        s.put(545, y + 20 + 20 * i, fmt(value, "fr") + " €", 11, "right")
    return s, base_fields(number, None if case == "missing" else ctx["iso"], ctx["supplier"], ctx["client"],
                          st, tax, total, "EUR"), lines, "fr"


def d3(rng, ctx, case):
    s = Sheet("verdana")
    number = f"INV-{ctx['serial']:05d}"
    lines = make_lines(rng, ctx["items"], 3)
    st, tax, total = totals_of(lines, "7.5")
    if case == "inconsistent":
        total += Decimal("100.00")
    s.put(50, 55, ctx["supplier"], 15)
    s.put(50, 72, "418 Market Street", 9)
    s.put(50, 84, "Columbus, OH 43215", 9)
    s.put(545, 55, "INVOICE", 20, "right")
    s.put(380, 130, "Invoice #", 8)
    s.put(380, 144, number, 11)
    s.put(380, 170, "Invoice date", 8)
    date_text = f"{MONTHS_EN[ctx['month'] - 1]} {ctx['day']}, 2026"
    s.put(380, 184, date_text, 11)
    s.put(50, 130, "Bill To", 8)
    s.put(50, 144, ctx["client"], 11)
    s.put(50, 158, "77 Elm Avenue", 9)
    cols = [("description", 50, "left"), ("quantity", 330, "right"), ("unit_price", 440, "right"),
            ("amount", 545, "right")]
    y = table(s, 240, ["Description", "Qty", "Unit price", "Amount"], lines, cols, "en", "", size=9)
    s.line(320, y, 545, y)
    for i, (label, value) in enumerate((("Subtotal", st), ("Sales Tax (7.5%)", tax), ("Amount Due", total))):
        s.put(330, y + 22 + 20 * i, label, 10)
        s.put(545, y + 22 + 20 * i, "$" + fmt(value, "en"), 10, "right")
    return s, base_fields(number, ctx["iso"], ctx["supplier"], ctx["client"], st, tax, total, "USD"), lines, "en"


def d4(rng, ctx, case):
    s = Sheet("tahoma")
    number = f"2026/{ctx['serial']:04d}"
    lines = make_lines(rng, ctx["items"], 5)
    st, tax, total = totals_of(lines, 20)
    s.put(50, 50, ctx["supplier"], 15)
    s.put(50, 68, "Zone industrielle, Casablanca", 9)
    s.put(297, 105, "FACTURE", 18, "center")
    for x, label, value in ((60, "N° de facture", number), (240, "Date", ctx["dmy"]), (380, "Client", ctx["client"])):
        s.put(x, 140, label, 9)
        s.put(x, 156, value, 11)
    s.box(50, 126, 550, 164)
    cols = [("description", 55, "left"), ("quantity", 310, "right"), ("unit_price", 420, "right"),
            ("amount", 540, "right")]
    y = table(s, 215, ["Libellé", "Qté", "P.U. HT", "Montant HT"], lines, cols, "fr", "", bordered=True)
    for i, (label, value) in enumerate((("Total HT", st), ("Total TVA", tax), ("Net à payer", total))):
        s.put(350, y + 22 + 20 * i, label + " :", 11)
        s.put(540, y + 22 + 20 * i, fmt(value, "fr") + " DH", 11, "right")
    return s, base_fields(number, ctx["iso"], ctx["supplier"], ctx["client"], st, tax, total, "MAD"), lines, "fr"


def d5(rng, ctx, case):
    s = Sheet("georgia")
    number = f"HT{ctx['serial']:06d}"
    lines = make_lines(rng, ctx["items"], 3)
    st = q(sum(Decimal(line["amount"]) for line in lines))
    discount, shipping = q(st * Decimal("0.05")), Decimal("12.00")
    tax = q((st - discount + shipping) * Decimal("0.15"))
    total = st - discount + shipping + tax
    s.put(50, 55, ctx["supplier"], 16)
    s.put(50, 90, "Tax Invoice", 13)
    s.put(50, 120, f"Invoice Number: {number}")
    s.put(330, 120, f"Date: {ctx['day']} {MONTHS_EN[ctx['month'] - 1]} 2026")
    s.put(50, 140, f"Bill To: {ctx['client']}")
    cols = [("description", 50, "left"), ("quantity", 320, "right"), ("unit_price", 430, "right"),
            ("amount", 545, "right")]
    y = table(s, 190, ["Item", "Qty", "Rate", "Amount"], lines, cols, "en")
    for i, (label, value) in enumerate((("Subtotal", st), ("Discount (5%)", -discount), ("Shipping", shipping),
                                        ("VAT 15%", tax), ("Total Due", total))):
        s.put(350, y + 20 + 18 * i, label, 10)
        s.put(545, y + 20 + 18 * i, "GBP " + fmt(value, "en"), 10, "right")
    return s, base_fields(number, ctx["iso"], ctx["supplier"], ctx["client"], st, tax, total, "GBP"), lines, "en"


def d6(rng, ctx, case):
    s = Sheet("times")
    number = f"MD-{ctx['serial']}-26"
    lines = make_lines(rng, ctx["items"], 8)
    lines[1]["continuation"] = ["Référence interne du chantier, livraison", "en deux fois selon planning"]
    st = q(sum(Decimal(line["amount"]) for line in lines))
    part = q(sum(Decimal(line["amount"]) for line in lines[:4]))
    tax_a, tax_b = q(part * Decimal("0.20")), q((st - part) * Decimal("0.10"))
    tax, total = tax_a + tax_b, st + tax_a + tax_b
    s.put(50, 55, f"Émetteur : {ctx['supplier']}", 12)
    s.put(50, 75, f"Facturé à : {ctx['client']}", 12)
    s.put(400, 55, f"Facture n° {number}", 12)
    s.put(400, 75, f"Date : {ctx['dmy']}", 12)
    cols = [("description", 50, "left"), ("quantity", 320, "right"), ("unit_price", 430, "right"),
            ("amount", 545, "right")]
    headers = ["Désignation", "Quantité", "Prix unitaire", "Total HT"]
    table(s, 130, headers, lines[:4], cols, "fr")
    s.put(297, 800, "Page 1 / 2", 9, "center")
    s.new_page()
    y = table(s, 70, headers, lines[4:], cols, "fr")
    for i, (label, value) in enumerate((("Total HT", st), ("TVA 20 %", tax_a), ("TVA 10 %", tax_b),
                                        ("Total TVA", tax), ("Total TTC", total))):
        s.put(360, y + 20 + 18 * i, label, 11)
        s.put(545, y + 20 + 18 * i, fmt(value, "fr") + " €", 11, "right")
    s.put(297, 800, "Page 2 / 2", 9, "center")
    return s, base_fields(number, ctx["iso"], ctx["supplier"], ctx["client"], st, tax, total, "EUR"), lines, "fr"


# ----------------------------------------------------------------------------------------------- gabarits EVAL

def e1(rng, ctx, case):
    s = Sheet("times")
    number = f"A-{ctx['serial']}/26"
    lines = make_lines(rng, ctx["items"], 3)
    st, tax, total = totals_of(lines, 20)
    if case == "inconsistent":
        total -= Decimal("7.00")
    s.put(60, 70, ctx["supplier"], 17)
    s.put(60, 86, "Quartier des Orangers, Rabat", 9)
    s.put(360, 70, f"Facture N° {number}", 13)
    s.put(360, 90, f"Émise le {ctx['day']} {MONTHS_FR[ctx['month'] - 1]} 2026", 11)
    s.put(360, 135, "Destinataire", 9)
    s.put(360, 150, ctx["client"], 12)
    cols = [("description", 60, "left"), ("quantity", 310, "right"), ("unit_price", 430, "right"),
            ("amount", 535, "right")]
    y = table(s, 215, ["Désignation", "Qté", "PU HT", "Montant HT"], lines, cols, "fr_dot")
    for i, (label, value) in enumerate((("Montant HT", st), ("TVA à 20 %", tax), ("Net à payer", total))):
        s.put(330, y + 25 + 19 * i, label, 11)
        s.put(535, y + 25 + 19 * i, fmt(value, "fr_dot") + " MAD", 11, "right")
    return s, base_fields(number, ctx["iso"], ctx["supplier"], ctx["client"], st, tax, total, "MAD"), lines, "fr"


def e2(rng, ctx, case):
    s = Sheet("arial")
    number = f"KL{ctx['serial']:06d}"
    lines = make_lines(rng, ctx["items"], 4)
    st, tax, total = totals_of(lines, 20)
    if case == "inconsistent":
        total += Decimal("50.00")
    s.put(297, 55, "INVOICE", 22, "center")
    s.put(50, 100, f"Seller: {ctx['supplier']}", 11)
    s.put(50, 118, f"Customer: {ctx['client']}", 11)
    if case != "missing":
        s.put(330, 100, f"Invoice ref: {number}", 11)
    s.put(330, 118, f"Issue date: {ctx['iso']}", 11)
    s.put(330, 136, f"Due date: 2026-{min(ctx['month'] + 1, 12):02d}-{ctx['day']:02d}", 11)
    cols = [("description", 52, "left"), ("quantity", 320, "right"), ("unit_price", 430, "right"),
            ("amount", 545, "right")]
    y = table(s, 200, ["Product", "Quantity", "Unit Price", "Line Total"], lines, cols, "en", "", bordered=True)
    for i, (label, value) in enumerate((("Subtotal", st), ("VAT (20%)", tax), ("Total due", total))):
        s.put(340, y + 22 + 20 * i, label + ":", 11)
        s.put(545, y + 22 + 20 * i, "EUR " + fmt(value, "en"), 11, "right")
    return s, base_fields(None if case == "missing" else number, ctx["iso"], ctx["supplier"], ctx["client"],
                          st, tax, total, "EUR"), lines, "en"


def e3(rng, ctx, case):
    s = Sheet("calibri")
    number = f"FV26{ctx['serial']:05d}"
    lines = make_lines(rng, ctx["items"], 3)
    st, tax, total = totals_of(lines, 20)
    if case == "inconsistent":
        tax -= Decimal("4.00")
    date_text = ctx["dmy"].replace("/", "-")
    s.put(50, 58, ctx["supplier"], 18)
    s.put(50, 76, "4 avenue Pasteur", 10)
    s.put(50, 89, "33000 Bordeaux", 10)
    s.put(50, 140, "Référence facture", 11)
    s.put(200, 140, number, 11)
    s.put(50, 158, "Date d'émission", 11)
    s.put(200, 158, date_text, 11)
    s.put(360, 130, "Client", 9)
    s.put(360, 146, ctx["client"], 12)
    s.put(360, 160, "8 place de la Mairie", 10)
    cols = [("description", 50, "left"), ("quantity", 300, "right"), ("unit_price", 420, "right"),
            ("amount", 545, "right")]
    y = table(s, 220, ["Prestation", "Nombre", "Prix unitaire", "Montant"], lines, cols, "fr", " €")
    for i, (label, value) in enumerate((("Montant HT", st), ("Montant TVA", tax), ("Montant TTC", total))):
        s.put(350, y + 30 + 22 * i, label, 12)
        s.put(545, y + 30 + 22 * i, fmt(value, "fr") + " €", 12, "right")
    return s, base_fields(number, ctx["iso"], ctx["supplier"], ctx["client"], st, tax, total, "EUR"), lines, "fr"


def e4(rng, ctx, case):
    s = Sheet("verdana")
    number = f"{ctx['serial']:04d}-2026"
    lines = make_lines(rng, ctx["items"], 5)
    st, tax, total = totals_of(lines, 20)
    s.put(40, 50, f"Vendeur : {ctx['supplier']}", 11)
    s.put(40, 68, f"Acheteur : {ctx['client']}", 11)
    s.put(40, 100, f"FACTURE n° {number}", 14)
    s.put(380, 100, f"Date de facturation : {ctx['dmy']}", 10)
    cols = [("description", 45, "left"), ("quantity", 320, "right"), ("unit_price", 430, "right"),
            ("amount", 545, "right")]
    y = table(s, 150, ["Article", "Qté", "Prix HT", "Total HT"], lines, cols, "plain", "", bordered=True, size=9)
    y += 30
    for x, label, value in ((200, "Total HT", st), (340, "TVA 20%", tax), (480, "Total TTC", total)):
        s.put(x, y, label, 10)
        s.put(x, y + 18, f"{value} DH", 11)
    s.box(190, y - 14, 560, y + 26)
    return s, base_fields(number, ctx["iso"], ctx["supplier"], ctx["client"], st, tax, total, "MAD"), lines, "fr"


def e5(rng, ctx, case):
    s = Sheet("consola")
    number = f"{ctx['serial'] + 20000}"
    lines = make_lines(rng, ctx["items"], 3)
    st, tax, total = totals_of(lines, "6.25")
    s.put(50, 55, ctx["supplier"], 14)
    s.put(50, 70, "902 River Road", 9)
    s.put(50, 82, "Austin, TX 78701", 9)
    s.put(50, 120, "SOLD TO", 9)
    s.put(50, 134, ctx["client"], 11)
    s.put(360, 120, "INVOICE NO", 9)
    s.put(545, 120, number, 11, "right")
    s.put(360, 140, "DATE", 9)
    s.put(545, 140, f"{ctx['month']:02d}/{ctx['day']:02d}/2026", 11, "right")
    cols = [("description", 50, "left"), ("quantity", 320, "right"), ("unit_price", 430, "right"),
            ("amount", 545, "right")]
    y = table(s, 200, ["ITEM", "QTY", "PRICE", "TOTAL"], lines, cols, "en", "", size=10)
    for i, (label, value) in enumerate((("SUBTOTAL", st), ("SALES TAX 6.25%", tax), ("BALANCE DUE", total))):
        s.put(340, y + 20 + 18 * i, label, 10)
        s.put(545, y + 20 + 18 * i, "$" + fmt(value, "en"), 10, "right")
    iso = ctx["iso"]
    return s, base_fields(number, iso, ctx["supplier"], ctx["client"], st, tax, total, "USD"), lines, "en"


def e6(rng, ctx, case):
    s = Sheet("georgia")
    number = f"SI/{ctx['serial']:05d}"
    lines = make_lines(rng, ctx["items"], 9)
    lines[2]["continuation"] = ["Intervention sur site, pièces comprises"]
    st = q(sum(Decimal(line["amount"]) for line in lines))
    discount = q(st * Decimal("0.02"))
    tax = q((st - discount) * Decimal("0.20"))
    total = st - discount + tax
    s.put(50, 50, ctx["supplier"], 15)
    s.put(50, 80, "Nom du client", 9)
    s.put(50, 94, ctx["client"], 11)
    s.put(340, 80, "Numéro de facture", 9)
    s.put(340, 94, number, 11)
    s.put(470, 80, "Date facture", 9)
    s.put(470, 94, ctx["dmy"], 11)
    cols = [("description", 50, "left"), ("quantity", 320, "right"), ("unit_price", 430, "right"),
            ("amount", 545, "right")]
    headers = ["Désignation", "Qté", "PU HT", "Total HT"]
    table(s, 140, headers, lines[:5], cols, "fr")
    s.put(297, 805, "1/2", 9, "center")
    s.new_page()
    y = table(s, 70, headers, lines[5:], cols, "fr")
    for i, (label, value) in enumerate((("Total HT", st), ("Remise 2 %", -discount), ("TVA 20 %", tax),
                                        ("Total TTC", total))):
        s.put(360, y + 22 + 18 * i, label, 11)
        s.put(545, y + 22 + 18 * i, fmt(value, "fr") + " EUR", 11, "right")
    s.put(297, 805, "2/2", 9, "center")
    return s, base_fields(number, ctx["iso"], ctx["supplier"], ctx["client"], st, tax, total, "EUR"), lines, "fr"


def credit_note(rng, ctx, case):
    s = Sheet("arial")
    number = f"AV-{ctx['serial']:04d}"
    lines = make_lines(rng, ctx["items"], 2)
    st, tax, total = totals_of(lines, 20)
    s.put(50, 60, "AVOIR", 20)
    s.put(50, 100, f"Fournisseur : {ctx['supplier']}")
    s.put(50, 118, f"Client : {ctx['client']}")
    s.put(50, 150, f"Numéro de facture : {number}")
    s.put(50, 168, f"Date de facture : {ctx['dmy']}")
    for i, (label, value) in enumerate((("Total HT", -st), ("TVA 20 %", -tax), ("Total TTC", -total))):
        s.put(50, 230 + 20 * i, f"{label} : {value} EUR")
    return s, base_fields(number, ctx["iso"], ctx["supplier"], ctx["client"], None, None, None, "EUR"), [], "fr"


def letter(rng, ctx, case):
    s = Sheet("times")
    s.put(60, 70, ctx["supplier"], 14)
    for i, text in enumerate((f"Rabat, le {ctx['dmy']}", "Objet : changement d'horaires", "Madame, Monsieur,",
                              "Nos bureaux ouvriront désormais à 8 h 30, du lundi au vendredi.",
                              "Un total de 12 agents assurera la permanence téléphonique.",
                              "Nous vous prions d'agréer nos salutations distinguées.")):
        s.put(60, 120 + 22 * i, text, 11)
    return s, dict.fromkeys(base_fields("", "", "", "", None, None, None, "")), [], "fr"


PLAN = {
    "DEV": [(d1, ["normal", "inconsistent", "missing", "normal"]), (d2, ["normal", "inconsistent", "missing", "normal"]),
            (d3, ["normal", "inconsistent", "normal"]), (d4, ["normal", "normal", "normal"]),
            (d5, ["normal", "normal", "normal"]), (d6, ["normal", "normal"]), (credit_note, ["normal"]),
            (letter, ["normal"])],
    "EVAL": [(e1, ["normal", "inconsistent", "normal", "normal"]), (e2, ["normal", "inconsistent", "missing", "normal"]),
             (e3, ["normal", "inconsistent", "normal", "normal"]), (e4, ["normal", "normal", "normal", "normal"]),
             (e5, ["normal", "normal", "normal", "normal"]), (e6, ["normal", "normal", "normal"]),
             (credit_note, ["normal", "normal"]), (letter, ["normal", "normal"])],
}


# ------------------------------------------------------------------------------------------------- dégradations

def render(doc, page_index, dpi):
    pix = doc[page_index].get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def degrade(image, kind, rng):
    array = np.array(image)
    h, w = array.shape[:2]
    noise = np.random.default_rng(rng.randint(0, 2**31))
    if kind == "rotation":
        angle = rng.choice([-1, 1]) * rng.uniform(1.5, 4.0)
        matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        array = cv2.warpAffine(array, matrix, (w, h), borderValue=(255, 255, 255))
    elif kind == "noise":
        array = np.clip(array.astype(np.float32) + noise.normal(0, 14, array.shape), 0, 255).astype(np.uint8)
    elif kind == "blur_contrast":
        array = cv2.GaussianBlur(array, (0, 0), 0.9)
        array = np.clip(array.astype(np.float32) * 0.55 + 90, 0, 255).astype(np.uint8)
    elif kind == "perspective":
        source = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        d = 0.035
        target = np.float32([[w * d, h * d / 2], [w * (1 - d / 3), 0], [w, h], [0, h * (1 - d / 2)]])
        array = cv2.warpPerspective(array, cv2.getPerspectiveTransform(source, target), (w, h),
                                    borderValue=(215, 215, 215))
    elif kind == "lowres":
        array = cv2.resize(array, (int(w * 0.6), int(h * 0.6)), interpolation=cv2.INTER_AREA)
    elif kind == "rot90":
        array = cv2.rotate(array, cv2.ROTATE_90_CLOCKWISE)
    return Image.fromarray(array)


DEGRADATIONS = ["rotation", "noise", "blur_contrast", "perspective", "lowres", "rot90"]


def build(root: Path):
    root.mkdir(parents=True, exist_ok=True)
    manifest = []
    for split, plan in PLAN.items():
        folder = root / split.lower()
        folder.mkdir(exist_ok=True)
        counter = 0
        for template, cases in plan:
            for index, case in enumerate(cases):
                seed = int(hashlib.sha256(f"P7:{split}:{template.__name__}:{index}".encode()).hexdigest()[:12], 16)
                rng = random.Random(seed)
                ctx = context(rng, split)
                sheet, expected, lines, lang = template(rng, ctx, case)
                source = f"{split.lower()}-{template.__name__}-{index}"
                pages = sheet.doc.page_count
                truth = "\n".join(sheet.texts)
                common = {"source_id": source, "split": split, "family": template.__name__, "case": case, "lang": lang,
                          "currency": expected.get("currency"), "pages": pages, "expected": expected,
                          "lines": [{"description": l["description"], "amount": l["amount"]} for l in lines],
                          "text": truth}

                def add(path, fmt_name, quality):
                    manifest.append({"id": path.stem, "path": path.relative_to(root).as_posix(), "format": fmt_name,
                                     "quality": quality, **common})

                pdf = folder / f"{source}.pdf"
                sheet.doc.save(pdf, garbage=3, deflate=True)
                add(pdf, "pdf_native", "clean")
                if pages == 1:
                    png = folder / f"{source}-png150.png"
                    render(sheet.doc, 0, 150).save(png)
                    add(png, "png", "clean")
                    kind = DEGRADATIONS[counter % len(DEGRADATIONS)]
                    jpg = folder / f"{source}-{kind}.jpg"
                    degrade(render(sheet.doc, 0, 150), kind, rng).save(jpg, quality=72)
                    add(jpg, "jpg", kind)
                    counter += 1
                if index % 2 == 0 or pages > 1:
                    scanned = pymupdf.open()
                    for page_index in range(pages):
                        image = render(sheet.doc, page_index, 170)
                        buffer = io.BytesIO()
                        image.save(buffer, "JPEG", quality=80)
                        page = scanned.new_page(width=595, height=842)
                        page.insert_image(page.rect, stream=buffer.getvalue())
                    path = folder / f"{source}-scan.pdf"
                    scanned.save(path)
                    add(path, "pdf_scan", "scan170")
                sheet.doc.close()
    for entry in manifest:
        entry["sha256"] = hashlib.sha256((root / entry["path"]).read_bytes()).hexdigest()
    (root / "manifeste.json").write_text(json.dumps({"version": "P7-corpus-1", "documents": manifest},
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    target = Path(sys.argv[1]).resolve()
    if (target / "manifeste.json").exists():
        raise SystemExit("Corpus déjà construit et gelé : choisissez un autre dossier.")
    documents = build(target)
    from collections import Counter

    print(len(documents), Counter((d["split"], d["format"]) for d in documents))
