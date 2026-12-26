"""VAL-only baseline (OpenCV, U-Net P2.8, U-Net P2.10) under four input geometries.

Refuses every split except VAL: DEV is scored once, at the P2.14 gate. Masks come either
from the human-reviewed CVAT polygons (`--review-xml`, the only mode the gate accepts) or,
for a clearly labelled preliminary run, from the unreviewed official quadrilaterals
(`--preliminary`). Run with an interpreter that has torch and onnxruntime.
"""

import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import cv2
import numpy as np
import torch

from scripts.v3_cv.baseline import detect, order_corners
from scripts.v3_cv.compare import contour_precision, corners_from_mask
from scripts.v3_cv.p212_parity import MODELS, sha
from scripts.v3_cv.p212_preprocess_diagnostic import prepare, restore
from scripts.v3_cv.p212_public_v2 import META, CORPUS, rasterize
from scripts.v3_cv.unet import MobileSmallUNet

THRESHOLDS = {"iou": 0.85, "dice": 0.92, "recall": 0.95, "contour": 0.90, "fp_rate": 0.02}  # frozen P2.5 values
GEOMETRIES = ("stretch_square", "pad_top_left", "pad_center", "rectangular")
BOOTSTRAPS, SEED = 10000, 20261222


def reviewed_polygons(xml_path):
    out = {}
    for image in ET.parse(xml_path).getroot().findall("./image"):
        pages = [np.array([[float(v) for v in p.split(",")] for p in e.get("points").split(";")], np.float32)
                 for e in image.findall("polygon") if e.get("label") == "document_page_extent"]
        out[image.get("name")] = pages
    return out


def torch_mask(model, image, geometry):
    height, width = image.shape[:2]
    if geometry == "rectangular":
        scale = 512 / max(height, width)
        resized = cv2.resize(image, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
        tensor = torch.from_numpy(cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).copy()).permute(2, 0, 1)[None].float() / 255
        with torch.inference_mode():
            logits = model(tensor)[0, 0].numpy()
        return cv2.resize((logits > 0).astype(np.uint8), (width, height), interpolation=cv2.INTER_NEAREST) > 0
    tensor, region = prepare(image, geometry)
    with torch.inference_mode():
        logits = model(torch.from_numpy(tensor.copy()))[0, 0].numpy()
    return restore(logits, region, image.shape[:2]) > 0


def opencv_mask(image):
    height, width = image.shape[:2]
    scale = 512 / max(height, width)
    small = cv2.resize(image, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
    detection = detect(small)
    if detection is None:
        return np.zeros((height, width), bool)
    return cv2.resize(detection.mask, (width, height), interpolation=cv2.INTER_NEAREST) > 0


def frame_metrics(mask, truth, truth_corners):
    inter = int((mask & truth).sum())
    pred, exp = int(mask.sum()), int(truth.sum())
    corners = corners_from_mask(mask.astype(np.uint8))
    return {"iou": inter / (pred + exp - inter) if pred + exp - inter else 0.0, "dice": 2 * inter / (pred + exp) if pred + exp else 0.0,
            "recall": inter / exp, "contour": contour_precision(mask.astype(np.uint8), truth.astype(np.uint8)),
            "detected": corners is not None,
            "corner_error_px": float(np.linalg.norm(order_corners(corners) - truth_corners, axis=1).mean())
            if corners is not None else None}


def bootstrap(per_document, metric, rng):
    """Document-level bootstrap of the mean of per-document means."""
    docs = sorted(per_document)
    values = np.array([np.mean([f[metric] for f in per_document[d]]) for d in docs])
    draws = rng.integers(0, len(docs), (BOOTSTRAPS, len(docs)))
    means = values[draws].mean(axis=1)
    return float(values.mean()), [float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))]


