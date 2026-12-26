"""P1.7 : balayage DPI et variantes de prétraitement sur pages dégradées de façon reproductible (graine fixe).

Exécuté dans le conteneur du backend (Tesseract 5 présent). Référence = couche texte du PDF (14 documents du banc P1.8).
Dégradations synthétiques appliquées au rendu 150 DPI : inclinaison 4°, bruit gaussien, faible contraste, flou, combinaison.
Sorties : JSON des lignes + résumé. Usage : p17_experiments.py MANIFEST OUT [--easyocr]
"""
import json, os, statistics, subprocess, sys, time
from pathlib import Path

import cv2, numpy as np, pymupdf
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from ocr_metrics import cer, normalize, wer  # noqa: E402
from backend.app.services import image_preprocessing_service as prep  # noqa: E402

SEED, MIN_REF = 20261222, 200
DEGRADATIONS = ["clean", "skew4", "noise", "lowcontrast", "blur", "combined"]
VARIANTS = ["raw", "deskew", "denoise", "clahe", "binarize", "auto", "deskew+denoise+binarize"]


def degrade(image, kind, seed):
    rng = np.random.default_rng(seed)
    arr = np.array(image.convert("RGB"))
    if kind in ("skew4", "combined"):
        h, w = arr.shape[:2]
        m = cv2.getRotationMatrix2D((w / 2, h / 2), -4.0, 1.0)
        arr = cv2.warpAffine(arr, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255))
    if kind in ("noise", "combined"):
        arr = np.clip(arr.astype(np.float32) + rng.normal(0, 22, arr.shape), 0, 255).astype(np.uint8)
    if kind == "lowcontrast":
        arr = (128 + (arr.astype(np.float32) - 128) * 0.35 + 40).clip(0, 255).astype(np.uint8)
    if kind == "blur":
        arr = cv2.GaussianBlur(arr, (0, 0), 2.2)
    return Image.fromarray(arr)


def apply(image, variant):
    if variant == "raw":
        return image
    if variant == "deskew":
        a, c = prep.estimate_skew(cv2.cvtColor(np.array(image.convert("RGB")), cv2.COLOR_RGB2GRAY))
        return prep.deskew(image, a) if prep.MIN_SKEW_TO_CORRECT <= abs(a) <= prep.MAX_SKEW_DEGREES and c >= prep.MIN_SKEW_CONFIDENCE else image
    if variant == "denoise":
        return prep.denoise(image)
    if variant == "clahe":
        return prep.enhance(image)
    if variant == "binarize":
        return prep.binarize_adaptive(image)
    if variant == "auto":
        return prep.preprocess(image)[0]
    if variant == "deskew+denoise+binarize":
        return prep.binarize_adaptive(prep.denoise(apply(image, "deskew")))
    raise ValueError(variant)


def tesseract(image, psm="6"):
    path = Path(os.environ.get("TMPDIR", "/tmp")) / f"p17-{os.getpid()}.png"
    image.save(path)
    out = subprocess.run(["tesseract", str(path), "stdout", "-l", "fra+eng", "--psm", psm], capture_output=True, text=True, timeout=300)
    path.unlink(missing_ok=True)
    return out.stdout


def main(manifest, out, use_easyocr):
    m = json.loads(Path(manifest).read_text(encoding="utf-8"))
    root = Path(os.environ.get("OCR_BENCH_ROOT", m["root"]))
    docs = []
    for d in m["documents"]:
        p = root / d["chemin"]
        if p.suffix.lower() != ".pdf":
            continue
        with pymupdf.open(p) as pdf:
            ref = pdf[0].get_text()
            if len(normalize(ref)) >= MIN_REF:
                docs.append((d["doc_id"], d["group"], p, ref))
    rows = []
    tesseract(Image.new("RGB", (300, 100), "white"))
    t0 = time.perf_counter()
    for i, (doc_id, group, path, ref) in enumerate(docs):
        with pymupdf.open(path) as pdf:
            for dpi in (100, 150, 200, 300):
                img = prep.render_pdf_page(pdf[0], dpi)
                s = time.perf_counter(); text = tesseract(img)
                rows.append({"kind": "dpi", "doc": doc_id, "group": group, "dpi": dpi, "px": list(img.size), "cer": cer(ref, text), "wer": wer(ref, text), "s": time.perf_counter() - s})
            base = prep.render_pdf_page(pdf[0], 150)
        for deg in DEGRADATIONS:
            bad = degrade(base, deg, SEED + i)
            for var in VARIANTS:
                img = apply(bad, var)
                s = time.perf_counter(); text = tesseract(img)
                rows.append({"kind": "variant", "doc": doc_id, "group": group, "degradation": deg, "variant": var, "cer": cer(ref, text), "wer": wer(ref, text), "s": time.perf_counter() - s,
                             "noise_in": prep.noise_level(cv2.cvtColor(np.array(bad.convert("RGB")), cv2.COLOR_RGB2GRAY))})
        print(doc_id, round(time.perf_counter() - t0), flush=True)
    if use_easyocr:
        import easyocr
        reader = easyocr.Reader(["fr", "en"], gpu=False)
        sub = [d for d in docs if d[1] == "synthetic"][:4] or docs[:4]
        for i, (doc_id, group, path, ref) in enumerate(sub):
            with pymupdf.open(path) as pdf:
                base = prep.render_pdf_page(pdf[0], 150)
            for deg in ("clean", "skew4", "noise", "combined"):
                bad = degrade(base, deg, SEED + i)
                for var in ("raw", "auto", "deskew+denoise+binarize"):
                    img = apply(bad, var)
                    s = time.perf_counter(); text = "\n".join(reader.readtext(np.array(img), detail=0, paragraph=True))
                    rows.append({"kind": "easyocr", "doc": doc_id, "group": group, "degradation": deg, "variant": var, "cer": cer(ref, text), "wer": wer(ref, text), "s": time.perf_counter() - s})
    Path(out).write_text(json.dumps({"seed": SEED, "documents": [d[0] for d in docs], "rows": rows}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], "--easyocr" in sys.argv)
