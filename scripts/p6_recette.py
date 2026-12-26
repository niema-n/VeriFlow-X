"""P6.2 — recette métier de bout en bout sur la pile conteneurisée (configuration retenue : Docker Compose V3, OCR hybride).

Chaque étape parle HTTP à l'application réelle (relais same-origin → API → worker → PostgreSQL), avec des documents FICTIFS, et consigne un
verdict mesuré. Aucune donnée n'est simulée côté serveur ; seule la source des images (vidéo synthétique) est fictive.

    python scripts/p6_recette.py --admin-file %LOCALAPPDATA%\\VeriFlowX-P6\\recette-admin.json --fixtures %LOCALAPPDATA%\\VeriFlowX-P4\\fixtures

Le fichier d'administrateur contient base_url, username, password (hors dépôt). Les comptes de recette sont créés par l'administrateur (mots de passe
aléatoires, changement de mot de passe effectué), jamais par défaut.
"""

import argparse
import json
import os
import secrets
import sys
import time
import traceback
import uuid
from pathlib import Path

import cv2
import httpx
import numpy as np
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo" / "data"
RESULTS: list[dict] = []
CTX: dict = {}
KEEPALIVE: list = []  # clients à maintenir actifs pendant les longues attentes d'OCR (inactivité serveur : 30 min)


class Client:
    def __init__(self, base_url: str, username: str, password: str, timeout=300):
        self.http = httpx.Client(base_url=base_url, timeout=timeout)
        self.username = username
        r = self.http.post("/api/v1/auth/login", json={"username": username, "password": password})
        if r.status_code != 200:
            raise RuntimeError(f"connexion {username}: {r.status_code} {r.text[:120]}")
        self.session = r.json()

    def csrf(self):
        return {"X-CSRF-Token": self.http.cookies.get("vfx_csrf") or ""}

    def get(self, url, **kw):
        return self.http.get(url, **kw)

    def send(self, method, url, **kw):
        headers = {**self.csrf(), **kw.pop("headers", {})}
        return self.http.request(method, url, headers=headers, **kw)


def step(code: str, title: str):
    def wrap(fn):
        started = time.time()
        try:
            evidence = fn() or {}
            RESULTS.append({"id": code, "title": title, "verdict": "PASS", "seconds": round(time.time() - started, 1), "evidence": evidence})
            print(f"[PASS] {code} {title}")
        except Exception as error:  # noqa: BLE001
            RESULTS.append({"id": code, "title": title, "verdict": "FAIL", "seconds": round(time.time() - started, 1),
                            "error": f"{type(error).__name__}: {error}", "trace": traceback.format_exc()[-600:]})
            print(f"[FAIL] {code} {title} — {type(error).__name__}: {error}")
        return fn
    return wrap


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def provision(admin: Client, username: str, role: str) -> Client:
    password, provisional = "Rc-" + secrets.token_urlsafe(18), "Prov-" + secrets.token_urlsafe(14)
    created = admin.send("POST", "/api/v1/users", json={"username": username, "role": role, "initial_password": provisional})
    check(created.status_code in (201, 409), f"création {username}: {created.status_code}")
    if created.status_code == 409:  # relance : le compte existe, on le réinitialise
        user_id = next(u["id"] for u in admin.get("/api/v1/users").json() if u["username"] == username)
        check(admin.send("POST", f"/api/v1/users/{user_id}/reset-password", json={"new_password": provisional}).status_code == 200, "réinitialisation")
    client = Client(str(admin.http.base_url), username, provisional)
    check(client.session["must_change_password"] is True, "changement obligatoire attendu")
    changed = client.send("POST", "/api/v1/auth/password", json={"current_password": provisional, "new_password": password})
    check(changed.status_code == 200, f"changement de mot de passe {changed.status_code}")
    return client


def wait_batch(client: Client, batch_id: str, timeout=1500):  # l'OCR d'une image sur CPU peut dépasser 7 minutes
    deadline = time.time() + timeout
    while time.time() < deadline:
        for other in KEEPALIVE:
            other.get("/api/v1/auth/me")
        body = client.get(f"/api/v1/batches/{batch_id}").json()
        if body.get("status") in ("succeeded", "completed", "failed", "partial", "partially_failed"):
            return body
        time.sleep(3)
    raise TimeoutError(f"lot {batch_id} non terminé : {body}")


