"""Prepare the real P2.12 collection checklist and ingest user-recorded MP4s."""

import argparse
from collections import Counter
from html import escape
import json
from pathlib import Path

from scripts.v3_cv.p212_corpus import export_cvat, validate
from scripts.v3_cv.p212_capture import record_video


DESKTOP = Path.home() / "OneDrive" / "Desktop" / "P212-collecte-reelle"
CORPUS = Path(__file__).resolve().parents[2] / "data" / "p212_real"
SCENARIOS = (
    "positive_reference", "positive_low_light", "positive_perspective",
    "positive_occlusion", "positive_clutter", "positive_blur",
    "negative_screen_light", "negative_screen_dark", "negative_book",
    "negative_box", "negative_tablet", "negative_empty",
)


def invoice_html(number, layout):
    rows = [
        ("Prestation de démonstration", 2, 45 + number),
        ("Fourniture fictive", 3, 12 + number % 7),
        ("Service de test", 1, 28 + number % 5),
    ]
    subtotal = sum(qty * price for _, qty, price in rows)
    vat = round(subtotal * .2, 2)
    palette = (("#162c47", "#ecf3f8"), ("#4b2c32", "#fff4ed"),
               ("#214e47", "#f0f7ef"), ("#513a70", "#f6f1ff"))[layout]
    line_html = "".join(f"<tr><td>{escape(label)}</td><td>{qty}</td><td>{price:.2f} €</td><td>{qty*price:.2f} €</td></tr>"
                        for label, qty, price in rows)
    return f"""<!doctype html><html lang="fr"><meta charset="utf-8"><title>Facture fictive {number:03}</title>
<style>@page{{size:A4;margin:15mm}}body{{font:15px Arial,sans-serif;color:#222;margin:0}}header{{background:{palette[0]};color:white;padding:25px}}
.sheet{{border:2px solid {palette[0]};min-height:255mm}}main{{padding:25px}}h1{{margin:0;font-size:34px}}.banner{{background:{palette[1]};padding:15px;margin:20px 0}}
table{{width:100%;border-collapse:collapse;margin-top:25px}}td,th{{padding:10px;text-align:left;border-bottom:1px solid #bbb}}th{{background:{palette[1]}}}
.totals{{text-align:right;font-size:19px;line-height:1.7;margin-top:25px}}.watermark{{color:#ba3434;font-size:23px;font-weight:bold;letter-spacing:2px}}
footer{{padding:25px;font-size:12px;color:#555}}</style>
<div class="sheet"><header><h1>{'FACTURE' if layout%2==0 else 'NOTE DE FACTURATION'}</h1><div>Émetteur fictif — Atelier Démonstration {number:03}</div></header>
<main><p class="watermark">FICTIF — SANS VALEUR COMMERCIALE</p><div class="banner"><strong>N° F-{number:04}</strong><br>Date fictive : 21/12/2026<br>
Destinataire fictif : Client Exemple {number:03}</div>
<table><thead><tr><th>Désignation</th><th>Qté</th><th>Prix HT</th><th>Total HT</th></tr></thead><tbody>{line_html}</tbody></table>
<div class="totals">Sous-total HT : {subtotal:.2f} €<br>TVA fictive (20 %) : {vat:.2f} €<br><strong>Total TTC : {subtotal+vat:.2f} €</strong></div>
</main><footer>Document entièrement inventé pour la qualification VeriFlow X. Aucune personne, entreprise ou transaction réelle.</footer></div></html>"""


def plan():
    entries = []
    invoice_number = 1
    for scenario in SCENARIOS:
        for source_number in (1, 2):
            video_id = f"{scenario}_src{source_number:02}"
            entry = dict(scenario=scenario, source_id=f"p212_{video_id}",
                         session_id=f"session_{video_id}", video_id=video_id,
                         relative_mp4=f"mp4/{scenario}/{video_id}.mp4",
                         notes=f"notes/{video_id}.txt", expected_frames=3 if source_number == 1 else 2,
                         split="TRAIN")
            if scenario.startswith("positive"):
                entry["printable_invoice"] = f"factures-fictives/facture_{invoice_number:02}.html"
                invoice_number += 1
            entries.append(entry)
    return entries


