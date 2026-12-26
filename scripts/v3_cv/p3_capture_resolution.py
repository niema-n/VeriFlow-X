"""P3 : captures basse résolution — résolution de caméra × facteur d'agrandissement × moteur OCR (CPU).

Phase `make` (hôte) : 8 factures synthétiques V2 posées en perspective sur un fond sombre, filmées à 4 résolutions (640×480,
1280×720, 1920×1080, 2560×1440, page occupant ~87 % de la hauteur) ; chaque image passe par la détection et la rectification
OpenCV de live_capture. Phase `ocr` : agrandit (×1, 1,5, 2, 3 et « auto DPI »), lit avec Tesseract ou EasyOCR, note les champs avec
les gardes P1.5 (correct / faux / abstention). Aucun montant n'est complété : un champ non lu reste une abstention.
Usage : make OUT | ocr OUT ENGINE ROWS.json [--limit N] [--resolutions 720,1080] | report ROWS...
"""
import json, os, statistics, sys, time
from pathlib import Path

import cv2
import numpy as np

SIZES = {"480p": (640, 480), "720p": (1280, 720), "1080p": (1920, 1080), "1440p": (2560, 1440)}
SCALES = {"x1": 1.0, "x1.5": 1.5, "x2": 2.0, "x3": 3.0, "auto": None}
POSE = np.float32([[560, 60], [1360, 90], [1330, 1030], [590, 1000]])  # repère 1080p, hauteur de référence


def load_documents():
    root = Path(os.environ.get("OCR_BENCH_ROOT", Path(os.environ.get("LOCALAPPDATA", "")) / "VeriFlowX-Dev" / "v2-phase0"))
    manifest = json.loads((root / "p1-ocr-bench-manifest.json").read_text(encoding="utf-8"))
    return root, [d for d in manifest["documents"] if d["group"] == "synthetic"]


def page_image(root, doc):
    import pymupdf
    path = root / doc["chemin"]
    if path.suffix.lower() == ".pdf":
        with pymupdf.open(path) as pdf:
            pix = pdf[0].get_pixmap(matrix=pymupdf.Matrix(150 / 72, 150 / 72), alpha=False)
            return cv2.cvtColor(np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, 3), cv2.COLOR_RGB2BGR)
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    return cv2.resize(image, (1240, round(image.shape[0] * 1240 / image.shape[1])), interpolation=cv2.INTER_AREA)


def scene(page, size):
    w, h = size
    k = h / 1080.0
    pose = POSE * k + np.float32([(w - 1920 * k) / 2, 0])
    desk = np.full((h, w, 3), (38, 52, 66), np.uint8)
    ph, pw = page.shape[:2]
    m = cv2.getPerspectiveTransform(np.float32([[0, 0], [pw, 0], [pw, ph], [0, ph]]), pose)
    warped = cv2.warpPerspective(page, m, (w, h), flags=cv2.INTER_AREA)
    mask = cv2.warpPerspective(np.full(page.shape[:2], 255, np.uint8), m, (w, h))
    desk[mask > 0] = warped[mask > 0]
    return desk


def make(out):
    from scripts.v3_cv.live_capture import Selector, process_frame
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    root, docs = load_documents()
    index = []
    for doc in docs:
        page = page_image(root, doc)
        for label, size in SIZES.items():
            captured, reason = process_frame(scene(page, size), seconds=0, selector=Selector())
            name = f"{doc['doc_id'].split('/')[-1]}__{label}.png"
            entry = {"doc": doc["doc_id"], "resolution": label, "frame": list(size), "expected": doc["expected"], "reason": reason}
            if captured is not None:
                cv2.imwrite(str(out / name), captured["image"])
                entry.update(png=name, capture_px=list(captured["image"].shape[1::-1]), estimated_dpi=captured["estimated_dpi"], low_resolution=captured["low_resolution"])
            index.append(entry)
    (out / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    return {"captures": sum("png" in e for e in index), "of": len(index)}


def engine_fn(name):
    if name == "tesseract":
        import subprocess
        def run(image):
            path = Path(os.environ.get("TMPDIR", "/tmp")) / f"p3-{os.getpid()}.png"
            cv2.imwrite(str(path), image)
            out = subprocess.run(["tesseract", str(path), "stdout", "-l", "fra+eng", "--psm", "6"], capture_output=True, text=True, timeout=300).stdout
            path.unlink(missing_ok=True); return out
        return run
    import easyocr
    reader = easyocr.Reader(["fr", "en"], gpu=False)
    return lambda image: "\n".join(reader.readtext(image, detail=0, paragraph=True))


def ocr(directory, engine, output, limit=0, resolutions=None):
    sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "p1_ocr"), os.environ.get("V2_SCRIPTS", str(Path(os.environ.get("OCR_BENCH_ROOT", "")) / "../scripts/v2_phase0"))]
    from bench_ocr import score_fields
    index = [e for e in json.loads((Path(directory) / "index.json").read_text(encoding="utf-8")) if "png" in e]
    if resolutions:
        index = [e for e in index if e["resolution"] in resolutions]
    if limit:
        keep = sorted({e["doc"] for e in index})[:limit]; index = [e for e in index if e["doc"] in keep]
    recognise = engine_fn(engine); recognise(np.full((200, 300, 3), 255, np.uint8))
    rows = []
    for e in index:
        base = cv2.imread(str(Path(directory) / e["png"]), cv2.IMREAD_COLOR)
        for label, scale in SCALES.items():
            s = scale if scale is not None else min(3.0, max(1.0, 150.0 / max(e["estimated_dpi"], 1.0)))
            image = base if s == 1.0 else cv2.resize(base, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
            t0 = time.perf_counter(); text = recognise(image); seconds = time.perf_counter() - t0
            rows.append({"doc": e["doc"], "resolution": e["resolution"], "scale": label, "factor": round(s, 2), "engine": engine, "seconds": seconds,
                         "px": list(image.shape[1::-1]), "fields": score_fields(text, e["expected"])})
    Path(output).write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return len(rows)


def report(files):
    rows = [r for f in files for r in json.loads(Path(f).read_text(encoding="utf-8"))]
    table = {}
    for r in rows:
        table.setdefault((r["engine"], r["resolution"], r["scale"]), []).append(r)
    lines = ["| Moteur | Résolution | Échelle | Docs | Justes | Faux | Abstention | Latence méd. (s) |", "|---|---|---|---:|---:|---:|---:|---:|"]
    summary = []
    for key in sorted(table, key=lambda k: (k[0], list(SIZES).index(k[1]), list(SCALES).index(k[2]))):
        v = [x for r in table[key] for x in r["fields"].values()]
        n = len(v) or 1
        c, w, a = (sum(x == t for x in v) / n for t in ("correct", "wrong", "abstention"))
        lat = statistics.median(r["seconds"] for r in table[key])
        summary.append({"engine": key[0], "resolution": key[1], "scale": key[2], "documents": len(table[key]), "correct": c, "wrong": w, "abstention": a, "latency_median_s": lat})
        lines.append(f"| {key[0]} | {key[1]} | {key[2]} | {len(table[key])} | {c:.3f} | {w:.3f} | {a:.3f} | {lat:.2f} |")
    return summary, "\n".join(lines)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "make":
        print(make(sys.argv[2]))
    elif cmd == "ocr":
        limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 0
        res = sys.argv[sys.argv.index("--resolutions") + 1].split(",") if "--resolutions" in sys.argv else None
        print(ocr(sys.argv[2], sys.argv[3], sys.argv[4], limit, res))
    else:
        s, t = report(sys.argv[2:]); print(t)
