"""Captures authentiques P1 : produites par exécution réelle (Tesseract/EasyOCR dans le conteneur), pas de maquette.
1) prétraitement avant/après sur une page dégradée ; 2) boîtes Tesseract sur une facture ; 3) boîtes Tesseract et EasyOCR sur un ticket CORD.
Usage : p1_captures.py MANIFEST_BENCH CORD_MANIFEST OUT_DIR"""
import csv, io, json, os, subprocess, sys
from pathlib import Path

import numpy as np, pymupdf
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parent))
from ocr_metrics import cer  # noqa: E402
from p17_experiments import apply, degrade, tesseract  # noqa: E402
from backend.app.services import image_preprocessing_service as prep  # noqa: E402


def tsv_boxes(image):
    p = Path(os.environ.get("TMPDIR", "/tmp")) / "cap.png"; image.save(p)
    out = subprocess.run(["tesseract", str(p), "stdout", "-l", "fra+eng", "--psm", "6", "tsv"], capture_output=True, text=True).stdout
    rows = list(csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE))
    return [(int(r["left"]), int(r["top"]), int(r["width"]), int(r["height"]), float(r["conf"]), r["text"]) for r in rows if r["level"] == "5" and r["text"].strip()]


def draw(image, boxes, title):
    im = image.convert("RGB").copy(); d = ImageDraw.Draw(im)
    for x, y, w, h, conf, _ in boxes:
        d.rectangle([x, y, x + w, y + h], outline=(0, 150, 0) if conf >= 80 else (220, 130, 0) if conf >= 50 else (200, 0, 0), width=2)
    bar = Image.new("RGB", (im.width, 34), "white"); ImageDraw.Draw(bar).text((6, 10), title, fill="black")
    out = Image.new("RGB", (im.width, im.height + 34), "white"); out.paste(bar, (0, 0)); out.paste(im, (0, 34)); return out


def label(image, text):
    bar = Image.new("RGB", (image.width, 34), "white"); ImageDraw.Draw(bar).text((6, 10), text, fill="black")
    out = Image.new("RGB", (image.width, image.height + 34), "white"); out.paste(bar, (0, 0)); out.paste(image.convert("RGB"), (0, 34)); return out


def main(bench, cord, out_dir):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    m = json.loads(Path(bench).read_text(encoding="utf-8")); root = Path(os.environ.get("OCR_BENCH_ROOT", m["root"]))
    d = next(x for x in m["documents"] if x["doc_id"].endswith("facture-nominale"))
    with pymupdf.open(root / d["chemin"]) as pdf:
        ref = pdf[0].get_text(); base = prep.render_pdf_page(pdf[0], 150)
    bad = degrade(base, "combined", 20261222)
    panels = []
    for var in ("raw", "auto", "deskew+denoise+binarize"):
        img = apply(bad, var); panels.append(label(img.resize((img.width * 2 // 5, img.height * 2 // 5)), f"{var} (Tesseract psm6 CER {cer(ref, tesseract(img)):.3f})"))
    sheet = Image.new("RGB", (sum(p.width for p in panels), max(p.height for p in panels)), "white"); x = 0
    for p in panels: sheet.paste(p, (x, 0)); x += p.width
    sheet.save(out / "1-pretraitement-page-degradee.png")
    draw(base, tsv_boxes(base), f"Tesseract psm6 - {d['doc_id']} (vert conf>=80, orange 50-80, rouge <50)").save(out / "2-tesseract-facture-synthetique.png")
    c = json.loads(Path(cord).read_text(encoding="utf-8")); croot = Path(c["root"]) if not os.environ.get("CORD_ROOT") else Path(os.environ["CORD_ROOT"])
    r = Image.open(croot / c["documents"][0]["chemin"]).convert("RGB")
    draw(r, tsv_boxes(r), f"Tesseract psm6 - {c['documents'][0]['doc_id']} (CORD v2, CC BY 4.0, ticket de caisse)").save(out / "3-tesseract-ticket-cord.png")
    import easyocr
    reader = easyocr.Reader(["fr", "en"], gpu=False)
    boxes = [(int(min(p[0] for p in b)), int(min(p[1] for p in b)), int(max(p[0] for p in b) - min(p[0] for p in b)), int(max(p[1] for p in b) - min(p[1] for p in b)), conf * 100, t)
             for b, t, conf in reader.readtext(np.array(r))]
    draw(r, boxes, f"EasyOCR - {c['documents'][0]['doc_id']} (CORD v2, ticket de caisse)").save(out / "4-easyocr-ticket-cord.png")


if __name__ == "__main__":
    main(*sys.argv[1:4])
