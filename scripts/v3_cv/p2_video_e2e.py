"""Bout en bout MP4 -> sélection (qualité, déduplication) -> correction de perspective OpenCV -> OCR -> extraction -> contrôles -> revue humaine.

Vidéo SYNTHÉTIQUE reproductible (une facture synthétique V2 posée en perspective sur un fond sombre, avec images floues,
trop sombres, figées (doublons) et sans document). Valide la chaîne technique ; ne qualifie PAS le modèle neuronal ni une
capture sur factures réelles. Usage : p2_video_e2e.py OUT_DIR [--ocr]
"""
import json, os, sys
from pathlib import Path

import cv2
import numpy as np
import pymupdf

from scripts.v3_cv import live_capture

W, H, FPS = 1920, 1080, 15
SRC = Path(os.environ.get("OCR_BENCH_ROOT", Path(os.environ["LOCALAPPDATA"]) / "VeriFlowX-Dev" / "v2-phase0"))


def render_invoice(doc_rel="corpus-synthetique/pdf/facture-nominale.pdf", dpi=150):
    with pymupdf.open(SRC / doc_rel) as pdf:
        pix = pdf[0].get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), alpha=False)
        return cv2.cvtColor(np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, 3), cv2.COLOR_RGB2BGR)


def draw_props(desk, props):
    for poly, colour in props:
        cv2.fillPoly(desk, [np.int32(poly)], colour)


def scene(page, pose, *, blur=0, gain=1.0, empty=False, under=(), over=()):
    desk = np.full((H, W, 3), (38, 52, 66), np.uint8)
    rng = np.random.default_rng(7)
    desk = np.clip(desk + rng.normal(0, 6, desk.shape), 0, 255).astype(np.uint8)
    draw_props(desk, under)
    if not empty:
        ph, pw = page.shape[:2]
        src = np.float32([[0, 0], [pw, 0], [pw, ph], [0, ph]])
        m = cv2.getPerspectiveTransform(src, np.float32(pose))
        warped = cv2.warpPerspective(page, m, (W, H), flags=cv2.INTER_AREA)
        mask = cv2.warpPerspective(np.full(page.shape[:2], 255, np.uint8), m, (W, H))
        desk[mask > 0] = warped[mask > 0]
    draw_props(desk, over)
    if blur:
        desk = cv2.GaussianBlur(desk, (0, 0), blur)
    return np.clip(desk.astype(np.float32) * gain, 0, 255).astype(np.uint8)


POSE_A = [(560, 60), (1360, 90), (1330, 1030), (590, 1000)]
POSE_B = [(520, 90), (1400, 60), (1380, 1020), (540, 1040)]


def build_video(path):
    page = render_invoice()
    plan = [(POSE_A, dict(), 3.0), (POSE_A, dict(blur=7), 1.5), (POSE_A, dict(gain=0.08), 1.0), (POSE_B, dict(), 3.0),
            (POSE_B, dict(), 2.0), (None, dict(empty=True), 2.0)]  # POSE_B répété = doublons
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    for pose, kw, seconds in plan:
        frame = scene(page, pose or POSE_A, **kw)
        for _ in range(int(seconds * FPS)):
            writer.write(frame)
    writer.release()
    return sum(int(s * FPS) for _, _, s in plan)


def analyse_with_ocr(png):
    from backend.app.services.field_extraction_service import extract_invoice_fields
    from backend.app.services.field_verification_service import verify_extraction_fields
    from backend.app.services.hybrid_extraction_service import extract_hybrid_document

    extraction = extract_hybrid_document(Path(png))
    fields = extract_invoice_fields(extraction["text"])
    verified = verify_extraction_fields(fields, extraction)
    return fields, verified


