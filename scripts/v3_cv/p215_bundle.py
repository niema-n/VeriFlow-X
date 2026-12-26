"""Self-contained P2.15 package: extended real data (TRAIN/VAL documents on five backgrounds), distractor bank,
synthetic replay, P2.10 weights and the frozen P2.14 candidate as warm start. DEV rows and DEV documents are absent."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import zipfile

import cv2
import numpy as np

from scripts.v3_cv.p212_public_v2 import CORPUS, META, rasterize
from scripts.v3_cv.p215_prepare import BASE, CORPUS15

LOCAL = Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-P215"
SYN = Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-P210-local"
CAMPAIGN = Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-P214" / "extract" / "campaign"
SCRIPTS = ("unet.py", "export_onnx.py", "p213_data.py", "p213_train.py", "p215_data.py", "p215_run.py", "p215_progressive.py", "p215_local_probe.py", "p215_config.json")
DEV_DOCS = ("datasheet004", "letter001", "magazine005", "paper004", "patent001", "tax004")
SCALE = 0.5


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def build(dest=LOCAL / "package"):
    dest = Path(dest)
    if dest.exists():
        raise FileExistsError(dest)
    for sub in ("public/frames", "public/page_masks", "public/negatives", "distractors", "synthetic", "p213/reference", "p215/reference", "scripts/v3_cv"):
        (dest / sub).mkdir(parents=True)
    manifest = json.loads((META / "manifest-p215.json").read_text(encoding="utf-8"))
    rows = []
    for r in manifest["frames"]:
        if r["split"] not in ("TRAIN", "VAL"):
            raise RuntimeError("DEV/other row in the P2.15 manifest")
        src = CORPUS15 if r.get("origin") == "p215_off_diagonal_pair" else CORPUS
        name = Path(r["image"]).name
        row = {k: r[k] for k in ("id", "split", "positive", "source_id", "provenance_group", "scenario_candidate", "background") if k in r}
        if r["positive"]:
            img = cv2.resize(cv2.imread(str(src / r["image"])), None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_AREA)
            h, w = img.shape[:2]
            quad = np.asarray(r["annotation"]["corners_tl_tr_br_bl"]) * SCALE
            cv2.imwrite(str(dest / "public/frames" / name), img)
            cv2.imwrite(str(dest / "public/page_masks" / name), rasterize(quad, h, w))
            row.update({"image": f"frames/{name}", "mask": f"page_masks/{name}", "width": w, "height": h,
                        "image_sha256": sha(dest / "public/frames" / name), "mask_sha256": sha(dest / "public/page_masks" / name)})
        else:
            shutil.copyfile(src / r["image"], dest / "public/negatives" / name)
            row.update({"image": f"negatives/{name}", "image_sha256": sha(dest / "public/negatives" / name), "width": r["width"], "height": r["height"]})
        rows.append(row)
    (dest / "public/manifest-p215.json").write_text(json.dumps({"schema": "P215-package-manifest", "downscale": SCALE, "frames": rows}, indent=1), encoding="utf-8")
    shutil.copyfile(META / "exclusions-v2.json", dest / "public/exclusions-v2.json")
    for f in (CORPUS15 / "distractors").iterdir():
        shutil.copyfile(f, dest / "distractors" / f.name)
    for f in (SYN / "p210/train").iterdir():
        shutil.copyfile(f, dest / "synthetic" / f.name)
    shutil.copyfile(SYN / "P210-results/unet-p210.pt", dest / "p213/reference/unet-p210.pt")
    shutil.copyfile(CAMPAIGN / "T2-seed2613/best_candidate.pt", dest / "p215/reference/T2-seed2613-best_candidate.pt")
    for s in SCRIPTS:
        shutil.copyfile(Path(__file__).parent / s, dest / "scripts/v3_cv" / s)
    (dest / "scripts/__init__.py").write_text("", encoding="utf-8")
    bad = [str(p) for p in dest.rglob("*") if p.is_file() and any(d in p.name for d in DEV_DOCS)]
    if bad:
        raise RuntimeError(f"DEV document files in the package: {bad[:3]}")
    files = {str(f.relative_to(dest)).replace("\\", "/"): sha(f) for f in sorted(dest.rglob("*")) if f.is_file()}
    (dest / "SHA256.json").write_text(json.dumps(files, indent=1), encoding="utf-8")
    pos = [r for r in rows if r["positive"]]
    return {"files": len(files), "positives": len(pos), "negatives": len(rows) - len(pos),
            "train_positives_by_background": {b[-2:]: sum(r["background"] == b for r in pos if r["split"] == "TRAIN") for b in sorted({r["background"] for r in pos})},
            "val_positives_by_background": {b[-2:]: sum(r["background"] == b for r in pos if r["split"] == "VAL") for b in sorted({r["background"] for r in pos})}}


def make_zip(package=LOCAL / "package", archive=LOCAL / "P215-colab-input.zip"):
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for f in sorted(Path(package).rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, f.relative_to(package))
    return {"zip": str(archive), "bytes": Path(archive).stat().st_size, "sha256": sha(archive)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=("package", "zip"))
    print(json.dumps(build() if ap.parse_args().stage == "package" else make_zip(), indent=1))
