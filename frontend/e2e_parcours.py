"""D1 : parcours complet dans un vrai navigateur (Edge ou Chrome sans interface, protocole DevTools).

Pilote l'interface comme un utilisateur : import par le formulaire, ouverture des documents, analyse, enregistrement
des lignes, rapprochement nominal puis surfacturé, erreurs. Collecte les erreurs JavaScript et les violations CSP,
et enregistre des captures d'écran. Ne parle qu'à l'interface locale (même origine) ; aucune base n'est touchée
directement. À lancer sur une base contenant uniquement des documents synthétiques.

Usage : python -B frontend/e2e_parcours.py --url http://127.0.0.1:8080 --pdf <dossier des PDF synthétiques>
        [--raster <dossier du PNG synthétique>]
        --sortie <dossier des captures>
PDF attendus : facture-nominale.pdf, facture-surfacturee.pdf, bon-commande.pdf, bon-livraison.pdf
(générés par l'outil P2 p2_generer_pdf.py).
"""
import argparse
import asyncio
import base64
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

import websockets

BROWSERS = [Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
            Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
            Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")]


class Browser:
    def __init__(self, ws):
        self.ws, self.next_id, self.pending, self.events = ws, 0, {}, []

    async def listen(self):
        async for raw in self.ws:
            message = json.loads(raw)
            if "id" in message and message["id"] in self.pending:
                self.pending.pop(message["id"]).set_result(message)
            elif "method" in message:
                self.events.append(message)

    async def send(self, method, **params):
        self.next_id += 1
        future = asyncio.get_running_loop().create_future()
        self.pending[self.next_id] = future
        await self.ws.send(json.dumps({"id": self.next_id, "method": method, "params": params}))
        message = await asyncio.wait_for(future, 60)
        if "error" in message:
            raise RuntimeError(f"{method}: {message['error']}")
        return message.get("result", {})

    async def js(self, expression):
        result = await self.send("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in result:
            raise RuntimeError(f"JS : {result['exceptionDetails'].get('text')} — {expression[:80]}")
        return result["result"].get("value")

    async def wait(self, condition, label, timeout=90):
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            if await self.js(f"Boolean({condition})"):
                return
            await asyncio.sleep(0.25)
        text = await self.js("document.querySelector('main').innerText.slice(0, 1500)")
        raise AssertionError(f"Délai dépassé : {label}\n--- page ---\n{text}")

    async def wait_text(self, needle, timeout=90):
        await self.wait(f"document.querySelector('main').innerText.includes({json.dumps(needle)})", needle, timeout)

    async def go(self, base, fragment):
        await self.js(f"location.href = {json.dumps(base + '/' + fragment)}")
        await asyncio.sleep(0.3)

    async def click_button(self, label):
        found = await self.js(f"""(() => {{
            const b = [...document.querySelectorAll('main button, main a.button')]
              .find(e => e.textContent.trim() === {json.dumps(label)} && !e.disabled);
            if (b) b.click(); return Boolean(b); }})()""")
        assert found, f"Bouton absent ou désactivé : {label}"

    async def shot(self, folder, name):
        metrics = await self.send("Page.getLayoutMetrics")
        size = metrics["cssContentSize"]
        data = await self.send("Page.captureScreenshot", format="png", captureBeyondViewport=True,
                               clip={"x": 0, "y": 0, "width": size["width"], "height": min(size["height"], 6000),
                                     "scale": 1})
        (folder / f"{name}.png").write_bytes(base64.b64decode(data["data"]))


async def upload(b, base, pdf, files, kind, supplier):
    await b.go(base, "#/import")
    await b.wait("document.querySelector('#fichiers')", "formulaire d'import")
    await b.js(f"document.querySelector('input[name=type][value={kind}]').click()")
    await b.js(f"(() => {{ const i = document.querySelector('#fournisseur'); i.value = {json.dumps(supplier)}; }})()")
    document = await b.send("DOM.getDocument", depth=-1)
    node = await b.send("DOM.querySelector", nodeId=document["root"]["nodeId"], selector="#fichiers")
    await b.send("DOM.setFileInputFiles", nodeId=node["nodeId"], files=[str(pdf / f) for f in files])
    count = "[...document.querySelectorAll('main tbody tr')].filter(r => r.innerText.includes('Importé')).length"
    before = await b.js(count)  # lignes déjà affichées par un import précédent : ne pas les compter
    await b.click_button("Importer")
    await b.wait(f"{count} >= {before + len(files)}", f"import de {files}")


async def journey(b, base, pdf, out, raster=None):
    results = []

    def ok(step):
        results.append(step)
        print("  OK", step, flush=True)

    await b.go(base, "#/tableau")
    await b.wait("document.querySelector('#env-status .dot.ok')", "API disponible")
    await b.wait("document.querySelector('main .panel, main .alert')", "tableau de bord")
    await b.shot(out, "01-tableau-initial")
    ok("tableau de bord chargé, API disponible")

    await upload(b, base, pdf, ["facture-nominale.pdf", "facture-surfacturee.pdf"], "invoice", "Synthetix Fournitures")
    await b.shot(out, "02-import-factures")
    await upload(b, base, pdf, ["bon-commande.pdf"], "purchase_order", "Synthetix Fournitures")
    await upload(b, base, pdf, ["bon-livraison.pdf"], "delivery_note", "Synthetix Fournitures")
    ok("import par le formulaire : 2 factures, 1 bon de commande, 1 bon de livraison")

    docs = await b.js("fetch('/api/v1/documents/').then(r => r.json())")
    latest = {}
    for d in sorted(docs, key=lambda d: d["id"]):
        latest.setdefault(d["document_type"], []).append(d["id"])
    nominal, over = latest["invoice"][-2], latest["invoice"][-1]
    po, dn = latest["purchase_order"][-1], latest["delivery_note"][-1]

    await b.go(base, "#/tableau")
    await b.wait_text("État des factures à jour")
    await b.shot(out, "03-tableau-apres-import")
    ok("tableau de bord : documents listés, factures « Non analysée »")

    for doc, label in ((nominal, "nominale"), (over, "surfacturee")):
        await b.go(base, f"#/documents/{doc}")
        await b.wait_text("Extraction complète")
        await b.wait_text("Aucune analyse enregistrée")
        disabled = await b.js("[...document.querySelectorAll('main button')].find(e => e.textContent.trim() === "
                              "'Enregistrer les lignes extraites')?.disabled")
        assert disabled is True, "L'enregistrement des lignes doit être impossible avant l'analyse"
        await b.click_button("Analyser et enregistrer les champs")
        await b.wait_text("Facture enregistrée")
        await b.wait("[...document.querySelectorAll('main button')].some(e => e.textContent.trim() === "
                     "'Enregistrer les lignes extraites' && !e.disabled)", "bouton d'enregistrement actif")
        await b.click_button("Enregistrer les lignes extraites")
        await b.wait_text("2 ligne(s) enregistrée(s)")
        await b.wait_text("Décision financière : en attente")
        await b.js("document.querySelectorAll('main details').forEach(d => d.open = true)")
        await b.shot(out, f"04-facture-{label}")
        ok(f"facture {label} (n°{doc}) : extraction, analyse enregistrée, 2 lignes enregistrées, décision en attente")

    # Correction humaine : relais PATCH .../correct, la facture reste « en attente » (jamais d'approbation).
    await b.go(base, f"#/documents/{nominal}")
    await b.wait_text("Facture enregistrée")
    await b.js("document.querySelector('#corr-field').value = 'supplier_name'; "
               "document.querySelector('#corr-field').dispatchEvent(new Event('change'))")
    await b.js("document.querySelector('#corr-value').value = 'Synthetix Corrige SA'")
    await b.js("document.querySelector('#corr-reason').value = 'relu sur le document original'")
    await b.js("document.querySelector('#correction-form').requestSubmit()")
    await b.wait_text("Synthetix Corrige SA")
    await b.wait_text("Décision financière : en attente")
    await b.js("document.querySelectorAll('main details').forEach(d => d.open = true)")
    await b.shot(out, "04b-correction-humaine")
    status = await b.js("fetch('/api/v1/invoices/1/approve', {method: 'POST'}).then(r => r.status)")
    assert status == 404, "Aucune route d'approbation ne doit être relayée"
    ok("correction humaine : fournisseur corrigé, décision toujours en attente, approbation non relayée")

    if raster:
        await upload(b, base, raster, [f for f in ("facture-nominale-150dpi.png",)], "invoice", "Synthetix Fournitures")
        docs = await b.js("fetch('/api/v1/documents/').then(r => r.json())")
        image = max(d["id"] for d in docs if d["filename"].endswith(".png"))
        await b.go(base, f"#/documents/{image}")
        await b.wait_text("Lecture par OCR", 120)
        await b.wait_text("Lignes non extraites pour ce format", 120)
        await b.click_button("Analyser et enregistrer les champs")
        await b.wait_text("Revue humaine requise", 120)
        await b.wait_text("Non lu (abstention)", 5)
        await b.shot(out, "04c-image-ocr-abstentions")
        ok("image PNG : OCR, abstentions explicites, lignes non devinées, revue humaine demandée")

    await b.go(base, f"#/documents/{po}")
    await b.wait_text("BC-2026-0142")
    await b.wait_text("Extraction complète")
    await b.shot(out, "05-bon-commande")
    await b.go(base, f"#/documents/{dn}")
    await b.wait_text("BL-2026-0077")
    await b.shot(out, "06-bon-livraison")
    ok("bons de commande et de livraison : extraction structurée avec sources")

    await b.go(base, f"#/rapprochement?facture={nominal}&bc={po}&bl={dn}")
    await b.wait_text("Cohérent — aucun écart détecté")
    for needle in ("Non accordée (financial_approval = false)", "Aucune (automatic_decision = null)",
                   "Lignes enregistrées (A2)", "Identique à l'extraction actuelle", "Correspondance confirmée"):
        await b.wait_text(needle, 5)
    await b.js("document.querySelectorAll('main details').forEach(d => d.open = true)")
    await b.shot(out, "07-rapprochement-coherent")
    ok("rapprochement nominal : cohérent, lignes A2, approbation non accordée")

    await b.go(base, f"#/rapprochement?facture={over}&bc={po}&bl={dn}")
    await b.wait_text("Écarts démontrés")
    for needle in ("Quantité facturée supérieure à la quantité livrée.", "Écart démontré",
                   "Non accordée (financial_approval = false)"):
        await b.wait_text(needle, 5)
    await b.js("document.querySelectorAll('main details').forEach(d => d.open = true)")
    await b.shot(out, "08-rapprochement-ecart")
    ok("rapprochement surfacturé : écart démontré et expliqué, jamais approuvé")

    text = await b.js("document.querySelector('main').innerText")
    assert "approuvée" not in text.lower() and "approved" not in text.lower(), "Un rapprochement ne doit jamais afficher « approuvé »"
    ok("aucun libellé « approuvé » sur un rapprochement")

    await b.go(base, "#/documents/999999")
    await b.wait_text("Document introuvable")
    await b.go(base, "#/page-inconnue")
    await b.wait_text("Page introuvable")
    ok("erreurs : document inexistant et page inconnue gérés")

    await b.go(base, "#/tableau")
    await b.wait_text("État des factures à jour")
    await b.shot(out, "09-tableau-final")
    ok("tableau de bord final")
    return results


async def main_async(args):
    executable = next((p for p in BROWSERS if p.exists()), None)
    assert executable, "Edge ou Chrome introuvable"
    profile = Path(tempfile.mkdtemp(prefix="veriflowx-e2e-"))
    port = 9333
    browser = subprocess.Popen([str(executable), "--headless=new", f"--remote-debugging-port={port}",
                                "--remote-debugging-address=127.0.0.1", f"--user-data-dir={profile}",
                                "--no-first-run", "--no-default-browser-check", "--window-size=1440,1000",
                                "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    out = Path(args.sortie)
    out.mkdir(parents=True, exist_ok=True)
    try:
        for _ in range(60):
            try:
                targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2))
                page = next(t for t in targets if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.5)
        else:
            raise RuntimeError("Navigateur sans interface injoignable")
        async with websockets.connect(page["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws:
            b = Browser(ws)
            listener = asyncio.create_task(b.listen())
            for domain in ("Page", "Runtime", "Log", "DOM"):
                await b.send(f"{domain}.enable")
            await b.send("Emulation.setDeviceMetricsOverride", width=1440, height=1000, deviceScaleFactor=1,
                         mobile=False)
            await b.send("Page.navigate", url=args.url.rstrip("/") + "/#/tableau")
            await asyncio.sleep(1)
            failure = None
            try:
                steps = await journey(b, args.url.rstrip("/"), Path(args.pdf), out, Path(args.raster) if args.raster else None)
            except Exception as error:  # noqa: BLE001 - capture et rapport
                failure = error
                steps = []
                await b.shot(out, "zz-echec")
            problems = []
            for event in b.events:
                if event["method"] == "Runtime.exceptionThrown":
                    problems.append("exception JS : " + event["params"]["exceptionDetails"].get("text", ""))
                elif event["method"] == "Runtime.consoleAPICalled" and event["params"]["type"] == "error":
                    problems.append("console : " + " ".join(str(a.get("value", a.get("description", "")))
                                                           for a in event["params"]["args"]))
                elif event["method"] == "Log.entryAdded" and event["params"]["entry"]["level"] == "error":
                    entry = event["params"]["entry"]
                    # Les 404 attendus (« aucune analyse enregistrée ») sont des réponses réseau, pas des erreurs de code.
                    if entry.get("source") != "network":
                        problems.append(f"{entry.get('source')} : {entry.get('text')}")
            listener.cancel()
        report = {"etapes_reussies": steps, "echec": str(failure) if failure else None,
                  "erreurs_navigateur": problems, "captures": sorted(p.name for p in out.glob("*.png"))}
        (out / "rapport-e2e.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"etapes": len(steps), "echec": report["echec"], "erreurs_navigateur": problems},
                         ensure_ascii=False))
        return 0 if failure is None and not problems else 1
    finally:
        browser.terminate()
        try:
            browser.wait(10)
        except subprocess.TimeoutExpired:
            browser.kill()
        shutil.rmtree(profile, ignore_errors=True)


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--sortie", required=True)
    parser.add_argument("--raster", help="Dossier avec facture-nominale-150dpi.png (étape OCR facultative)")
    raise SystemExit(asyncio.run(main_async(parser.parse_args())))


if __name__ == "__main__":
    main()