def main(out_dir, with_ocr):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    video = out / "synthetic-desk.mp4"
    frames = build_video(video)
    result = live_capture.run(video, out / "captures", interval=1.0, max_captures=5, duration=60)
    report = {"synthetic_video": {"frames_written": frames, "fps": FPS, "size": [W, H]}, "decoded_frames": result["decoded_frames"],
              "saved": len(result["saved"]), "rejections": result["rejections"], "captures": []}
    for path in result["saved"]:
        meta = json.loads(Path(path).with_suffix(".json").read_text(encoding="utf-8"))
        entry = {"png": Path(path).name, "seconds": round(meta["seconds"], 2), "sharpness": round(meta["sharpness"], 1), "brightness": round(meta["brightness"], 1),
                 "perspective_corrected": meta["perspective_corrected"], "review_required": meta["review_required"], "financial_approval": meta["financial_approval"]}
        if with_ocr:
            fields, verified = analyse_with_ocr(path)
            entry["fields"] = {k: fields.get(k) for k in ("invoice_number", "invoice_date", "vendor_name", "subtotal", "tax", "total", "currency")}
            entry["verification"] = {k: v for k, v in verified.items() if k in ("status", "needs_review", "warnings", "financial_checks")} if isinstance(verified, dict) else str(verified)[:300]
        report["captures"].append(entry)
    (out / "video-e2e-report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return report


# ---- P2 functional matrix (synthetic only: NOT a physical webcam validation) -------------------------------------------------
def rect(x0, y0, x1, y1, tilt=0):
    return [(x0, y0 + tilt), (x1, y0), (x1, y1 - tilt), (x0, y1)]


PHONE = (rect(1500, 200, 1640, 620), (22, 22, 28))
BOOK = (rect(80, 150, 430, 700), (160, 90, 50))
BLANK_SHEET = (rect(1450, 700, 1850, 1010, 12), (236, 236, 236))   # document-like: white, rectangular, no text
STACK = [([(535, 80), (1385, 105), (1350, 1050), (570, 1020)], (205, 205, 210)), ([(548, 70), (1372, 98), (1338, 1040), (582, 1012)], (192, 196, 202))]
CLUTTER_UNDER = STACK + [([(120, 800), (360, 790), (370, 830), (130, 840)], (30, 30, 150)), ([(1500, 80), (1560, 80), (1560, 140), (1500, 140)], (70, 160, 70))]
OCCLUDER = [([(700, 400), (1250, 380), (1252, 396), (702, 416)], (15, 15, 15))]   # marker lying across the page


def true_quad(pose):
    return np.float32(pose)


def quad_iou(a, b, size):
    ma, mb = np.zeros(size[::-1], np.uint8), np.zeros(size[::-1], np.uint8)
    cv2.fillPoly(ma, [np.int32(a)], 1)
    cv2.fillPoly(mb, [np.int32(b)], 1)
    return float((ma & mb).sum() / max((ma | mb).sum(), 1))


SCENARIOS = [  # name, positive?, scene kwargs, pose, expectation
    ("reference", True, {}, POSE_A, "capture"),
    ("perspective_forte", True, {}, [(640, 90), (1300, 40), (1420, 1010), (500, 960)], "capture"),
    ("faible_luminosite_moderee", True, dict(gain=0.35), POSE_A, "capture"),
    ("luminosite_trop_faible", True, dict(gain=0.08), POSE_A, "rejet_qualite"),
    ("flou_tres_leger", True, dict(blur=0.6), POSE_A, "capture"),
    ("flou_leger_sigma_1_5", True, dict(blur=1.5), POSE_A, "rejet_qualite"),
    ("flou_fort", True, dict(blur=7), POSE_A, "rejet_qualite"),
    ("fond_encombre", True, dict(under=CLUTTER_UNDER, over=OCCLUDER), POSE_A, "capture"),
    ("distracteurs_et_document", True, dict(under=[BOOK, PHONE, BLANK_SHEET]), POSE_A, "capture"),
    ("distracteurs_seuls", False, dict(empty=True, under=[BOOK, PHONE, BLANK_SHEET]), POSE_A, "aucune_capture"),
    ("bureau_vide", False, dict(empty=True), POSE_A, "aucune_capture"),
    ("resolution_insuffisante_720p", True, dict(scale=720), POSE_A, "rejet_resolution"),
    ("resolution_moyenne_1080p", True, {}, POSE_A, "capture_agrandie"),
    ("doublons_sequence_figee", True, {}, POSE_B, "une_seule_capture"),
]


def run_scenario(out, name, positive, kw, pose, seconds=4.0):
    kw = dict(kw)
    target = kw.pop("scale", None)
    page = render_invoice()
    frame = scene(page, pose, **kw)
    if target:  # camera delivering fewer pixels: same scene, downscaled
        frame = cv2.resize(frame, (int(W * target / H), target), interpolation=cv2.INTER_AREA)
    mp4 = out / f"{name}.mp4"
    writer = cv2.VideoWriter(str(mp4), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (frame.shape[1], frame.shape[0]))
    for _ in range(int(seconds * FPS)):
        writer.write(frame)
    writer.release()
    result = live_capture.run(mp4, out / "captures" / name, interval=1.0, max_captures=5, duration=60)
    metas = [json.loads(Path(p).with_suffix(".json").read_text(encoding="utf-8")) for p in result["saved"]]
    row = {"scenario": name, "positive": positive, "frame_size": [frame.shape[1], frame.shape[0]], "captures": len(metas), "rejections": result["rejections"],
           "perspective_corrected": [m["perspective_corrected"] for m in metas], "estimated_dpi": [m["estimated_dpi"] for m in metas],
           "low_resolution": [m["low_resolution"] for m in metas], "upscale_factor": [m.get("upscale_factor") for m in metas],
           "review_required": all(m["review_required"] for m in metas), "financial_approval": any(m["financial_approval"] for m in metas)}
    if metas and positive and metas[0].get("corners"):
        k = frame.shape[0] / H
        truth = np.float32(pose) * k
        from scripts.v3_cv.baseline import order_corners
        found = order_corners(np.float32(metas[0]["corners"]))
        row["corner_error_px_mean"] = round(float(np.linalg.norm(found - order_corners(truth), axis=1).mean()), 1)
        row["corner_error_pct_diagonal"] = round(100 * row["corner_error_px_mean"] / float(np.hypot(*frame.shape[1::-1])), 2)
        row["quad_iou_with_true_page"] = round(quad_iou(found, order_corners(truth), (frame.shape[1], frame.shape[0])), 3)
    if metas and not positive:
        row["false_capture_corner_area_pct"] = round(100 * float(cv2.contourArea(np.float32(metas[0]["corners"]))) / (frame.shape[0] * frame.shape[1]), 1) if metas[0].get("corners") else None
    return row, frame, result


def evaluate_expectation(row, expectation):
    rej = row["rejections"]
    if expectation == "capture":
        return row["captures"] >= 1 and all(row["perspective_corrected"]), "capture attendue"
    if expectation == "capture_agrandie":
        return row["captures"] == 1 and row["upscale_factor"][0] == 1.5, "capture agrandie x1,5 attendue"
    if expectation == "une_seule_capture":
        return row["captures"] == 1 and rej.get("duplicate", 0) >= 1, "une capture et des doublons rejetés"
    if expectation == "rejet_qualite":
        return row["captures"] == 0 and rej.get("quality", 0) >= 1, "rejet « quality »"
    if expectation == "rejet_resolution":
        return row["captures"] == 0 and rej.get("resolution", 0) >= 1, "rejet « resolution »"
    return row["captures"] == 0, "aucune capture"


def functional_matrix(out_dir, ocr=False):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, positive, kw, pose, expectation in SCENARIOS:
        row, frame, result = run_scenario(out, name, positive, kw, pose)
        row["expected"] = expectation
        row["as_expected"], row["expected_text"] = evaluate_expectation(row, expectation)
        row["_frame"] = frame
        row["_saved"] = result["saved"]
        rows.append(row)
    rows.append(manual_override_row(out, rows))
    return rows


def manual_override_row(out, rows):
    """Quality/resolution gates apply to automatic captures only: the operator can still capture a rejected scene by hand (key s)."""
    frame = scene(render_invoice(), POSE_A, blur=7)
    image = out / "manual-source-blurred.png"
    cv2.imwrite(str(image), frame)
    result = live_capture.run(None, out / "captures" / "capture_manuelle", manual_file=image)
    meta = result["metadata"][0]
    ok = (len(result["saved"]) == 1 and meta["manual"] and not meta["perspective_corrected"] and meta["review_required"] and not meta["financial_approval"])
    return {"scenario": "capture_manuelle_sur_scene_floue", "positive": True, "frame_size": [frame.shape[1], frame.shape[0]], "captures": 1, "rejections": {},
            "expected": "capture_manuelle_pixels_originaux", "as_expected": ok, "expected_text": "capture manuelle, pixels d'origine, revue requise", "review_required": meta["review_required"],
            "financial_approval": meta["financial_approval"], "estimated_dpi": [meta["estimated_dpi"]], "perspective_corrected": [meta["perspective_corrected"]],
            "_frame": frame, "_saved": result["saved"]}


def montage(rows, path, tile=(360, 203)):
    tiles = []
    for r in rows:
        f = cv2.resize(r.pop("_frame"), tile)
        saved = r.pop("_saved")
        cap = cv2.imread(saved[0]) if saved else np.full((tile[1], tile[0], 3), 25, np.uint8)
        h, w = cap.shape[:2]
        k = min(tile[0] / w, tile[1] / h)
        c = np.full((tile[1], tile[0], 3), 25, np.uint8)
        small = cv2.resize(cap, (max(1, int(w * k)), max(1, int(h * k))))
        c[:small.shape[0], :small.shape[1]] = small
        strip = np.hstack([f, c])
        colour = (0, 200, 0) if r["as_expected"] else (0, 0, 255)
        cv2.putText(strip, f"{r['scenario']} | {r['captures']} capture(s) | attendu: {r['expected']}", (6, 16), cv2.FONT_HERSHEY_SIMPLEX, .48, colour, 1, cv2.LINE_AA)
        tiles.append(strip)
    cv2.imwrite(str(path), np.vstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, 80])


if __name__ == "__main__" and "--matrix" in sys.argv:
    out_dir = Path(sys.argv[sys.argv.index("--matrix") + 1])
    matrix = functional_matrix(out_dir)
    montage(matrix, out_dir / "functional-matrix.jpg")
    (out_dir / "functional-matrix.json").write_text(json.dumps(matrix, indent=1, default=str), encoding="utf-8")
    print(json.dumps([{k: r[k] for k in ("scenario", "captures", "rejections", "expected", "as_expected", "corner_error_pct_diagonal", "quad_iou_with_true_page", "estimated_dpi") if k in r} for r in matrix], indent=1))
    sys.exit(0)


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1], "--ocr" in sys.argv), indent=1, default=str)[:4000])
