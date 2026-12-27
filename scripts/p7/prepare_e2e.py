"""P7.B32 — comptes jetables et documents fictifs pour les parcours Playwright, sur une pile ISOLÉE.

    python -m scripts.p7.prepare_e2e <admin.json> <sortie.json>

Chaque exécution produit des documents au contenu unique (le dépôt refuse les doublons).
"""

import json
import secrets
import sys
import uuid
from pathlib import Path

import pymupdf

from scripts.p6_recette import Client, invoices, submit, wait_batch

ROWS = ["Fournisseur : Comptoir Parcours", "Client : Atelier Parcours", "Numéro de facture : {number}",
        "Date de facture : 14/03/2026", "Désignation", "Total HT : 120.00 EUR", "TVA (20 %) : 24.00 EUR",
        "Total TTC : 144.00 EUR"]


def document(number, *, second_page=False, raster=False):
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=595, height=842)
        page.insert_text((200, 60), "FACTURE", fontsize=22)
        for index, row in enumerate(ROWS[:5]):
            page.insert_text((60, 120 + 30 * index), row.format(number=number), fontsize=13)
        if second_page:
            page = pdf.new_page(width=595, height=842)
        for index, row in enumerate(ROWS[5:]):
            page.insert_text((60, 320 + 30 * index), row, fontsize=13)
        if not raster:
            return pdf.tobytes()
        return pdf[0].get_pixmap(dpi=150).tobytes("png")


def gap_invoice(number):
    """Scan dont le TTC imprimé dépasse HT + TVA de 10 : montants lus mais non retenus."""
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=595, height=842)
        page.insert_text((200, 60), "FACTURE", fontsize=22)
        rows = [row.format(number=number) for row in ROWS[:4]]
        rows += ["Total HT : 120.00 EUR", "TVA (20 %) : 24.00 EUR", "Total TTC : 154.00 EUR"]
        for index, row in enumerate(rows):
            page.insert_text((60, 130 + 40 * index), row, fontsize=15)
        return page.get_pixmap(dpi=200).tobytes("png")


def table_invoice(number):
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=595, height=842)
        for index, row in enumerate(["Fournisseur : Comptoir Parcours", f"Numéro de facture : {number}",
                                     "Date de facture : 14/03/2026"]):
            page.insert_text((60, 60 + 22 * index), row, fontsize=12)
        for x, header in zip((60, 300, 390, 480), ("Désignation", "Quantité", "Prix HT", "Total HT")):
            page.insert_text((x, 160), header)
        for y, cells in ((185, ("Vis M8", "10", "1.50", "15.00")), (205, ("Ecrou M8", "10", "0.50", "5.00"))):
            for x, text in zip((60, 300, 390, 480), cells):
                page.insert_text((x, y), text)
        for index, row in enumerate(["Total HT : 20.00 EUR", "TVA (20 %) : 4.00 EUR", "Total TTC : 24.00 EUR"]):
            page.insert_text((60, 260 + 22 * index), row, fontsize=12)
        return pdf.tobytes()


def account(admin, role, run):
    name, temporary, password = f"p7.{role}{run}", "Prov-" + secrets.token_urlsafe(14), "E2e-" + secrets.token_urlsafe(18)
    created = admin.send("POST", "/api/v1/users", json={"username": name, "role": role, "initial_password": temporary})
    assert created.status_code == 201, created.text
    client = Client(str(admin.http.base_url), name, temporary)
    assert client.send("POST", "/api/v1/auth/password",
                       json={"current_password": temporary, "new_password": password}).status_code == 200
    return {"username": name, "password": password}, client


def main(admin_file, output):
    config = json.loads(Path(admin_file).read_text(encoding="utf-8"))
    admin = Client(config["base_url"], config["username"], config["password"])
    run = uuid.uuid4().hex[:5]
    accounts, clients = {}, {}
    for role in ("operator", "validator", "auditor"):
        accounts[role], clients[role] = account(admin, role, run)
    operator = clients["operator"]
    files = [(f"p7-{run}-scan.png", document(f"E2E-{run}-A", raster=True), "image/png"),
             (f"p7-{run}-pages.pdf", document(f"E2E-{run}-B", second_page=True), "application/pdf"),
             (f"p7-{run}-lignes.pdf", table_invoice(f"E2E-{run}-C"), "application/pdf")]
    batch = submit(operator, files, supplier="Comptoir Parcours")
    assert wait_batch(operator, batch.get("batch_id") or batch.get("id"))["status"] in ("succeeded", "completed")
    others = [(f"p7-{run}-ecart.png", gap_invoice(f"E2E-{run}-D"), "image/png")]
    batch = submit(operator, others, supplier="Autre Fournisseur SA")  # différent du fournisseur imprimé
    assert wait_batch(operator, batch.get("batch_id") or batch.get("id"))["status"] in ("succeeded", "completed")
    batch = submit(operator, [(f"p7-{run}-ancien.pdf", document(f"E2E-{run}-E"), "application/pdf")],
                   supplier="Comptoir Parcours")
    assert wait_batch(operator, batch.get("batch_id") or batch.get("id"))["status"] in ("succeeded", "completed")
    by_number = {row["fields"]["invoice_number"]: row for row in invoices(operator)}
    ids = {"scan": by_number[f"E2E-{run}-A"]["document_id"], "pages": by_number[f"E2E-{run}-B"]["document_id"],
           "lines": by_number[f"E2E-{run}-C"]["document_id"], "gap": by_number[f"E2E-{run}-D"]["document_id"],
           "historical": by_number[f"E2E-{run}-E"]["document_id"]}
    Path(output).write_text(json.dumps({"base_url": config["base_url"], "accounts": accounts, "documents": ids}),
                            encoding="utf-8")
    print("documents", ids)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
