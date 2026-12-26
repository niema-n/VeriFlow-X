"""P1.8 : benchmark reproductible Tesseract contre EasyOCR sur CPU (CER, WER, champs, latence, mémoire).

Étapes :
  select  : sous-ensemble tiré avec une graine fixe dans le manifeste P0 (empreintes SHA-256 conservées)
  run     : un moteur x un mode de prétraitement, dans un processus dédié (mémoire propre)
  report  : fusion des résultats en JSON, CSV et tableau Markdown
Prétraitement : 'raw' = rendu PDF 150 DPI ou image telle quelle ; 'pre' = + redressement et amélioration quand nécessaire
(backend.app.services.image_preprocessing_service). Vérité terrain texte : couche texte du PDF natif (page 1) ; les
images n'ont que la vérité des champs. Aucun appel réseau.
"""

import argparse
import re
import hashlib
import json
import os
from pathlib import Path
import random
import statistics
import subprocess
import sys
import threading
import time

import psutil
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "v2_phase0"))

from ocr_metrics import bag_f1, cer, normalize, wer  # noqa: E402

SEED = 20261222
PRIMARY = ("invoice_date", "total", "invoice_number")  # champs cibles du sujet 4 : date, total, numéro de facture
MIN_REFERENCE_CHARS = 200


class RssPeak:
    """Pic de mémoire résidente du processus ET de ses enfants (Tesseract est un sous-processus)."""

    def __init__(self):
        self.proc, self.peak, self._stop = psutil.Process(), 0, threading.Event()

    def _total(self):
        total = self.proc.memory_info().rss
        for child in self.proc.children(recursive=True):
            try:
                total += child.memory_info().rss
            except psutil.Error:
                pass
        return total

    def __enter__(self):
        self.peak = self._total()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def _run(self):
        while not self._stop.wait(0.02):
            self.peak = max(self.peak, self._total())

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()
        self.peak = max(self.peak, self._total())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def select(root, output, per_group=(10, 10, 10)):
    manifest = json.loads((Path(root) / "corpus-manifeste.json").read_text(encoding="utf-8"))["documents"]
    rng = random.Random(SEED)
    synthetic = [d for d in manifest if d["source"] == "synthetique-veriflow" and d["expected"]]
    groups = {"synthetic": synthetic,
              "ieb_pdf": [d for d in manifest if d["source"] == "ieb-v1" and d["format"] == "pdf" and d["expected"]],
              "ieb_image": [d for d in manifest if d["source"] == "ieb-v1" and d["format"] != "pdf" and d["expected"]]}
    chosen = []
    for (name, docs), n in zip(groups.items(), per_group):
        docs = sorted(docs, key=lambda d: d["doc_id"])
        for d in rng.sample(docs, min(n, len(docs))):
            chosen.append({**d, "group": name})
    for d in chosen:
        if sha(Path(root) / d["chemin"]) != d["sha256"]:
            raise ValueError(f"hash mismatch {d['doc_id']}")
    Path(output).write_text(json.dumps({"seed": SEED, "root": str(root), "documents": chosen}, indent=1, ensure_ascii=False), encoding="utf-8")
    return {g: sum(d["group"] == g for d in chosen) for g in groups}


def load_page(path, preprocess):
    import pymupdf
    from backend.app.services import image_preprocessing_service as prep

    reference = None
    if path.suffix.lower() == ".pdf":
        with pymupdf.open(path) as pdf:
            page = pdf[0]
            image = prep.render_pdf_page(page, 150)
            text = page.get_text()
            reference = text if len(normalize(text)) >= MIN_REFERENCE_CHARS else None
    else:
        image = Image.open(path).convert("RGB")
    report = {}
    if preprocess:
        image, report = prep.preprocess(image)
    return image, reference, report