def run(manifest_path, corpus, review_xml=None, preliminary=False, output=None):
    if bool(review_xml) == bool(preliminary):
        raise ValueError("give exactly one of --review-xml or --preliminary")
    torch.set_num_threads(2)
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    rows = [r for r in manifest["frames"] if r["split"] == "VAL"]  # the only split this tool will ever read
    reviewed = reviewed_polygons(review_xml) if review_xml else None
    models = {}
    for name, (checkpoint, _) in MODELS.items():
        model = MobileSmallUNet().eval()
        model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
        models[name] = model
    methods = {"opencv": None, **{f"{m}|{g}": (models[m], g) for m in models for g in GEOMETRIES}}
    per_method = {k: {"positives": {}, "negative_detections": 0, "negatives": 0} for k in methods}
    skipped = []
    for r in rows:
        image = cv2.imread(str(Path(corpus) / r["image"]))
        if r["positive"]:
            if reviewed is not None:
                polygons = reviewed.get(Path(r["image"]).name, [])
                if len(polygons) != 1:
                    skipped.append(r["id"])
                    continue
                corners = polygons[0][:4] if len(polygons[0]) == 4 else cv2.boxPoints(cv2.minAreaRect(polygons[0]))
                truth = np.zeros(image.shape[:2], np.uint8)
                cv2.fillPoly(truth, [np.rint(polygons[0]).astype(np.int32)], 255)
                truth, truth_corners = truth > 0, order_corners(np.asarray(corners, np.float32))
            else:
                quad = np.asarray(r["annotation"]["corners_tl_tr_br_bl"], np.float32)
                truth, truth_corners = rasterize(quad, r["height"], r["width"]) > 0, quad
        for key, spec in methods.items():
            mask = opencv_mask(image) if spec is None else torch_mask(spec[0], image, spec[1])
            if r["positive"]:
                per_method[key]["positives"].setdefault(r["source_id"], []).append(frame_metrics(mask, truth, truth_corners))
            else:
                per_method[key]["negatives"] += 1
                per_method[key]["negative_detections"] += corners_from_mask(mask.astype(np.uint8)) is not None
    rng = np.random.default_rng(SEED)
    report_methods = {}
    for key, data in per_method.items():
        docs = data["positives"]
        entry = {"documents": len(docs), "positive_frames": sum(len(v) for v in docs.values()),
                 "negatives": data["negatives"], "negative_false_positives": data["negative_detections"]}
        for metric in ("iou", "dice", "recall", "contour"):
            mean, ci = bootstrap(docs, metric, rng)
            entry[metric] = {"mean": mean, "ci95": ci, "threshold": THRESHOLDS[metric],
                             "fails_with_ci_below": ci[1] < THRESHOLDS[metric]}
        report_methods[key] = entry
    best = max(report_methods, key=lambda k: report_methods[k]["iou"]["mean"])
    unet_keys = [k for k in report_methods if k != "opencv"]
    best_unet = max(unet_keys, key=lambda k: report_methods[k]["iou"]["mean"])
    fails = lambda k: [m for m in ("iou", "dice", "recall", "contour") if report_methods[k][m]["fails_with_ci_below"]]
    report = {"scope": "VAL only; DEV never read", "mask_source": "human-reviewed CVAT polygons" if reviewed else
              "UNREVIEWED official quadrilaterals (preliminary, not valid for the gate)",
              "manifest_sha256": sha(manifest_path), "thresholds_frozen_p25": THRESHOLDS, "skipped_ids": skipped,
              "bootstrap": {"unit": "physical document", "resamples": BOOTSTRAPS, "seed": SEED},
              "methods": report_methods, "best_overall": best, "best_unet": best_unet,
              "dev_scored": False, "fp_rate_note": "negatives too few to test the 2% false-positive criterion"}
    if reviewed is not None:
        report.update({"headroom_confirmed": bool(fails(best)), "persists_under_best_preprocessing": bool(fails(best_unet)),
                       "summary": {"best_overall": best, "failed_thresholds": fails(best), "best_unet": best_unet,
                                   "best_unet_failed_thresholds": fails(best_unet)}})
    if output:
        Path(output).write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=META / "manifest-v2.json")
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    parser.add_argument("--review-xml", type=Path)
    parser.add_argument("--preliminary", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args()
    out = run(a.manifest, a.corpus, a.review_xml, a.preliminary, a.output)
    print(json.dumps({k: (v if k != "methods" else {m: {x: (y["mean"] if isinstance(y, dict) else y) for x, y in e.items()}
                                                    for m, e in v.items()}) for k, v in out.items()}, indent=1))
