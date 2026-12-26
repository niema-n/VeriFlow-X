"""P2.14 deliverables from the evidence JSON: comparison CSV, robustness breakdown, segmentation captures."""

import csv
import json
import os
from pathlib import Path

import cv2
import numpy as np

from scripts.v3_cv.p214_qualify import CAMPAIGN, OnnxModel, load, META, CORPUS, manifest_rows, THRESHOLDS

CAPTURES = META / "p214-captures"


def comparison_csv():
    val, dev = load("p214-val-evaluation.json"), load("p214-dev-evaluation.json")
    rows = []
    for split, runs in (("VAL", {**{k: v["aggregate"] for k, v in val["runs"].items()}, **{k: v["aggregate"] for k, v in val["references"].items()}}),
                        ("DEV_public", {k: v["aggregate"] for k, v in dev["public_dev"].items()})):
        for name, a in runs.items():
            rows.append({"partition": split, "method": name, **{m: round(a["mean"][m], 4) for m in ("iou", "dice", "recall", "precision", "contour")},
                         "coverage": round(a["coverage"], 3), "negatives": a["negatives"], "false_positives": a["false_positives"],
                         "corner_error_px_mean": None if a["corner_error_px_mean"] is None else round(a["corner_error_px_mean"], 1),
                         "corner_error_px_median": None if a["corner_error_px_median"] is None else round(a["corner_error_px_median"], 1)})
    for corpus, d in dev["synthetic_dev"].items():
        c = d["candidate_summary"]
        rows.append({"partition": f"DEV_synthetic_{corpus}", "method": "candidate_T2-2613_onnx_pad_top_left", "iou": round(c["iou"], 4), "dice": round(c["dice"], 4),
                     "recall": round(c["recall"], 4), "precision": None, "contour": round(c["contour_precision_3px"], 4), "coverage": round(c["positive_coverage"], 3),
                     "negatives": c["negative_frames"], "false_positives": round(c["negative_false_positive_rate"] * c["negative_frames"]),
                     "corner_error_px_mean": round(c["corner_error_px"], 1), "corner_error_px_median": None})
        for k, s in d["stored_p210_reference"].items():
            rows.append({"partition": f"DEV_synthetic_{corpus}", "method": f"{k}_stored_P2.10_run_rectangular_route", "iou": round(s["iou"], 4), "dice": round(s["dice"], 4),
                         "recall": round(s["recall"], 4), "precision": None, "contour": round(s["contour_precision_3px"], 4), "coverage": round(s["positive_coverage"], 3),
                         "negatives": s["negative_frames"], "false_positives": round(s["negative_false_positive_rate"] * s["negative_frames"]),
                         "corner_error_px_mean": None if s["corner_error_px"] is None else round(s["corner_error_px"], 1), "corner_error_px_median": None})
    with (META / "p214-comparison.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def captures():
    freeze = load("p214-candidate-freeze.json")
    dev = load("p214-dev-evaluation.json")["public_dev"]["candidate_onnx"]["rows"]
    onnx = OnnxModel(CAMPAIGN / freeze["candidate"] / freeze["onnx"])
    manifest = {r["id"]: r for r in manifest_rows("DEV")}
    pos = sorted([r for r in dev if r["positive"]], key=lambda r: r["iou"])
    neg = [r for r in dev if not r["positive"]]
    picks = [("echec", r) for r in pos[:4]] + [("reussite", r) for r in pos[-4:]] + [("negative", r) for r in neg[:4]]
    CAPTURES.mkdir(exist_ok=True)
    tiles = []
    for tag, r in picks:
        m = manifest[r["id"]]
        image = cv2.imread(str(CORPUS / m["image"]))
        pred = onnx.mask(image).astype(np.uint8)
        view = image.copy()
        if m["positive"]:
            truth = (cv2.imread(str(CORPUS / m["mask"]), cv2.IMREAD_GRAYSCALE) > 0).astype(np.uint8)
            cv2.drawContours(view, cv2.findContours(truth, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0], -1, (0, 255, 0), 4)
        cv2.drawContours(view, cv2.findContours(pred, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0], -1, (0, 0, 255), 4)
        label = f"{tag} {r['id'][-30:]} " + (f"IoU {r['iou']:.2f}" if m["positive"] else f"FP={r['fp']}")
        tile = cv2.resize(view, (640, 360))
        cv2.putText(tile, label, (4, 16), cv2.FONT_HERSHEY_SIMPLEX, .5, (255, 255, 255), 1, cv2.LINE_AA)
        tiles.append(tile)
    sheet = np.vstack([np.hstack(tiles[i:i + 4]) for i in range(0, 12, 4)])
    cv2.imwrite(str(CAPTURES / "dev-candidate-echecs-reussites-negatives.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
    # VAL strip
    val = load("p214-val-evaluation.json")["runs"][freeze["candidate"].replace("-seed", "-")]["rows"]
    vm = {r["id"]: r for r in manifest_rows("VAL")}
    vp = sorted([r for r in val if r["positive"]], key=lambda r: r["iou"])
    vt = []
    for tag, r in [("val-pire", vp[0]), ("val-pire", vp[1]), ("val-median", vp[len(vp) // 2]), ("val-meilleur", vp[-1])]:
        m = vm[r["id"]]
        image = cv2.imread(str(CORPUS / m["image"]))
        truth = (cv2.imread(str(CORPUS / m["mask"]), cv2.IMREAD_GRAYSCALE) > 0).astype(np.uint8)
        cv2.drawContours(image, cv2.findContours(truth, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0], -1, (0, 255, 0), 4)
        cv2.drawContours(image, cv2.findContours(onnx.mask(cv2.imread(str(CORPUS / m["image"]))).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0], -1, (0, 0, 255), 4)
        t = cv2.resize(image, (640, 360))
        cv2.putText(t, f"{tag} IoU {r['iou']:.2f}", (4, 16), cv2.FONT_HERSHEY_SIMPLEX, .5, (255, 255, 255), 1, cv2.LINE_AA)
        vt.append(t)
    cv2.imwrite(str(CAPTURES / "val-candidate.jpg"), np.hstack(vt), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return [str(p) for p in CAPTURES.iterdir()]


if __name__ == "__main__":
    print(comparison_csv(), captures())