def make_engine(name):
    import numpy as np

    if name == "easyocr":
        import easyocr

        t0 = time.perf_counter()
        reader = easyocr.Reader(["fr", "en"], gpu=False)  # même configuration que backend.app.services.ocr_service
        return (lambda image: "\n".join(reader.readtext(np.array(image), detail=0, paragraph=True))), time.perf_counter() - t0

    psm = {"tesseract": "3", "tesseract-psm6": "6"}[name]

    def run(image):
        path = Path(os.environ.get("TMPDIR", "/tmp")) / f"ocr-{os.getpid()}.png"
        image.save(path)
        out = subprocess.run(["tesseract", str(path), "stdout", "-l", "fra+eng", "--psm", psm], capture_output=True, text=True, timeout=300)
        path.unlink(missing_ok=True)
        if out.returncode:
            raise RuntimeError(out.stderr[:200])
        return out.stdout
    return run, 0.0


def score_fields(text, expected, *, guarded=True):
    """Verdicts par champ. ``guarded`` applique les garde-fous P1.5 comme l'API (texte OCR : montants à corroborer)."""
    from backend.app.services.field_extraction_service import extract_invoice_fields
    from backend.app.services.field_verification_service import verify_extraction_fields
    from benchmark_v1 import CHAMPS, egal

    got = extract_invoice_fields(text)
    if guarded:
        got = verify_extraction_fields(got, {"text": text, "ocr_pages": 1})
    verdict = {}
    for truth_key in (k for k in expected["scored"] if k in CHAMPS):
        value = got.get(CHAMPS[truth_key])
        verdict[truth_key] = "abstention" if value is None else ("correct" if egal(truth_key, expected[truth_key], value) else "wrong")
    return verdict


def run(manifest_path, engine, preprocess, output):
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    root = Path(os.environ.get("OCR_BENCH_ROOT", manifest["root"]))
    process = psutil.Process()
    rss_before = process.memory_info().rss
    recognise, init_s = make_engine(engine)
    rows = []
    with RssPeak() as peak:
        warm = Image.new("RGB", (600, 200), "white")
        recognise(warm)  # amorce hors mesure
        for d in manifest["documents"][: int(os.environ.get("OCR_BENCH_LIMIT", "0")) or None]:
            image, reference, prep_report = load_page(root / d["chemin"], preprocess)
            t0 = time.perf_counter()
            try:
                text, error = recognise(image), None
            except Exception as exc:  # une panne est un résultat
                text, error = "", f"{type(exc).__name__}: {str(exc)[:120]}"
            seconds = time.perf_counter() - t0
            klass = d.get("document_class", "invoice")
            # Un ticket de caisse n'est jamais évalué comme une facture : pas de champs facture (HT/TVA/TTC, n°) pour cette classe.
            row = {"doc_id": d["doc_id"], "group": d["group"], "document_class": klass, "seconds": seconds, "chars": len(text), "error": error,
                   "pre": prep_report, "fields": score_fields(text, d["expected"]) if klass == "invoice" else {},
                   "fields_raw": score_fields(text, d["expected"], guarded=False) if klass == "invoice" else {},
                   "text_sha256": hashlib.sha256(text.encode()).hexdigest()[:16]}
            if d.get("reference_text"):  # tickets (CORD) : référence = mots annotés ; le total attendu est cherché dans le texte OCR, jamais comme champ de facture
                reference = d["reference_text"]
                digits = lambda t: re.sub(r"\D", "", t)
                row["total_found"] = bool(d.get("expected_total")) and digits(d["expected_total"]) in digits(text)
            if reference:
                row.update({"cer": cer(reference, text), "wer": wer(reference, text), "bag_f1": bag_f1(reference, text), "reference_chars": len(normalize(reference))})
            rows.append(row)
    result = {"engine": engine, "preprocess": preprocess, "init_s": init_s, "rss_before_mb": rss_before / 2**20, "rss_peak_mb": peak.peak / 2**20,
              "cpu_count": os.cpu_count(), "documents": len(rows), "rows": rows}
    Path(output).write_text(json.dumps(result, indent=1), encoding="utf-8")
    return summarise(result)


