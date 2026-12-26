"""P2.12 — lancement guidé et unique de la campagne webcam (12 sessions) puis rapport final automatique.

Usage : python -m scripts.v3_cv.p212_webcam_guided [--camera N] [--redo SESSION ...] [--no-ocr]
Reprise automatique : une session déjà enregistrée est sautée. Rien n'est étiqueté ni approuvé ; la webcam ne s'allume que
pendant la détection et pendant chaque session. Les images restent dans %LOCALAPPDATA%\\VeriFlowX-P212-real-campaign\\ (jamais publiées)."""
import argparse
import datetime
import json
import os
from pathlib import Path
import sys

from scripts.v3_cv import p212_webcam_campaign as camp


def choose_camera(probe_fn, ask, say):
    found = probe_fn()
    colour = [f for f in found if f["likely"].startswith("couleur")]
    for f in found:
        say(f"  caméra {f['index']} : {f['width']}x{f['height']} — {f['likely']} — aperçu : {f['preview']}")
    if not found:
        raise RuntimeError("Aucune caméra ne répond. Fermez Teams/Zoom/Appareil photo, vérifiez la confidentialité Windows de la caméra, puis relancez.")
    if len(colour) == 1:
        say(f"  -> caméra couleur retenue : {colour[0]['index']}. Ouvrez l'aperçu pour vérifier que l'image est bien en couleur.")
        return colour[0]["index"]
    while True:
        answer = ask(f"Quel index de caméra couleur utiliser ? {[f['index'] for f in (colour or found)]} : ").strip()
        if answer.isdigit() and int(answer) in {f["index"] for f in found}:
            return int(answer)


def archive_session(session):
    folder = camp.ROOT / "captures" / session
    if folder.exists():
        folder.rename(folder.with_name(f"{session}.old-{datetime.datetime.now():%Y%m%d-%H%M%S}"))


def guided(*, camera=None, redo=(), ocr=True, ask=input, say=print, probe_fn=camp.probe, run_fn=camp.run_session, analyse_fn=None, report_fn=None):
    rows = camp.protocol_rows()
    if not (camp.ROOT / "print").exists() or not (camp.REPO_DATA / "truth.json").exists():
        camp.prepare()
    for s in redo:
        archive_session(s)
    say("=== Campagne webcam P2.12 : 12 sessions, environ 30 minutes ===")
    say(f"Factures fictives à imprimer (A4, taille réelle) : {camp.ROOT / 'print'}")
    if ask("Les 4 factures sont imprimées et la caméra est en place ? [Entrée = oui, q = quitter] ").strip().lower() == "q":
        return {"completed": False, "reason": "quit"}
    if camera is None:
        ask("Entrée pour détecter la caméra (le voyant va s'allumer quelques secondes) ")
        camera = choose_camera(probe_fn, ask, say)
    done, skipped = [], []
    for n, row in enumerate(rows, 1):
        folder = camp.ROOT / "captures" / row["session"]
        if (folder / "run.json").exists():
            say(f"[{n}/12] {row['session']} déjà faite : sautée.")
            done.append(row["session"])
            continue
        while True:
            say(f"\n[{n}/12] {row['session']} — {row['scenario']}")
            say(f"  {row['instruction']}")
            if row["document"]:
                say(f"  Facture à utiliser : {row['document']}.pdf")
            if row["manual_only"]:
                say("  Dans la fenêtre d'aperçu : touche s = capturer, q = terminer.")
            answer = ask("  Prêt ? [Entrée = lancer, p = passer, q = quitter et reprendre plus tard] ").strip().lower()
            if answer == "q":
                say("Progression conservée : relancez la même commande pour reprendre.")
                return {"completed": False, "reason": "quit", "done": done}
            if answer == "p":
                skipped.append(row["session"])
                break
            record = run_fn(row["session"], camera)
            saved = len(record["saved"])
            say(f"  -> {saved} capture(s) ; rejets : {record['rejections'] or 'aucun'} ; résolution : {record['negotiated_resolution']}")
            if row["positive"] and saved == 0 and ask("  Aucune capture. Refaire cette session ? [o/N] ").strip().lower() == "o":
                archive_session(row["session"])
                continue
            if not row["positive"] and saved:
                say(f"  Attention : {saved} capture(s) sur une scène sans facture (faux positif) : c'est une mesure, rien à corriger.")
            done.append(row["session"])
            break
    if skipped:
        say(f"\nSessions passées : {skipped}. Le rapport portera sur les sessions faites ; relancez pour compléter.")
    say("\nAnalyse en cours (OCR réel, quelques minutes)…")
    analyse_fn = analyse_fn or (lambda: camp.analyse(camp.ROOT / "captures", extractor=camp.default_extractor if ocr else None))
    result = analyse_fn()
    report_fn = report_fn or (lambda r: camp.write_report(r, camp.ROOT / "captures", camp.ROOT / "report"))
    report_fn(result)
    summary = result["summary"]
    say(json.dumps(summary, indent=1, ensure_ascii=False))
    say(f"\nRapport : {camp.ROOT / 'report'} (contact-sheet.jpg : regardez la perspective de chaque session ; campaign-captures.csv ; campaign-analysis.json)")
    return {"completed": not skipped, "done": done, "skipped": skipped, "summary": summary}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--camera", type=int)
    ap.add_argument("--redo", nargs="*", default=[], help="sessions à refaire (l'ancien dossier est conservé, renommé .old-…)")
    ap.add_argument("--no-ocr", action="store_true")
    a = ap.parse_args()
    out = guided(camera=a.camera, redo=a.redo, ocr=not a.no_ocr)
    sys.exit(0 if out.get("completed") else 1)
