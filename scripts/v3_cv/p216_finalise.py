"""P2.16 finalisation: FP32 vs INT8 (static QDQ) of the FROZEN P2.14 candidate (existing ONNX files), 512/384/256 px, pad_top_left.

No training, no download, VAL only (never DEV/TEST). For every size: latency (median/p95, 2 and 4 threads), INT8 model size,
accuracy loss vs FP32 (IoU/Dice/recall/contour on VAL positives), false positives on VAL negatives (same rule as P2.14: a quadrilateral
is extracted from the mask), and MASK DIVERGENCE FP32 vs INT8 (pixel disagreement and mask IoU on every VAL frame).
Isolated RSS (fresh subprocess, one session, 10 frames) is measured for FP32 and INT8 of the frozen candidate.
Usage: python -m scripts.v3_cv.p216_finalise [--rss-child ONNX]"""
import argparse
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
from time import perf_counter

import cv2
import numpy as np

from scripts.v3_cv.p213_data import pad_top_left
from scripts.v3_cv.p214_qualify import CAMPAIGN, CORPUS, META, THRESHOLDS, exclusions, frame_row, manifest_rows, neg_row, sha
from scripts.v3_cv.p216_cpu_opt import SizedOnnx, WORK

SIZE = 512
FROZEN = "T2-seed2613"


def rss_child(path):
    import psutil
    m = SizedOnnx(path, SIZE, 2, "all")
    frames = [cv2.imread(str(CORPUS / r["image"])) for r in manifest_rows("VAL")[:10]]
    for f in frames:
        m.mask(f)
    print(json.dumps({"rss_bytes": psutil.Process().memory_info().rss}))


def rss_isolated(path):
    out = subprocess.run([sys.executable, "-m", "scripts.v3_cv.p216_finalise", "--rss-child", str(path)], capture_output=True, text=True, timeout=300)
    return json.loads(out.stdout.strip().splitlines()[-1])["rss_bytes"]


def lat(model, images):
    for _ in range(3):
        model.mask(images[0])
    xs = []
    for im in images:
        t0 = perf_counter()
        model.mask(im)
        xs.append(perf_counter() - t0)
    xs.sort()
    return {"median_s": statistics.median(xs), "p95_s": xs[math.ceil(.95 * len(xs)) - 1]}


def evaluate(models, rows):
    """Run every model once per frame and keep masks for divergence."""
    acc = {k: {"pos": [], "neg": []} for k in models}
    div = []
    for r in rows:
        image = cv2.imread(str(CORPUS / r["image"]))
        masks = {k: m.mask(image) for k, m in models.items()}
        if r["positive"]:
            truth = cv2.imread(str(CORPUS / r["mask"]), cv2.IMREAD_GRAYSCALE) > 0
            for k, m in masks.items():
                acc[k]["pos"].append(frame_row(m, truth, r["annotation"]["corners_tl_tr_br_bl"]))
        else:
            for k, m in masks.items():
                acc[k]["neg"].append({**neg_row(m), "area": float(m.mean())})
        a, b = masks["fp32"], masks["int8"]
        u = int((a | b).sum())
        div.append({"id": r["id"], "positive": r["positive"], "disagree_px_ratio": float((a ^ b).sum() / a.size),
                    "mask_iou": (int((a & b).sum()) / u) if u else 1.0})
    return acc, div


def mean(rows, key):
    return float(np.mean([x[key] for x in rows]))


