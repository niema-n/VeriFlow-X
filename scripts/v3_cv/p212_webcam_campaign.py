"""P2.12 real-capture campaign: short webcam session plan with FICTITIOUS invoices, capture runner and analyser.

Separate from the initial P2.12 protocol (data/p212_real is never read or written here). Nothing is labelled by this tool and no human
decision is simulated: it measures what is measurable without a human (capture count, resolution, DPI, perspective proxy, OCR field
accuracy against the known fictitious truth, false captures on negative scenes) and prepares a contact sheet for the human check.
Commands: prepare | probe | run SESSION [--camera N] | analyse [--dir DIR] [--no-ocr] | selftest-video DIR
Data lives outside OneDrive: %LOCALAPPDATA%\\VeriFlowX-P212-real-campaign (images of a real desk stay local, never published)."""
import argparse
import csv
import json
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-P212-real-campaign"
SRC = Path(os.environ.get("OCR_BENCH_ROOT", Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-Dev" / "v2-phase0"))
REPO_DATA = Path(__file__).resolve().parents[2] / "data" / "p212_webcam_campaign"
A4_RATIO = 297 / 210
FIELDS = ("invoice_number", "invoice_date", "vendor_name", "subtotal", "tax", "total", "currency")
DOCS = ("facture-nominale", "facture-surfacturee", "facture-concurrence", "facture-instantane")
# session, scenario, document or "", positive?, manual only?, duration s, instruction (French, for the operator)
SESSIONS = [
    ("S01", "plat_lumiere_normale", "facture-nominale", True, False, 25, "Facture imprimée à plat sur le bureau, éclairage normal, caméra au-dessus ou en face. Ne bougez pas la page."),
    ("S02", "inclinee_30deg", "facture-nominale", True, False, 25, "Même facture, page inclinée d'environ 30° (calez un côté sur un livre). La page entière reste visible."),
    ("S03", "plat_lumiere_normale", "facture-surfacturee", True, False, 25, "Deuxième facture, à plat, éclairage normal."),
    ("S04", "faible_lumiere", "facture-concurrence", True, False, 25, "Troisième facture, lumière du plafond éteinte, seule une lampe de bureau éclaire."),
    ("S05", "fond_encombre", "facture-instantane", True, False, 25, "Quatrième facture posée sur une pile de feuilles, avec stylo, tasse et câble autour."),
    ("S06", "page_lointaine", "facture-nominale", True, False, 25, "Facture à plat mais caméra éloignée : la page occupe environ le quart de l'image."),
    ("S07", "main_tient_la_page", "facture-surfacturee", True, False, 25, "Vous tenez la page à deux mains devant la caméra, sans cacher le texte."),
    ("S08", "capture_manuelle", "facture-concurrence", True, True, 40, "Mode manuel : positionnez la page, appuyez sur la touche s dans la fenêtre d'aperçu (2 ou 3 fois), puis q."),
    ("S09", "negatif_bureau_vide", "", False, False, 20, "Bureau vide, aucune feuille."),
    ("S10", "negatif_distracteurs", "", False, False, 25, "Sans facture : posez un livre fermé, un téléphone, un carnet et une feuille blanche vierge dans le champ."),
    ("S11", "negatif_page_imprimee", "", False, False, 20, "Une page imprimée qui n'est pas une facture (page de livre, recette ou article)."),
    ("S12", "negatif_obstruee", "", False, False, 20, "Caméra couverte par la main ou image très sombre, aucune page."),
]


def protocol_rows():
    return [dict(session=s, scenario=sc, document=d, positive=p, manual_only=m, duration_s=t, instruction=i) for s, sc, d, p, m, t, i in SESSIONS]


def prepare():
    (ROOT / "print").mkdir(parents=True, exist_ok=True)
    REPO_DATA.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((SRC / "p1-ocr-bench-manifest.json").read_text(encoding="utf-8"))
    truth = {}
    for d in manifest["documents"]:
        name = d["doc_id"].split("/")[-1]
        if d["source"] == "synthetique-veriflow" and d["rendu"] == "pdf_native" and name in DOCS:
            truth[name] = {k: d["expected"].get(k) for k in FIELDS}
            shutil.copy2(SRC / "corpus-synthetique" / "pdf" / f"{name}.pdf", ROOT / "print" / f"{name}.pdf")
    missing = set(DOCS) - set(truth)
    if missing:
        raise RuntimeError(f"vérité terrain absente: {sorted(missing)}")
    (REPO_DATA / "truth.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), encoding="utf-8")
    with open(REPO_DATA / "protocol.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(protocol_rows()[0]))
        w.writeheader()
        w.writerows(protocol_rows())
    return {"print_dir": str(ROOT / "print"), "documents": sorted(truth), "sessions": len(SESSIONS)}


def probe(max_index=4):
    import cv2
    import numpy as np
    out = ROOT / "probe"
    out.mkdir(parents=True, exist_ok=True)
    found = []
    for idx in range(max_index):
        cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY)
        if not cap.isOpened():
            continue
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
        frame = None
        for _ in range(15):  # auto-exposure warm-up
            ok, f = cap.read()
            frame = f if ok else frame
        cap.release()
        if frame is None:
            continue
        b, g, r = (frame[..., i].astype(int) for i in range(3))
        colourfulness = float((abs(r - g) + abs(g - b)).mean())
        path = out / f"camera-{idx}.jpg"
        cv2.imwrite(str(path), frame)
        found.append({"index": idx, "width": frame.shape[1], "height": frame.shape[0], "colourfulness": round(colourfulness, 2),
                      "likely": "infrarouge/gris (à éviter)" if colourfulness < 3 else "couleur (RGB)", "preview": str(path)})
    return found


def run_session(session, camera):
    from scripts.v3_cv import live_capture
    row = next((r for r in protocol_rows() if r["session"] == session), None)
    if row is None:
        raise ValueError("session inconnue")
    out = ROOT / "captures" / session
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} existe déjà : renommez-le avant de refaire la session")
    result = live_capture.run("webcam", out, interval=1.5, max_captures=5, duration=row["duration_s"], camera=camera, preview=True,
                              manual_only=row["manual_only"], width=1920, height=1080)
    record = {"session": session, "scenario": row["scenario"], "document": row["document"] or None, "positive": row["positive"], "camera": camera,
              "saved": [Path(p).name for p in result["saved"]], "rejections": result["rejections"], "decoded_frames": result["decoded_frames"],
              "negotiated_resolution": result["negotiated_resolution"]}
    out.mkdir(parents=True, exist_ok=True)
    (out / "run.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    return record


def same(field, got, want):
    if got is None:
        return "abstained"
    if field in ("subtotal", "tax", "total"):
        try:
            return "correct" if abs(float(got) - float(want)) < .005 else "wrong"
        except (TypeError, ValueError):
            return "wrong"
    return "correct" if str(got).strip().casefold() == str(want).strip().casefold() else "wrong"


def default_extractor(png):
    from scripts.v3_cv.p2_video_e2e import analyse_with_ocr
    fields, verified = analyse_with_ocr(png)
    return {k: fields.get(k) for k in FIELDS}, (verified.get("status") if isinstance(verified, dict) else None)


def analyse(directory=None, truth=None, extractor=default_extractor):
    import cv2
    root = Path(directory) if directory else ROOT / "captures"
    truth = truth or json.loads((REPO_DATA / "truth.json").read_text(encoding="utf-8"))
    rows, sessions = [], []
    for run_file in sorted(root.glob("*/run.json")):
        run = json.loads(run_file.read_text(encoding="utf-8"))
        folder = run_file.parent
        metas = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json")) if p.name != "run.json"]
        sess = {"session": run["session"], "scenario": run["scenario"], "positive": run["positive"], "document": run["document"], "captures": len(metas),
                "rejections": run["rejections"], "negotiated_resolution": run["negotiated_resolution"]}
        if not run["positive"]:
            sess["false_captures"] = len(metas)
        for meta in metas:
            img = cv2.imread(str(folder / meta["image"]))
            h, w = img.shape[:2]
            row = {"session": run["session"], "scenario": run["scenario"], "positive": run["positive"], "capture": meta["id"][:8], "manual": meta["manual"],
                   "estimated_dpi": round(meta["estimated_dpi"], 1), "perspective_corrected": meta["perspective_corrected"],
                   "upscale": meta.get("upscale_factor", 1.0), "sharpness": round(meta["sharpness"], 1), "brightness": round(meta["brightness"], 1),
                   "aspect_ratio": round(max(h, w) / min(h, w), 3), "aspect_error_vs_A4": round(abs(max(h, w) / min(h, w) / A4_RATIO - 1), 3)}
            if run["positive"] and extractor is not None:
                got, status = extractor(folder / meta["image"])
                want = truth[run["document"]]
                verdicts = {f: same(f, got.get(f), want[f]) for f in FIELDS}
                row.update({f"f_{f}": v for f, v in verdicts.items()}, status=status,
                           fields_correct=sum(v == "correct" for v in verdicts.values()), fields_wrong=sum(v == "wrong" for v in verdicts.values()))
            rows.append(row)
        sessions.append(sess)
    pos = [r for r in rows if r["positive"] and "fields_correct" in r]
    neg_sessions = [s for s in sessions if not s["positive"]]
    pos_sessions = [s for s in sessions if s["positive"]]
    best = {}
    for r in pos:
        if r["session"] not in best or r["fields_correct"] > best[r["session"]]["fields_correct"]:
            best[r["session"]] = r
    summary = {
        "sessions": len(sessions), "positive_sessions": len(pos_sessions), "negative_sessions": len(neg_sessions),
        "positive_sessions_without_capture": [s["session"] for s in pos_sessions if s["captures"] == 0],
        "negative_sessions_with_false_capture": [s["session"] for s in neg_sessions if s["captures"] > 0],
        "false_capture_session_rate": (sum(1 for s in neg_sessions if s["captures"] > 0) / len(neg_sessions)) if neg_sessions else None,
        "false_captures_total": sum(s.get("false_captures", 0) for s in neg_sessions),
        "positive_captures": len(pos), "perspective_corrected_rate": (sum(r["perspective_corrected"] for r in pos) / len(pos)) if pos else None,
        "aspect_error_vs_A4_median": sorted(r["aspect_error_vs_A4"] for r in pos)[len(pos) // 2] if pos else None,
        "dpi_median": sorted(r["estimated_dpi"] for r in pos)[len(pos) // 2] if pos else None,
        "wrong_values_total": sum(r["fields_wrong"] for r in pos), "wrong_values_note": "valeur extraite non nulle et fausse : cas dangereux à surveiller séparément des abstentions",
        "field_accuracy_best_capture_per_session": ({f: sum(b[f"f_{f}"] == "correct" for b in best.values()) / len(best) for f in FIELDS} if best else None),
        "field_abstention_best_capture": ({f: sum(b[f"f_{f}"] == "abstained" for b in best.values()) / len(best) for f in FIELDS} if best else None),
        "all_captures_pending_human_review": True, "financial_approval_any": False,
        "statistics_note": "campagne courte (≈ 8 sessions positives, 4 négatives) : indicatif, aucun intervalle de confiance étroit, pas une qualification métier",
    }
    return {"summary": summary, "sessions": sessions, "captures": rows}


def contact_sheet(directory, out_path, thumb=240):
    import cv2
    import numpy as np
    tiles = []
    for run_file in sorted(Path(directory).glob("*/run.json")):
        run = json.loads(run_file.read_text(encoding="utf-8"))
        pngs = sorted(run_file.parent.glob("*.png"))[:5]
        row = []
        for p in pngs:
            im = cv2.imread(str(p)); h, w = im.shape[:2]; s = thumb / max(h, w)
            tile = np.full((thumb, thumb, 3), 40, np.uint8)
            small = cv2.resize(im, (max(1, int(w * s)), max(1, int(h * s))))
            tile[:small.shape[0], :small.shape[1]] = small
            row.append(tile)
        while len(row) < 5:
            row.append(np.full((thumb, thumb, 3), 20, np.uint8))
        strip = np.hstack(row)
        cv2.putText(strip, f"{run['session']} {run['scenario']} ({len(pngs)} captures)", (6, 18), cv2.FONT_HERSHEY_SIMPLEX, .55, (0, 255, 255), 1, cv2.LINE_AA)
        tiles.append(strip)
    if tiles:
        cv2.imwrite(str(out_path), np.vstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, 82])
    return len(tiles)


def write_report(result, directory, out_dir):
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "campaign-analysis.json").write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    if result["captures"]:
        keys = sorted({k for r in result["captures"] for k in r})
        with open(out_dir / "campaign-captures.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=keys); w.writeheader(); w.writerows(result["captures"])
    return contact_sheet(directory, out_dir / "contact-sheet.jpg")


def selftest_video(out_dir):
    """Dry-run of the whole analysis chain on SYNTHETIC videos (a printed-invoice-like scene and an empty desk). Not a webcam result."""
    from scripts.v3_cv import live_capture, p2_video_e2e as video
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    for session, positive, doc in (("S01", True, "facture-nominale"), ("S09", False, "")):
        mp4 = out / f"{session}.mp4"
        writer = video.cv2.VideoWriter(str(mp4), video.cv2.VideoWriter_fourcc(*"mp4v"), video.FPS, (video.W, video.H))
        frame = video.scene(video.render_invoice(), video.POSE_A, empty=not positive)
        for _ in range(video.FPS * 4):
            writer.write(frame)
        writer.release()
        res = live_capture.run(mp4, out / "captures" / session, interval=1.0, max_captures=3, duration=30)
        rec = {"session": session, "scenario": "synthetique", "document": doc or None, "positive": positive, "camera": None,
               "saved": [Path(p).name for p in res["saved"]], "rejections": res["rejections"], "decoded_frames": res["decoded_frames"],
               "negotiated_resolution": res["negotiated_resolution"]}
        (out / "captures" / session / "run.json").parent.mkdir(parents=True, exist_ok=True)
        (out / "captures" / session / "run.json").write_text(json.dumps(rec), encoding="utf-8")
    return analyse(out / "captures")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=("prepare", "probe", "run", "analyse", "selftest-video"))
    ap.add_argument("session", nargs="?")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--dir", type=Path)
    ap.add_argument("--no-ocr", action="store_true")
    a = ap.parse_args()
    if a.command == "prepare":
        print(json.dumps(prepare(), indent=1))
    elif a.command == "probe":
        print(json.dumps(probe(), indent=1, ensure_ascii=False))
    elif a.command == "run":
        print(json.dumps(run_session(a.session, a.camera), indent=1))
    elif a.command == "selftest-video":
        r = selftest_video(a.session or ROOT / "selftest")
        write_report(r, Path(a.session or ROOT / "selftest") / "captures", Path(a.session or ROOT / "selftest") / "report")
        print(json.dumps(r["summary"], indent=1))
    else:
        d = a.dir or ROOT / "captures"
        r = analyse(d, extractor=None if a.no_ocr else default_extractor)
        n = write_report(r, d, ROOT / "report")
        print(json.dumps({**r["summary"], "report_dir": str(ROOT / "report"), "contact_rows": n}, indent=1))