def summarise(result):
    rows = result["rows"]
    lat = sorted(r["seconds"] for r in rows)
    ref = [r for r in rows if "cer" in r]
    verdicts = [(k, v) for r in rows if r.get("document_class", "invoice") == "invoice" for k, v in r["fields"].items()]
    classes = sorted({r.get("document_class", "invoice") for r in rows})
    by_class = {c: {"documents": sum(r.get("document_class", "invoice") == c for r in rows),
                    "cer_mean": statistics.mean([r["cer"] for r in rows if r.get("document_class", "invoice") == c and "cer" in r] or [float("nan")])}
                for c in classes}
    primary = [(k, v) for k, v in verdicts if k in PRIMARY]
    share = lambda items, what: (sum(v == what for _, v in items) / len(items)) if items else None
    return {"engine": result["engine"], "preprocess": result["preprocess"], "documents": len(rows), "by_class": by_class, "errors": sum(bool(r["error"]) for r in rows),
            "cer_mean": statistics.mean(r["cer"] for r in ref) if ref else None, "cer_median": statistics.median(r["cer"] for r in ref) if ref else None,
            "wer_mean": statistics.mean(r["wer"] for r in ref) if ref else None, "bag_f1_mean": statistics.mean(r["bag_f1"] for r in ref) if ref else None,
            "reference_documents": len(ref), "fields_correct": share(verdicts, "correct"), "fields_wrong": share(verdicts, "wrong"), "fields_abstention": share(verdicts, "abstention"),
            "primary_correct": share(primary, "correct"), "primary_wrong": share(primary, "wrong"), "fields_total": len(verdicts),
            "latency_median_s": statistics.median(lat), "latency_p95_s": lat[min(len(lat) - 1, int(0.95 * len(lat)))], "latency_mean_s": statistics.mean(lat),
            "total_found": (statistics.mean(r["total_found"] for r in rows if "total_found" in r) if any("total_found" in r for r in rows) else None),
            "init_s": result["init_s"], "rss_peak_mb": result["rss_peak_mb"], "rss_before_mb": result["rss_before_mb"]}


def report(files, out_json, out_md):
    results = [json.loads(Path(f).read_text(encoding="utf-8")) for f in files]
    summaries = [summarise(r) for r in results]
    Path(out_json).write_text(json.dumps({"summaries": summaries, "runs": results}, indent=1), encoding="utf-8")
    f = lambda v, p=3: "-" if v is None else f"{v:.{p}f}"
    lines = ["| Moteur | Prétraitement | CER | WER | F1 mots | Champs justes | dont date/total/n° | Faux | Abstention | Latence méd./p95 (s) | RAM pic (Mo) | Init (s) |", "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for s in summaries:
        lines.append(f"| {s['engine']} | {s['preprocess']} | {f(s['cer_mean'])} | {f(s['wer_mean'])} | {f(s['bag_f1_mean'])} | {f(s['fields_correct'])} | {f(s['primary_correct'])} | {f(s['fields_wrong'])} | {f(s['fields_abstention'])} | {f(s['latency_median_s'],2)} / {f(s['latency_p95_s'],2)} | {s['rss_peak_mb']:.0f} | {s['init_s']:.1f} |")
    Path(out_md).write_text("\n".join(lines), encoding="utf-8")
    return summaries


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("select"); a.add_argument("root"); a.add_argument("output")
    b = sub.add_parser("run"); b.add_argument("manifest"); b.add_argument("engine", choices=("easyocr", "tesseract", "tesseract-psm6")); b.add_argument("preprocess", choices=("raw", "pre")); b.add_argument("output")
    c = sub.add_parser("report"); c.add_argument("--out-json", required=True); c.add_argument("--out-md", required=True); c.add_argument("files", nargs="+")
    args = ap.parse_args()
    if args.cmd == "select":
        print(json.dumps(select(args.root, args.output)))
    elif args.cmd == "run":
        print(json.dumps(run(args.manifest, args.engine, args.preprocess == "pre", args.output), indent=1))
    else:
        print(json.dumps(report(args.files, args.out_json, args.out_md), indent=1))