def one(size, val, images):
    """FP32 and INT8 ONNX files already produced by the P2.16 study for the FROZEN candidate (no export, no quantisation, no download)."""
    fp, q8 = WORK / f"cand-{size}.onnx", WORK / f"cand-{size}-int8.onnx"
    out = {"size": size, "fp32_sha256": sha(fp), "int8_sha256": sha(q8), "fp32_bytes": Path(fp).stat().st_size, "int8_bytes": Path(q8).stat().st_size}
    for threads in (2, 4):
        out[f"latency_threads{threads}"] = {p: lat(SizedOnnx(f, size, threads, "all"), images) for p, f in (("fp32", fp), ("int8", q8))}
    models = {"fp32": SizedOnnx(fp, size, 2, "all"), "int8": SizedOnnx(q8, size, 2, "all")}
    acc, div = evaluate(models, val)
    for p in ("fp32", "int8"):
        pos, neg = acc[p]["pos"], acc[p]["neg"]
        out[p] = {**{k: mean(pos, k) for k in ("iou", "dice", "recall", "contour")}, "positives": len(pos), "negatives": len(neg),
                  "false_positives": int(sum(n["fp"] for n in neg)), "detected": int(sum(x["detected"] for x in pos))}
    out["loss_int8_minus_fp32"] = {k: out["int8"][k] - out["fp32"][k] for k in ("iou", "dice", "recall", "contour")}
    d = np.array([x["disagree_px_ratio"] for x in div]); mi = np.array([x["mask_iou"] for x in div if x["positive"]])
    out["mask_divergence"] = {"frames": len(div), "disagree_px_ratio_mean": float(d.mean()), "disagree_px_ratio_max": float(d.max()),
                              "mask_iou_fp32_vs_int8_mean_positives": float(mi.mean()), "mask_iou_min_positives": float(mi.min()),
                              "worst_frame": max(div, key=lambda x: x["disagree_px_ratio"])["id"]}
    th = THRESHOLDS
    for p in ("fp32", "int8"):
        out[f"{p}_meets_latency_thresholds_threads2"] = (out["latency_threads2"][p]["median_s"] <= th["latency_median_s"] and
                                                         out["latency_threads2"][p]["p95_s"] <= th["latency_p95_s"])
        out[f"{p}_passes_accuracy_thresholds_val"] = {k: out[p][k] >= th[k] for k in ("iou", "dice", "recall", "contour")}
    return out


def main():
    import csv
    gone = exclusions()
    val = [r for r in manifest_rows("VAL") if r["id"] not in gone]
    images = [cv2.imread(str(CORPUS / r["image"])) for r in val if r["positive"]][:40]
    ckpt = CAMPAIGN / FROZEN / "best_candidate.pt"
    res = {"scope": "VAL only (never DEV/TEST). Frozen candidate T2-seed2613 only: FP32/INT8 ONNX files of the P2.16 study (static INT8 QDQ calibrated on 40 TRAIN frames). "
                    "The other 7 campaign checkpoints are NOT quantised: `onnx` is not installed and nothing is downloaded.",
           "checkpoint_sha256": sha(ckpt), "val_frames": len(val), "thresholds": THRESHOLDS, "cpu": "10-core i7-1365U, ONNX Runtime CPU", "sizes": []}
    for size in (512, 384, 256):
        res["sizes"].append(one(size, val, images))
        print(size, "done", flush=True)
    res["rss_isolated_bytes_512"] = {"fp32": rss_isolated(WORK / "cand-512.onnx"), "int8": rss_isolated(WORK / "cand-512-int8.onnx")}
    (META / "p216-finalise.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    with open(META / "p216-finalise.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["size", "precision", "iou", "dice", "recall", "contour", "false_positives_val_neg", "median_s_2t", "p95_s_2t", "median_s_4t", "p95_s_4t",
                    "model_MB", "mask_iou_vs_fp32", "disagree_px_ratio_mean"])
        for m in res["sizes"]:
            for p in ("fp32", "int8"):
                w.writerow([m["size"], p, *(round(m[p][k], 4) for k in ("iou", "dice", "recall", "contour")), m[p]["false_positives"],
                            round(m["latency_threads2"][p]["median_s"], 4), round(m["latency_threads2"][p]["p95_s"], 4),
                            round(m["latency_threads4"][p]["median_s"], 4), round(m["latency_threads4"][p]["p95_s"], 4), round(m[f"{p}_bytes"] / 1e6, 2),
                            1.0 if p == "fp32" else round(m["mask_divergence"]["mask_iou_fp32_vs_int8_mean_positives"], 4),
                            0.0 if p == "fp32" else round(m["mask_divergence"]["disagree_px_ratio_mean"], 5)])
    print(json.dumps({"rss": res["rss_isolated_bytes_512"]}))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rss-child")
    a = ap.parse_args()
    rss_child(a.rss_child) if a.rss_child else main()
