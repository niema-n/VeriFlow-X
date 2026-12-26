"""P1.12 : évaluation de l'extracteur de champs sur la couche texte des PDF natifs du corpus IEB v1 (+ synthétiques FR).

Séparation développement / évaluation : chaque document est affecté par SHA-256(graine:doc_id) ; 60 % DEV (lisible, sert à
diagnostiquer et corriger), 40 % EVAL (jamais inspecté ; mesuré avant puis après les corrections, une fois chacun).
"""

import argparse
import collections
import hashlib
import json
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "v2_phase0"))

from benchmark_v1 import CHAMPS, egal  # noqa: E402
from backend.app.services.field_extraction_service import extract_invoice_fields  # noqa: E402
from backend.app.services.field_verification_service import verify_extraction_fields  # noqa: E402

SPLIT_SEED = "P112-generalisation-2026-12-22"
DEFAULT_ROOT = Path(__import__("os").environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-Dev" / "v2-phase0"


def split_of(doc_id: str) -> str:
    return "EVAL" if int(hashlib.sha256(f"{SPLIT_SEED}:{doc_id}".encode()).hexdigest()[:8], 16) % 10 < 4 else "DEV"


def documents(root=DEFAULT_ROOT):
    manifest = json.loads((Path(root) / "corpus-manifeste.json").read_text(encoding="utf-8"))["documents"]
    return [d for d in manifest if d["format"] == "pdf" and d["expected"] and d["source"] in ("ieb-v1", "synthetique-veriflow")]


def text_of(path):
    with pymupdf.open(path) as pdf:
        return "\n\n".join(page.get_text("text", sort=True) for page in pdf)


def evaluate(root=DEFAULT_ROOT, only=None):
    rows = []
    for d in documents(root):
        split = split_of(d["doc_id"])
        if only and split != only:
            continue
        text = text_of(Path(root) / d["chemin"])
        raw = extract_invoice_fields(text)
        guarded = verify_extraction_fields(raw, {"text": text, "ocr_pages": 0})  # sortie réelle de l'API sur un PDF natif
        for mode, got in (("raw", raw), ("guarded", guarded)):
            for key in d["expected"]["scored"]:
                if key not in CHAMPS:
                    continue
                value = got.get(CHAMPS[key])
                verdict = "abstention" if value is None else ("correct" if egal(key, d["expected"][key], value) else "wrong")
                rows.append({"doc_id": d["doc_id"], "source": d["source"], "split": split, "mode": mode, "field": key, "verdict": verdict,
                             "expected": d["expected"][key], "got": value})
    return rows


def summarise(rows):
    out = {}
    for split, mode in ((s, m) for s in ("DEV", "EVAL") for m in ("raw", "guarded")):
        part = [r for r in rows if r["split"] == split and r["mode"] == mode]
        if not part:
            continue
        by_field = {}
        for f in sorted({r["field"] for r in part}):
            fr = [r for r in part if r["field"] == f]
            c = collections.Counter(r["verdict"] for r in fr)
            by_field[f] = {k: c.get(k, 0) for k in ("correct", "wrong", "abstention")} | {"n": len(fr)}
        c = collections.Counter(r["verdict"] for r in part)
        out[f"{split}-{mode}"] = {"documents": len({r["doc_id"] for r in part}), "fields": len(part),
                      **{k: round(c.get(k, 0) / len(part), 3) for k in ("correct", "wrong", "abstention")}, "by_field": by_field}
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=("DEV", "EVAL"))
    ap.add_argument("--rows-out", type=Path)
    ap.add_argument("--summary-out", type=Path)
    a = ap.parse_args()
    rows = evaluate(only=a.only)
    summary = summarise(rows)
    if a.rows_out:
        a.rows_out.write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    if a.summary_out:
        a.summary_out.write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