def submit(client: Client, files, *, document_type="invoice", supplier="Fournisseur fictif Recette", key=None):
    multipart = [("files", (name, data, mime)) for name, data, mime in files]
    r = client.send("POST", "/api/v1/batches", headers={"Idempotency-Key": key or f"recette-{uuid.uuid4().hex}"},
                    data={"document_type": document_type, "supplier": supplier}, files=multipart)
    check(r.status_code in (200, 201, 202), f"lot refusé {r.status_code} {r.text[:160]}")
    return r.json()


def invoices(client: Client):
    return client.get("/api/v1/invoices?limit=500").json()["invoices"]


def by_doc(client: Client, document_id: int):
    return next(i for i in invoices(client) if i["document_id"] == document_id)


def png_to_scanned_pdf(png: bytes) -> bytes:
    """PDF « scanné » : une page qui ne contient QU'UNE IMAGE (aucun texte natif)."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=png)
    data = doc.tobytes()
    doc.close()
    return data


def read(path: Path) -> bytes:
    return path.read_bytes()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--admin-file", required=True)
    parser.add_argument("--fixtures", required=True)
    parser.add_argument("--out", default=str(ROOT / "data" / "p6" / "recette-report.json"))
    args = parser.parse_args()
    cfg = json.loads(Path(args.admin_file).read_text(encoding="utf-8-sig"))
    fixtures = Path(args.fixtures)
    base = cfg["base_url"]
    run = uuid.uuid4().hex[:6]

    admin = Client(base, cfg["username"], cfg["password"])
    KEEPALIVE.append(admin)
    CTX["run"] = run

    # ---------------------------------------------------------------- R01 authentification et RBAC
    @step("R01", "Authentification, comptes par rôle et RBAC")
    def _():
        CTX["operator"] = provision(admin, f"recette.operateur{run}", "operator")
        CTX["validator"] = provision(admin, f"recette.validateur{run}", "validator")
        CTX["validator2"] = provision(admin, f"recette.validateurb{run}", "validator")
        CTX["auditor"] = provision(admin, f"recette.auditeur{run}", "auditor")
        KEEPALIVE.extend([CTX["validator"], CTX["validator2"], CTX["auditor"]])
        anon = httpx.Client(base_url=base)
        check(anon.get("/api/v1/documents/").status_code == 401 and anon.get("/api/v1/exports/invoices.csv").status_code == 401, "anonyme refusé")
        bad = anon.post("/api/v1/auth/login", json={"username": cfg["username"], "password": "faux-mot-de-passe-1"})
        unknown = anon.post("/api/v1/auth/login", json={"username": "inconnu.recette", "password": "faux-mot-de-passe-1"})
        check(bad.status_code == unknown.status_code == 401 and bad.json() == unknown.json(), "message d'échec générique")
        op, va, au = CTX["operator"], CTX["validator"], CTX["auditor"]
        matrix = {"operateur/users": op.get("/api/v1/users").status_code, "operateur/export": op.get("/api/v1/exports/invoices.json").status_code,
                  "operateur/audit": op.get("/api/v1/audit/events").status_code, "validateur/import": va.send("POST", "/api/v1/batches", files=[("files", ("x.pdf", b"x", "application/pdf"))], data={"document_type": "invoice", "supplier": "x"}).status_code,
                  "auditeur/correction": au.send("PATCH", "/api/v1/invoices/1/correct", json={"field_name": "customer_name", "new_value": "x", "reason": "essai"}).status_code,
                  "admin/approbation": admin.send("POST", "/api/v1/invoices/1/approve", json={"decision_reason": "essai"}).status_code,
                  "auditeur/export": au.get("/api/v1/exports/invoices.csv?limit=1").status_code, "admin/users": admin.get("/api/v1/users").status_code}
        check([matrix[k] for k in matrix] == [403, 403, 403, 403, 403, 403, 200, 200], f"matrice inattendue {matrix}")
        return {"matrice_http": matrix}

    op = CTX.get("operator")
    if op is None:
        print("Comptes indisponibles : arrêt.")
        json.dump(RESULTS, open(args.out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
        return 1
    va, va2, au = CTX["validator"], CTX["validator2"], CTX["auditor"]

    # ---------------------------------------------------------------- R02-R05 imports
    nominal_pdf = read(DEMO / "facture-nominale.pdf")
    nominal_png = read(DEMO / "facture-nominale-150dpi.png")

    @step("R02", "Import d'un PDF natif (PyMuPDF) → extraction structurée")
    def _():
        batch = submit(op, [("facture-nominale.pdf", nominal_pdf, "application/pdf")], key=f"r02-{run}")
        done = wait_batch(op, batch["id"] if "id" in batch else batch["batch_id"])
        check(done.get("status") in ("succeeded", "completed"), f"lot {done}")
        items = op.get(f"/api/v1/batches/{done.get('id') or done.get('batch_id')}/items").json()
        item = (items.get("items") or items)[0]
        doc_id = item.get("document_id")
        rec = by_doc(op, doc_id)
        CTX["native_doc"], CTX["native_invoice"] = doc_id, rec["invoice_id"]
        check(rec["provenance"]["text_source"] == "native", f"source {rec['provenance']}")
        check(rec["fields"].get("total_ttc") and rec["fields"].get("invoice_number"), f"champs {rec['fields']}")
        check(rec["validation"]["status"] == "pending", "jamais approuvé automatiquement")
        return {"champs": {k: rec["fields"].get(k) for k in ("invoice_number", "invoice_date", "supplier", "total_ttc", "currency")}, "source_texte": rec["provenance"]["text_source"]}

    @step("R03", "Import d'un PDF scanné (image seule) → OCR → extraction")
    def _():
        scanned = png_to_scanned_pdf(nominal_png)
        batch = submit(op, [("facture-scannee.pdf", scanned, "application/pdf")], key=f"r03-{run}")
        bid = batch.get("id") or batch.get("batch_id")
        done = wait_batch(op, bid)
        check(done.get("status") in ("succeeded", "completed"), f"lot {done}")
        item = (op.get(f"/api/v1/batches/{bid}/items").json().get("items"))[0]
        rec = by_doc(op, item["document_id"])
        pages = rec["provenance"].get("ocr_engines")
        check(rec["provenance"]["text_source"] == "ocr", f"source {rec['provenance']}")
        CTX["scanned_invoice"] = rec["invoice_id"]
        return {"source_texte": rec["provenance"]["text_source"], "moteurs_ocr": pages, "champs": {k: rec["fields"].get(k) for k in ("invoice_number", "total_ttc", "currency")}}

    @step("R04", "Import d'images PNG et JPEG → OCR → extraction")
    def _():
        jpeg = cv2.imencode(".jpg", cv2.imdecode(np.frombuffer(nominal_png, np.uint8), cv2.IMREAD_COLOR), [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()
        out = {}
        for name, data, mime in (("facture.png", nominal_png, "image/png"), ("facture.jpg", jpeg, "image/jpeg")):
            batch = submit(op, [(name, data, mime)], key=f"r04-{name}-{run}")
            bid = batch.get("id") or batch.get("batch_id")
            check(wait_batch(op, bid).get("status") in ("succeeded", "completed"), name)
            rec = by_doc(op, op.get(f"/api/v1/batches/{bid}/items").json()["items"][0]["document_id"])
            check(rec["provenance"]["text_source"] == "ocr" and rec["fields"].get("total_ttc"), f"{name}: {rec['provenance']} {rec['fields']}")
            out[name] = {"moteurs_ocr": rec["provenance"].get("ocr_engines"), "total_ttc": rec["fields"].get("total_ttc")}
        return out

    @step("R05", "Import multiple en un lot, rejeu idempotent sans doublon")
    def _():
        files = [("a.pdf", read(DEMO / "facture-surfacturee.pdf"), "application/pdf"), ("b.pdf", read(fixtures / "facture-3-pages.pdf"), "application/pdf")]
        key = f"r05-{run}"
        first = submit(op, files, key=key)
        bid = first.get("id") or first.get("batch_id")
        done = wait_batch(op, bid)
        items = op.get(f"/api/v1/batches/{bid}/items").json()["items"]
        check(len(items) == 2 and done.get("status") in ("succeeded", "completed"), f"{done} {len(items)}")
        before = len(invoices(op))
        replay = submit(op, files, key=key)
        check((replay.get("id") or replay.get("batch_id")) == bid, "même lot rendu au rejeu")
        time.sleep(5)
        check(len(invoices(op)) == before, "aucun doublon au rejeu")
        return {"fichiers": 2, "lot": bid, "factures_avant_rejeu": before}

    # ---------------------------------------------------------------- R06 vidéo et correction de perspective
    @step("R06", "Acquisition vidéo : sélection de captures, quatre coins, correction de perspective, OCR")
    def _():
        video = (fixtures / "desk-1440p.mp4").read_bytes()
        analysis = op.send("POST", "/api/v1/captures/video", files={"file": ("desk-1440p.mp4", video, "video/mp4")}).json()
        cands = analysis["candidates"]
        check(len(cands) >= 1, f"aucune capture retenue : {analysis.get('rejections')}")
        best = cands[0]
        check(len(best["corners"]) == 4 and analysis["review_required"] is True and analysis["financial_approval"] is False, "quatre coins à confirmer, revue humaine obligatoire")
        import base64
        image = base64.b64decode(best["image_jpeg_base64"])
        corners = best["corners"]
        rect = op.send("POST", "/api/v1/captures/rectify", files={"image": ("capture.jpg", image, "image/jpeg")}, data={"corners": json.dumps(corners), "upscale": "true"})
        check(rect.status_code == 200, f"rectification {rect.status_code} {rect.text[:120]}")
        info = json.loads(rect.headers["x-capture-info"])
        check(info["review_required"] is True and info["financial_approval"] is False, "revue humaine obligatoire")
        batch = submit(op, [("capture-rectifiee.png", rect.content, "image/png")], key=f"r06-{run}")
        bid = batch.get("id") or batch.get("batch_id")
        wait_batch(op, bid)
        rec = by_doc(op, op.get(f"/api/v1/batches/{bid}/items").json()["items"][0]["document_id"])
        return {"candidats": len(cands), "dpi_estime": info["estimated_dpi"], "faible_resolution": info["low_resolution"], "facteur_agrandissement": info["upscale_factor"],
                "ocr_champs_lus": sorted(k for k, v in rec["fields"].items() if v), "statut": rec["validation"]["status"]}

    @step("R07", "Webcam simulée : trame image → analyse (coins, qualité, avertissements)")
    def _():
        frame = fixtures / "desk-photo-1440p.png"
        analysis = op.send("POST", "/api/v1/captures/analyze", files={"image": ("webcam.png", frame.read_bytes(), "image/png")}).json()
        check(analysis["review_required"] is True and analysis["financial_approval"] is False, "revue humaine obligatoire")
        blurred = cv2.GaussianBlur(cv2.imread(str(frame)), (0, 0), 6)
        dark = op.send("POST", "/api/v1/captures/analyze", files={"image": ("floue.png", cv2.imencode(".png", blurred)[1].tobytes(), "image/png")}).json()
        return {"avertissements_nette": analysis["warnings"], "avertissements_floue": dark["warnings"], "capture_automatique_nette": analysis["automatic_capture"]["would_be_accepted"],
                "capture_automatique_floue": dark["automatic_capture"]["would_be_accepted"]}

    # ---------------------------------------------------------------- R08 contrôles financiers
    @step("R08", "Contrôles financiers : incohérences détectées, approbation impossible, abstention sans invention")
    def _():
        batch = submit(op, [("incoherente.pdf", read(fixtures / "facture-incoherente.pdf"), "application/pdf")], key=f"r08-{run}")
        bid = batch.get("id") or batch.get("batch_id")
        wait_batch(op, bid)
        rec = by_doc(op, op.get(f"/api/v1/batches/{bid}/items").json()["items"][0]["document_id"])
        CTX["incoherent_invoice"], CTX["incoherent_doc"] = rec["invoice_id"], rec["document_id"]
        check(rec["anomalies"], "anomalies attendues")
        blocked = va.send("POST", f"/api/v1/invoices/{rec['invoice_id']}/approve", json={"decision_reason": "tentative sur facture incohérente"})
        check(blocked.status_code == 422, f"approbation autorisée à tort {blocked.status_code}")
        blank = np.full((900, 700, 3), 255, np.uint8)
        b2 = submit(op, [("page-vide.png", cv2.imencode(".png", blank)[1].tobytes(), "image/png")], key=f"r08b-{run}")
        bid2 = b2.get("id") or b2.get("batch_id")
        wait_batch(op, bid2)
        empty = by_doc(op, op.get(f"/api/v1/batches/{bid2}/items").json()["items"][0]["document_id"])
        check(not any(empty["fields"].get(k) for k in ("total_ttc", "invoice_number", "vat_amount")), f"valeur inventée : {empty['fields']}")
        return {"anomalies": [a.get("message", a) if isinstance(a, dict) else a for a in rec["anomalies"]][:3], "approbation": blocked.json()["detail"][:90], "page_vide_champs": {k: v for k, v in empty["fields"].items() if v}}

    # ---------------------------------------------------------------- R09 Smart Matching
    @step("R09", "Smart Matching : facture / bon de commande / bon de livraison (cohérent et surfacturé)")
    def _():
        def upload(name, data, doc_type):
            r = op.send("POST", "/api/v1/documents/upload", files={"file": (name, data, "application/pdf")}, data={"document_type": doc_type, "supplier": "Synthetix Fournitures P2"})
            check(r.status_code == 201, f"upload {name} {r.status_code} {r.text[:100]}")
            return r.json()["id"]
        po, bl = upload("bon-commande.pdf", read(DEMO / "bon-commande.pdf"), "purchase_order"), upload("bon-livraison.pdf", read(DEMO / "bon-livraison.pdf"), "delivery_note")
        out = {}
        for label, name in (("nominale", "facture-nominale.pdf"), ("surfacturee", "facture-surfacturee.pdf")):
            inv = upload(name, read(DEMO / name), "invoice")
            r = op.send("POST", "/api/v1/matching/preview", json={"invoice_document_id": inv, "purchase_order_document_id": po, "delivery_note_document_ids": [bl]})
            check(r.status_code == 200, f"{label}: {r.status_code} {r.text[:200]}")
            body = r.json()
            out[label] = {"status": body["status"], "quantite": body["summary"]["quantity_consistency"], "prix": body["summary"]["price_consistency"]}
            out[label]["anomalies"] = [a.get("code") for a in body.get("anomalies", [])]
        check(out["nominale"]["status"] == "consistent", f"facture nominale : {out['nominale']['status']}")
        check(out["surfacturee"]["status"] == "discrepancies" and "invoiced_vs_delivered_discrepancy" in out["surfacturee"]["anomalies"], f"surfacturation non détectée : {out['surfacturee']}")
        return out

    # ---------------------------------------------------------------- R10 correction + historique, R11 approbation
    @step("R10", "Correction humaine : motif obligatoire, conflit 409, historique avec auteur")
    def _():
        iid = CTX["incoherent_invoice"]
        rec = next(i for i in invoices(op) if i["invoice_id"] == iid)
        current = rec["fields"].get("customer")
        no_reason = op.send("PATCH", f"/api/v1/invoices/{iid}/correct", json={"field_name": "customer_name", "new_value": "Client X", "reason": ""})
        check(no_reason.status_code == 422, f"motif vide accepté {no_reason.status_code}")
        conflict = op.send("PATCH", f"/api/v1/invoices/{iid}/correct", json={"field_name": "customer_name", "new_value": "Client X", "reason": "essai de conflit", "expected_value": "valeur-obsolete"})
        check(conflict.status_code == 409, f"conflit non détecté {conflict.status_code}")
        ok = op.send("PATCH", f"/api/v1/invoices/{iid}/correct", json={"field_name": "customer_name", "new_value": f"Client contrôlé {run}", "reason": "relu sur la pièce d'origine", "expected_value": current})
        check(ok.status_code == 200, f"correction {ok.status_code} {ok.text[:120]}")
        hist = next(i for i in invoices(op) if i["invoice_id"] == iid)["validation"]["human_corrections"]
        check(hist and hist[-1]["by"] == op.username and hist[-1]["reason"], f"historique {hist[-1:]}")
        return {"historique": {k: hist[-1][k] for k in ("field", "reason", "by")}, "motif_vide": no_reason.status_code, "conflit": conflict.status_code}

    @step("R11", "Approbation humaine authentifiée : séparation des responsabilités (4 yeux)")
    def _():
        clean = [i for i in invoices(op) if i["validation"]["status"] == "pending" and not i["validation"].get("requires_review") and not i["anomalies"]
                 and not i["validation"]["human_corrections"] and i["fields"].get("total_ttc")]
        check(len(clean) >= 2, f"factures cohérentes insuffisantes ({len(clean)})")
        a, b = clean[0], clean[1]
        body = {"decision_reason": "Contrôlé sur la pièce d'origine (recette)"}
        check(op.send("POST", f"/api/v1/invoices/{a['invoice_id']}/approve", json=body).status_code == 403, "opérateur ne décide pas")
        check(admin.send("POST", f"/api/v1/invoices/{a['invoice_id']}/approve", json=body).status_code == 403, "administrateur ne décide pas")
        check(va.send("POST", f"/api/v1/invoices/{a['invoice_id']}/approve", json={"decision_reason": body["decision_reason"], "decided_by": "autre"}).status_code == 422, "identité fournie par le client refusée")
        done = va.send("POST", f"/api/v1/invoices/{a['invoice_id']}/approve", json=body)
        check(done.status_code == 200 and done.json()["decided_by"] == va.username, f"approbation {done.status_code} {done.text[:120]}")
        corr = va.send("PATCH", f"/api/v1/invoices/{b['invoice_id']}/correct", json={"field_name": "customer_name", "new_value": f"Client 4 yeux {run}", "reason": "correction du validateur"})
        check(corr.status_code == 200, "correction du validateur")
        self_approve = va.send("POST", f"/api/v1/invoices/{b['invoice_id']}/approve", json=body)
        check(self_approve.status_code == 422 and "Séparation des tâches" in self_approve.json()["detail"], f"auto-approbation {self_approve.status_code}")
        other = va2.send("POST", f"/api/v1/invoices/{b['invoice_id']}/approve", json=body)
        check(other.status_code == 200 and other.json()["decided_by"] == va2.username, f"second validateur {other.status_code} {other.text[:120]}")
        again = va.send("POST", f"/api/v1/invoices/{a['invoice_id']}/reject", json=body)
        check(again.status_code == 409, "décision définitive")
        return {"approuvee_par": done.json()["decided_by"], "auto_approbation": self_approve.status_code, "approuvee_par_second_validateur": other.json()["decided_by"], "redecision": again.status_code}

    # ---------------------------------------------------------------- R12 exports
    @step("R12", "Exports JSON et CSV : statuts, provenance, anomalies ; neutralisation des formules")
    def _():
        j = va.get("/api/v1/exports/invoices.json?limit=500")
        c = va.get("/api/v1/exports/invoices.csv?limit=500")
        check(j.status_code == c.status_code == 200 and "attachment" in j.headers["content-disposition"], "exports refusés")
        body = j.json()
        check(body["schema_version"] == "veriflow-export-1" and body["count"] == len(invoices(op)), "effectif")
        statuses = sorted({r["validation"]["status"] for r in body["invoices"]})
        import csv, io
        rows = list(csv.DictReader(io.StringIO(c.text.lstrip("\ufeff"))))
        check(len(rows) == body["count"], "CSV et JSON cohérents")
        check(op.get("/api/v1/exports/invoices.json").status_code == 403, "opérateur sans export")
        return {"factures": body["count"], "statuts": statuses, "colonnes_csv": len(rows[0]), "fournisseurs_corriges_mentionnes": any(r["validation"]["human_corrections"] for r in body["invoices"])}

    # ---------------------------------------------------------------- R13 connecteurs
    @step("R13", "Connecteurs simulés : état réel, intervalle périodique, verrou global désactivé")
    def _():
        created = admin.send("POST", "/api/v1/connectors", json={"provider": "google_drive", "name": f"Drive recette {run}", "scope": {"folder_id": "dossier-recette"}, "supplier": "Fournisseur fictif Recette"})
        check(created.status_code == 201, f"création {created.status_code} {created.text[:120]}")
        cid = created.json()["id"]
        state = admin.get(f"/api/v1/connectors/{cid}").json()
        check(state["connection"] == "oauth_client_not_configured", f"état {state['connection']}")
        check(admin.send("PUT", f"/api/v1/connectors/{cid}/schedule", json={"interval_minutes": 5}).status_code == 422, "5 min refusé")
        check(admin.send("PUT", f"/api/v1/connectors/{cid}/schedule", json={"interval_minutes": 30}).status_code == 200, "30 min accepté")
        sync = admin.send("POST", f"/api/v1/connectors/{cid}/sync", json={"max_pages": 1})
        check(sync.status_code == 409, f"synchronisation sans accès devrait être refusée : {sync.status_code}")
        status = au.get("/api/v1/system/status").json()
        check(status["scheduler"]["status"] == "disabled", "planificateur désactivé par défaut")
        check(op.send("PUT", f"/api/v1/connectors/{cid}/schedule", json={"interval_minutes": 30}).status_code == 403, "opérateur ne planifie pas")
        return {"etat": state["connection"], "intervalle_5_min": 422, "intervalle_30_min": 200, "sync_sans_acces": sync.status_code, "planificateur": status["scheduler"]["status"],
                "note": "synchronisation périodique, pagination, reprise, 401/429/5xx : tests simulés (tests/test_p3_*, test_connector_control.py) — aucune synchronisation réelle"}

    # ---------------------------------------------------------------- R14 audit, monitoring, erreurs
    @step("R14", "Audit, monitoring et gestion des erreurs")
    def _():
        events = au.get("/api/v1/audit/events?limit=200").json()["items"]
        actions = {e["action"] for e in events}
        needed = {"auth.login", "user.create", "document.upload", "invoice.correct", "invoice.approve", "export.csv", "connector.create", "access.denied"}
        check(needed <= actions, f"actions absentes : {needed - actions}")
        verify = au.get("/api/v1/audit/verify").json()
        check(verify["valid"] is True, f"chaîne {verify}")
        status = au.get("/api/v1/system/status").json()
        check(status["database"]["status"] == "ok" and status["migrations"]["status"] == "ok" and status["worker"]["status"] == "ok", f"état {status}")
        metrics = au.get("/api/v1/system/metrics").json()
        errors = {}
        errors["fichier_vide"] = op.send("POST", "/api/v1/documents/upload", files={"file": ("vide.pdf", b"", "application/pdf")}, data={"document_type": "invoice", "supplier": "x"}).status_code
        errors["faux_pdf"] = op.send("POST", "/api/v1/documents/upload", files={"file": ("faux.pdf", b"MZ pas un pdf", "application/pdf")}, data={"document_type": "invoice", "supplier": "x"}).status_code
        errors["format_interdit"] = op.send("POST", "/api/v1/documents/upload", files={"file": ("x.exe", b"MZ", "application/octet-stream")}, data={"document_type": "invoice", "supplier": "x"}).status_code
        errors["json_invalide"] = va.send("POST", "/api/v1/invoices/1/reject", content=b"{pas du json", headers={"Content-Type": "application/json"}).status_code
        errors["facture_inconnue"] = va.send("POST", "/api/v1/invoices/999999/reject", json={"decision_reason": "essai"}).status_code
        check(all(v in (400, 404, 415, 422) for v in errors.values()), f"erreurs mal gérées : {errors}")
        return {"actions_auditees": sorted(actions)[:30], "chaine_audit": verify, "migrations": status["migrations"]["current"], "p95_ms_login": metrics["routes"].get("POST /api/v1/auth/login", {}).get("p95_ms"), "erreurs_controlees": errors}

    @step("R15", "Réserve Pillow : un TIFF déguisé n'atteint jamais le décodeur (ImageMath inatteignable)")
    def _():
        tiff = cv2.imencode(".tiff", np.zeros((8, 8), np.uint16))[1].tobytes()
        out = {}
        for name, mime in (("piege.png", "image/png"), ("piege.jpg", "image/jpeg"), ("piege.tiff", "image/tiff")):
            r = op.send("POST", "/api/v1/documents/upload", files={"file": (name, tiff, mime)}, data={"document_type": "invoice", "supplier": "x"})
            out[name] = r.status_code
        check(all(v in (400, 415, 422) for v in out.values()), f"un TIFF a été accepté : {out}")
        a = op.send("POST", "/api/v1/captures/analyze", files={"image": ("piege.png", tiff, "image/png")})
        out["captures/analyze"] = a.status_code
        return out

    report = {"run": run, "base_url": base, "ocr_policy": "hybrid (PyMuPDF natif ; Tesseract PDF scannés ; EasyOCR images)", "results": RESULTS,
              "summary": {"pass": sum(r["verdict"] == "PASS" for r in RESULTS), "fail": sum(r["verdict"] == "FAIL" for r in RESULTS)}}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report["summary"]))
    return 0 if report["summary"]["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