def prepare(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    entries = plan()
    for entry in entries:
        (root / entry["relative_mp4"]).parent.mkdir(parents=True, exist_ok=True)
        notes = root / entry["notes"]
        notes.parent.mkdir(parents=True, exist_ok=True)
        if not notes.exists():
            notes.write_text("appareil=\nlieu=\ndate=\nconditions=\nsource_id=\nsession_id=\n", encoding="utf-8")
    (root / "autorisations").mkdir(exist_ok=True)
    template = root / "autorisations" / "MODELE_A_COMPLETER.txt"
    if not template.exists():
        template.write_text("Titulaire et accord : [A COMPLETER]\nDate : [A COMPLETER]\n"
                            "Sources couvertes : les 24 videos P2.12 filmees par moi avec objets et factures fictifs.\n"
                            "Portee : train,evaluate.\nRestrictions : [A COMPLETER]\n", encoding="utf-8")
    for number in range(1, 13):
        path = root / "factures-fictives" / f"facture_{number:02}.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(invoice_html(number, (number - 1) % 4), encoding="utf-8")
    index = root / "plan-v1.json"
    if index.exists() and json.loads(index.read_text(encoding="utf-8")) != entries:
        raise ValueError("Plan existant différent ; aucune réécriture")
    if not index.exists():
        index.write_text(json.dumps(entries, indent=2), encoding="utf-8")
    return {"root": str(root), "scenarios": len(SCENARIOS), "videos_expected": len(entries),
            "printable_invoices": 12}


def capture_notes(notes_path):
    lines = {}
    for line in notes_path.read_text(encoding="utf-8").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            lines[key.strip()] = value.strip()
    if any(not lines.get(key) for key in ("appareil", "lieu", "date", "conditions", "source_id", "session_id")):
        raise ValueError(f"Notes de prise de vue incomplètes : {notes_path}")
    return lines


def ingest(root, corpus):
    root, corpus = Path(root), Path(corpus)
    entries = json.loads((root / "plan-v1.json").read_text(encoding="utf-8"))
    if entries != plan():
        raise ValueError("Plan de collecte modifié")
    authorization = root / "autorisations" / "permission_p212.txt"
    if not authorization.is_file() or "[A COMPLETER]" in authorization.read_text(encoding="utf-8"):
        raise ValueError("Compléter MODELE_A_COMPLETER.txt puis enregistrer permission_p212.txt")
    existing = {row["video_id"] for row in json.loads((corpus / "manifest-v1.json").read_text(encoding="utf-8"))["frames"]}
    imported, pending = [], []
    for entry in entries:
        video = root / entry["relative_mp4"]
        if entry["video_id"] in existing:
            continue
        if not video.is_file():
            pending.append(entry["relative_mp4"])
            continue
        notes = capture_notes(root / entry["notes"])
        result = record_video(corpus, video, scenario=entry["scenario"], source_id=notes["source_id"],
                              session_id=notes["session_id"], video_id=entry["video_id"],
                              authorization_path=authorization,
                              provenance="; ".join(f"{key}: {notes[key]}" for key in ("appareil", "lieu", "date", "conditions")),
                              split="TRAIN", count=entry["expected_frames"])
        imported.append(result)
    proof = validate(corpus)
    counts = Counter(row["pilot_stratum"] for row in json.loads((corpus / "manifest-v1.json").read_text(encoding="utf-8"))["frames"])
    deficits = {scenario: max(0, 5 - counts[scenario]) for scenario in SCENARIOS}
    return {"imported_videos": len(imported), "pending_videos": pending,
            "frames": proof["frames"], "deficits": deficits, "ready_for_cvat": proof["frames"] == 60 and all(v == 0 for v in deficits.values())}


def pilot_frames_ready(corpus):
    proof = validate(corpus)
    frames = json.loads((Path(corpus) / "manifest-v1.json").read_text(encoding="utf-8"))["frames"]
    if proof["frames"] != 60 or any(row["split"] != "TRAIN" for row in frames):
        raise ValueError("Pilote CVAT : 60 frames TRAIN requises")
    for scenario in SCENARIOS:
        rows = [row for row in frames if row["pilot_stratum"] == scenario]
        if len(rows) != 5 or len({row["source_id"] for row in rows}) < 2:
            raise ValueError(f"Pilote CVAT incomplet : {scenario} (5 frames, 2 sources requises)")
    return proof


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "ingest", "status", "export-cvat"))
    parser.add_argument("--root", type=Path, default=DESKTOP)
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    args = parser.parse_args()
    if args.command == "prepare":
        result = prepare(args.root)
    elif args.command == "ingest":
        result = ingest(args.root, args.corpus)
    elif args.command == "status":
        entries = plan()
        result = {"present_mp4": sum((args.root / item["relative_mp4"]).is_file() for item in entries),
                  "expected_mp4": len(entries), **validate(args.corpus)}
    else:
        pilot_frames_ready(args.corpus)
        result = export_cvat(args.corpus, args.corpus / "exports" / "pilot-images.zip")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
