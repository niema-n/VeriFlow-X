"""Build the self-contained P2.13 data package (and ZIP) outside OneDrive. DEV and TEST are never copied."""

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

LOCAL = Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-P213"
SYN = Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-P210-local" / "p210"
SCRIPTS = ("unet.py", "export_onnx.py", "p213_data.py", "p213_train.py", "p213_run.py", "p213_config.json")
SCALE = 0.5  # 1920x1080 -> 960x540 (INTER_AREA); masks re-rasterised from the scaled official quadrilaterals


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(destination=LOCAL / "package"):
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    manifest = json.loads((META / "manifest-v2.json").read_text(encoding="utf-8"))
    gone = {e["id"] for e in json.loads((META / "exclusions-v2.json").read_text(encoding="utf-8"))["excluded"]}
    for sub in ("public/frames", "public/page_masks", "public/negatives", "synthetic", "p213/reference", "scripts/v3_cv"):
        (destination / sub).mkdir(parents=True)
    rows = []
    for r in manifest["frames"]:
        if r["split"] not in ("TRAIN", "VAL") or r["id"] in gone:
            continue  # DEV rows are not even read into the package manifest
        row = {k: r[k] for k in ("id", "split", "positive", "source_id", "provenance_group", "scenario_candidate", "background", "image_sha256") if k in r}
        row["source_image_sha256"] = r["image_sha256"]
        if r["positive"]:
            image = cv2.resize(cv2.imread(str(CORPUS / r["image"])), None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_AREA)
            h, w = image.shape[:2]
            quad = np.asarray(r["annotation"]["corners_tl_tr_br_bl"]) * SCALE
            name = Path(r["image"]).name
            cv2.imwrite(str(destination / "public/frames" / name), image)
            cv2.imwrite(str(destination / "public/page_masks" / name), rasterize(quad, h, w))
            row.update({"image": f"frames/{name}", "mask": f"page_masks/{name}", "width": w, "height": h,
                        "quadrilateral_scaled": quad.tolist(), "document_kind": r["document_kind"]})
            row["image_sha256"], row["mask_sha256"] = sha(destination / "public/frames" / name), sha(destination / "public/page_masks" / name)
        else:
            name = Path(r["image"]).name
            shutil.copyfile(CORPUS / r["image"], destination / "public/negatives" / name)
            row.update({"image": f"negatives/{name}", "width": r["width"], "height": r["height"], "license": r["license"], "author": r["author"],
                        "landing_url": r["license_evidence"]["landing_url"]})
        rows.append(row)
    (destination / "public/manifest-p213.json").write_text(json.dumps({"schema": "P213-package-manifest", "downscale": SCALE,
        "source_manifest_sha256": sha(META / "manifest-v2.json"), "frames": rows}, indent=1), encoding="utf-8")
    shutil.copyfile(META / "exclusions-v2.json", destination / "public/exclusions-v2.json")
    for f in (SYN / "train").iterdir():
        shutil.copyfile(f, destination / "synthetic" / f.name)
    shutil.copyfile(SYN.parent / "P210-results" / "unet-p210.pt", destination / "p213/reference/unet-p210.pt")
    for s in SCRIPTS:
        shutil.copyfile(Path(__file__).parent / s, destination / "scripts/v3_cv" / s)
    (destination / "scripts/__init__.py").write_text("", encoding="utf-8")
    leaks = [r for r in rows if r["split"] not in ("TRAIN", "VAL")]
    if leaks or any("background05" in f.name for f in (destination / "public").rglob("*")):
        raise RuntimeError("DEV content found in the package")
    files = {str(f.relative_to(destination)).replace("\\", "/"): sha(f) for f in sorted(destination.rglob("*")) if f.is_file()}
    (destination / "SHA256.json").write_text(json.dumps(files, indent=1), encoding="utf-8")
    (destination / "README.txt").write_text("P2.13 package. TRAIN + VAL (official quadrilaterals, downscaled x0.5) + synthetic TRAIN + P2.10 weights. "
                                            "No DEV, no TEST. See docs/v3/P213-diagnostic-et-preparation.md.\n", encoding="utf-8")
    return {"files": len(files), "public_rows": len(rows), "train": sum(r["split"] == "TRAIN" for r in rows),
            "val": sum(r["split"] == "VAL" for r in rows)}


def make_zip(package=LOCAL / "package", archive=LOCAL / "P213-colab-input.zip"):
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for f in sorted(Path(package).rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(package))
    return {"zip": str(archive), "bytes": Path(archive).stat().st_size, "sha256": sha(archive)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=("package", "zip"))
    a = ap.parse_args()
    print(json.dumps(build() if a.stage == "package" else make_zip(), indent=1))
