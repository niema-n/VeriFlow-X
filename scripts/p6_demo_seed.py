"""P6.9 — jeu de données cohérent et comptes de démonstration (documents FICTIFS uniquement).

Crée par l'API (jamais par la base) : quatre comptes de démonstration aux mots de passe aléatoires (écrits hors dépôt, changement obligatoire déjà effectué),
puis des documents qui alimentent chaque parcours : facture nominale (PDF natif), facture scannée (OCR Tesseract), image (OCR EasyOCR),
facture surfacturée (écart de rapprochement), facture incohérente (anomalies), bon de commande et bon de livraison (Smart Matching),
une capture vidéo redressée, une correction déjà faite, une approbation déjà faite (historique et audit non vides) et un connecteur « non configuré ».

    python scripts/p6_demo_seed.py --admin-file <json base_url/username/password> --out <demo-accounts.json> [--force]
"""

import argparse
import base64
import importlib.util
import json
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("p6_recette", ROOT / "scripts" / "p6_recette.py")
rec = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rec)

DEMO = ROOT / "demo" / "data"
ACCOUNTS = [("demo.administrateur", "admin"), ("demo.operateur", "operator"), ("demo.validateur", "validator"), ("demo.validateur2", "validator"), ("demo.auditeur", "auditor")]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--admin-file", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--fixtures", help="dossier de fixtures P4 (vidéo de bureau) ; facultatif")
    parser.add_argument("--force", action="store_true", help="réimporter même si des factures existent")
    args = parser.parse_args()
    cfg = json.loads(Path(args.admin_file).read_text(encoding="utf-8-sig"))
    boot = rec.Client(cfg["base_url"], cfg["username"], cfg["password"])
    if boot.session["must_change_password"]:  # mot de passe de bootstrap : remplacé par un mot de passe aléatoire, enregistré hors dépôt
        fresh = "Demo-Admin-" + secrets.token_urlsafe(14)
        rec.check(boot.send("POST", "/api/v1/auth/password", json={"current_password": cfg["password"], "new_password": fresh}).status_code == 200, "changement du mot de passe initial")
        cfg["password"] = fresh
        Path(args.admin_file).write_text(json.dumps(cfg), encoding="utf-8")

    # comptes : l'administrateur de la pile crée les comptes de démonstration ; chaque compte choisit son mot de passe (aléatoire)
    clients, secrets_out = {}, {}
    for username, role in ACCOUNTS:
        password = "Demo-" + secrets.token_urlsafe(16)
        provisional = "Prov-" + secrets.token_urlsafe(14)
        created = boot.send("POST", "/api/v1/users", json={"username": username, "role": role, "initial_password": provisional})
        if created.status_code == 409:
            uid = next(u["id"] for u in boot.get("/api/v1/users").json() if u["username"] == username)
            rec.check(boot.send("POST", f"/api/v1/users/{uid}/reset-password", json={"new_password": provisional}).status_code == 200, "réinitialisation")
        else:
            rec.check(created.status_code == 201, f"création {username}: {created.status_code}")
        client = rec.Client(cfg["base_url"], username, provisional)
        rec.check(client.send("POST", "/api/v1/auth/password", json={"current_password": provisional, "new_password": password}).status_code == 200, "mot de passe")
        clients[username], secrets_out[username] = client, {"role": role, "password": password}
    Path(args.out).write_text(json.dumps({"base_url": cfg["base_url"], "accounts": secrets_out}, indent=2), encoding="utf-8")
    print(f"{len(ACCOUNTS)} comptes de démonstration → {args.out} (hors dépôt)")

    op, val, val2 = clients["demo.operateur"], clients["demo.validateur"], clients["demo.validateur2"]
    if rec.invoices(op) and not args.force:
        print("Des factures existent déjà : jeu de données conservé (--force pour réimporter).")
        return 0

    def batch(name, data, mime, key):
        b = rec.submit(op, [(name, data, mime)], key=f"demo-{key}-{secrets.token_hex(3)}", supplier="Synthetix Fournitures P2")
        bid = b.get("id") or b.get("batch_id")
        rec.wait_batch(op, bid)
        return rec.by_doc(op, op.get(f"/api/v1/batches/{bid}/items").json()["items"][0]["document_id"])

    nominal = (DEMO / "facture-nominale.pdf").read_bytes()
    png = (DEMO / "facture-nominale-150dpi.png").read_bytes()
    made = {"facture nominale (PDF natif)": batch("facture-nominale.pdf", nominal, "application/pdf", "nominale")}
    made["facture scannée (OCR Tesseract)"] = batch("facture-scannee.pdf", rec.png_to_scanned_pdf(png), "application/pdf", "scan")
    made["facture image (OCR EasyOCR)"] = batch("facture-image.png", png, "image/png", "image")
    made["facture surfacturée"] = batch("facture-surfacturee.pdf", (DEMO / "facture-surfacturee.pdf").read_bytes(), "application/pdf", "surf")
    if args.fixtures:
        fixtures = Path(args.fixtures)
        if (fixtures / "facture-incoherente.pdf").exists():
            made["facture incohérente (anomalies)"] = batch("facture-incoherente.pdf", (fixtures / "facture-incoherente.pdf").read_bytes(), "application/pdf", "incoh")
        if (fixtures / "desk-1440p.mp4").exists():
            video = op.send("POST", "/api/v1/captures/video", files={"file": ("bureau.mp4", (fixtures / "desk-1440p.mp4").read_bytes(), "video/mp4")}).json()
            best = video["candidates"][0]
            png_bytes = op.send("POST", "/api/v1/captures/rectify", files={"image": ("c.jpg", base64.b64decode(best["image_jpeg_base64"]), "image/jpeg")},
                                data={"corners": json.dumps(best["corners"]), "upscale": "true"}).content
            made["capture vidéo redressée"] = batch("capture-video.png", png_bytes, "image/png", "video")

    # rapprochement : bon de commande, bon de livraison, factures PDF typées
    def upload(name, data, doc_type):
        r = op.send("POST", "/api/v1/documents/upload", files={"file": (name, data, "application/pdf")}, data={"document_type": doc_type, "supplier": "Synthetix Fournitures P2"})
        rec.check(r.status_code == 201, f"{name}: {r.status_code}")
        return r.json()["id"]
    po, bl = upload("bon-commande.pdf", (DEMO / "bon-commande.pdf").read_bytes(), "purchase_order"), upload("bon-livraison.pdf", (DEMO / "bon-livraison.pdf").read_bytes(), "delivery_note")
    typed = {"nominale": upload("facture-nominale.pdf", nominal, "invoice"), "surfacturee": upload("facture-surfacturee.pdf", (DEMO / "facture-surfacturee.pdf").read_bytes(), "invoice")}

    # historique : une correction (opérateur), une approbation (validateur), un rejet (validateur) ; le reste reste « en attente » pour la démonstration
    pending = [i for i in rec.invoices(op) if i["validation"]["status"] == "pending"]
    clean = [i for i in pending if not i["validation"].get("requires_review") and not i["anomalies"] and i["fields"].get("total_ttc")]
    if clean:
        target = clean[0]
        op.send("PATCH", f"/api/v1/invoices/{target['invoice_id']}/correct", json={"field_name": "customer_name", "new_value": "VeriFlow Essais P2 (relu)", "reason": "relecture sur la pièce d'origine"})
        val.send("POST", f"/api/v1/invoices/{target['invoice_id']}/approve", json={"decision_reason": "Contrôlé : montants et fournisseur conformes (démonstration)"})
        approved_blocked = val.send("POST", f"/api/v1/invoices/{target['invoice_id']}/approve", json={"decision_reason": "essai"}).status_code
        print("approbation de démonstration préparée :", target["invoice_id"], "(statut après relecture, séparation des tâches testée par le script)" if approved_blocked else "")
        if len(clean) > 1:
            val.send("POST", f"/api/v1/invoices/{clean[1]['invoice_id']}/reject", json={"decision_reason": "Rejet de démonstration : pièce en double"})
    boot.send("POST", "/api/v1/connectors", json={"provider": "google_drive", "name": "Drive factures (démonstration, non connecté)", "scope": {"folder_id": "dossier-demo"}, "supplier": "Synthetix Fournitures P2"})
    print("jeu de données :", ", ".join(made), f"; PO={po} BL={bl} factures typées={typed}")
    print(json.dumps({"documents": len(rec.invoices(op)), "factures_en_attente": len([i for i in rec.invoices(op) if i['validation']['status'] == 'pending'])}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
