"""P2.13 targeted diagnostic: synthetic TRAIN vs SmartDoc TRAIN distributions, the OpenCV zero on VAL,
and coherence of masks / geometry / metrics. TRAIN and VAL only: DEV and TEST are never opened and no
model is trained. Models are used only as diagnostic probes on VAL."""

import argparse
import json
import math
import os
from pathlib import Path

import cv2
import numpy as np
from scipy import stats

from scripts.v3_cv.baseline import detect
from scripts.v3_cv.p212_public_v2 import CORPUS, META, rasterize

SYN = Path(os.environ["LOCALAPPDATA"]) / "VeriFlowX-P210-local" / "p210" / "train"


def quad_from_mask(mask):
    contours, _ = cv2.findContours((mask > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    c = max(contours, key=cv2.contourArea)
    poly = cv2.approxPolyDP(c, 0.03 * cv2.arcLength(c, True), True)
    pts = poly[:, 0].astype(np.float32) if len(poly) == 4 else cv2.boxPoints(cv2.minAreaRect(c))
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1)[:, 0]
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]])  # tl tr br bl


def describe(image, mask, quad=None):
    h, w = mask.shape
    inside = mask > 0
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    quad = quad_from_mask(mask) if quad is None else np.asarray(quad, np.float32)
    n = lambda a, b: float(np.linalg.norm(a - b)) + 1e-6
    ring = cv2.dilate(mask, np.ones((41, 41), np.uint8)) > 0
    outside = ~cv2.dilate(mask, np.ones((15, 15), np.uint8)).astype(bool)
    small = cv2.resize(gray, (320, int(320 * h / w)))
    edges = cv2.Canny(small, 40, 120) > 0
    out_small = cv2.resize(outside.astype(np.uint8), (small.shape[1], small.shape[0]), interpolation=cv2.INTER_NEAREST) > 0
    hull = cv2.convexHull(cv2.findNonZero(inside.astype(np.uint8)))
    ring_band = ring & ~inside
    return {
        "width": w, "height": h, "area_share": float(inside.mean()),
        "persp_tb": abs(math.log(n(quad[0], quad[1]) / n(quad[3], quad[2]))), "persp_lr": abs(math.log(n(quad[0], quad[3]) / n(quad[1], quad[2]))),
        "gray_inside": float(gray[inside].mean()), "gray_outside": float(gray[~inside].mean()) if (~inside).any() else None,
        "page_contrast": float(abs(gray[inside].mean() - gray[ring_band].mean())) if ring_band.any() else None,
        "bg_edge_density": float(edges[out_small].mean()) if out_small.any() else None,
        "bg_gray_std": float(gray[outside].std()) if outside.any() else None,
        "solidity": float(inside.sum() / max(cv2.contourArea(hull), 1)),
        "cx": float(np.argwhere(inside)[:, 1].mean() / w), "cy": float(np.argwhere(inside)[:, 0].mean() / h)}


def summarize(rows):
    keys = [k for k in rows[0] if rows[0][k] is not None]
    out = {}
    for k in keys:
        v = np.array([r[k] for r in rows if r.get(k) is not None], float)
        out[k] = {"p10": float(np.quantile(v, .1)), "median": float(np.median(v)), "p90": float(np.quantile(v, .9))}
    return out


def distributions(meta=META):
    syn = json.loads((SYN / "manifest.json").read_text(encoding="utf-8"))
    pub = [r for r in json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))["frames"] if r["split"] == "TRAIN"]
    syn_rows, syn_by = [], {}
    for r in syn:
        if r["scenario"].startswith("negative"):
            continue
        img, mask = cv2.imread(str(SYN / r["image"])), cv2.imread(str(SYN / r["mask"]), cv2.IMREAD_GRAYSCALE)
        if not mask.any():
            continue
        d = describe(img, mask)
        syn_rows.append(d)
        syn_by.setdefault(r["scenario"], []).append(d)
    pub_rows = []
    for r in pub:
        if not r["positive"]:
            continue
        img = cv2.imread(str(CORPUS / r["image"]))
        mask = cv2.imread(str(CORPUS / r["mask"]), cv2.IMREAD_GRAYSCALE)
        pub_rows.append(describe(img, mask, r["annotation"]["corners_tl_tr_br_bl"]))
    ks = {k: {"statistic": float(stats.ks_2samp([r[k] for r in syn_rows if r[k] is not None], [r[k] for r in pub_rows if r[k] is not None]).statistic)}
          for k in syn_rows[0]}
    return {"synthetic": {"images": len(syn_rows), "summary": summarize(syn_rows)},
            "smartdoc_train": {"images": len(pub_rows), "summary": summarize(pub_rows)},
            "synthetic_by_scenario": {k: {"n": len(v), "area_share_median": float(np.median([x["area_share"] for x in v])),
                                          "solidity_median": float(np.median([x["solidity"] for x in v])),
                                          "gray_inside_median": float(np.median([x["gray_inside"] for x in v]))} for k, v in syn_by.items()},
            "ks_distance_synthetic_vs_smartdoc": ks,
            "negatives": {"synthetic_negative_images": sum(r["scenario"].startswith("negative") for r in syn),
                          "smartdoc_negative_images": sum(not r["positive"] for r in pub)}}


def opencv_cause(meta=META):
    """Instrumented replay of baseline.detect on VAL and on SmartDoc TRAIN frames (control)."""
    frames = [r for r in json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))["frames"] if r["positive"]]
    groups = {"VAL": [r for r in frames if r["split"] == "VAL"], "TRAIN_control": [r for r in frames if r["split"] == "TRAIN"][::8]}
    report = {}
    for name, rows in groups.items():
        counts = {"no_candidate_contour": 0, "area_gate": 0, "not_quadrilateral": 0, "detected": 0}
        ious, contrasts, auto_ious = [], [], []
        for r in rows:
            image = cv2.imread(str(CORPUS / r["image"]))
            truth = cv2.imread(str(CORPUS / r["mask"]), cv2.IMREAD_GRAYSCALE) > 0
            h, w = image.shape[:2]
            s = 512 / max(h, w)
            small = cv2.resize(image, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)
            gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
            truth_small = cv2.resize(truth.astype(np.uint8), (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_NEAREST) > 0
            ring = (cv2.dilate(truth_small.astype(np.uint8), np.ones((15, 15), np.uint8)) > 0) & ~truth_small
            contrasts.append(float(abs(gray[truth_small].mean() - gray[ring].mean())))
            for tag, bounds in (("fixed", (40, 120)), ("auto", None)):
                lo, hi = bounds or (0, 0)
                if bounds is None:
                    med = float(np.median(gray))
                    lo, hi = int(max(0, .66 * med * .35)), int(min(255, 1.33 * med * .35))
                edges = cv2.morphologyEx(cv2.Canny(gray, lo, hi), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
                contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
                reason = "no_candidate_contour"
                chosen = None
                for c in sorted(contours, key=cv2.contourArea, reverse=True)[:12]:
                    if not .08 <= cv2.contourArea(c) / (gray.shape[0] * gray.shape[1]) <= .92:
                        reason = "area_gate" if reason == "no_candidate_contour" else reason
                        continue
                    poly = cv2.approxPolyDP(c, .025 * cv2.arcLength(c, True), True)
                    if len(poly) == 4 and cv2.isContourConvex(poly):
                        chosen = poly
                        break
                    reason = "not_quadrilateral"
                if tag == "fixed":
                    counts["detected" if chosen is not None else reason] += 1
                mask = np.zeros(gray.shape, np.uint8)
                if chosen is not None:
                    cv2.fillConvexPoly(mask, chosen[:, 0], 1)
                inter = (mask > 0) & truth_small
                iou = inter.sum() / max(((mask > 0) | truth_small).sum(), 1)
                (ious if tag == "fixed" else auto_ious).append(float(iou))
        report[name] = {"frames": len(rows), "failure_reasons_fixed_canny_40_120": counts, "mean_iou_fixed": float(np.mean(ious)),
                        "mean_iou_adaptive_canny_diagnostic_only": float(np.mean(auto_ious)),
                        "median_page_vs_surround_contrast_gray_levels": float(np.median(contrasts))}
    return report


def coherence(meta=META):
    from scripts.v3_cv.p212_baseline_val import frame_metrics
    from scripts.v3_cv.p212_preprocess_diagnostic import prepare, restore
    rows = [r for r in json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))["frames"] if r["positive"] and r["split"] in ("VAL", "TRAIN")][::6]
    roundtrip, sym = [], []
    for r in rows:
        truth = cv2.imread(str(CORPUS / r["mask"]), cv2.IMREAD_GRAYSCALE) > 0
        image = cv2.imread(str(CORPUS / r["image"]))
        _, region = prepare(image, "pad_top_left")
        x, y, w, h = region
        padded = np.zeros((512, 512), np.float32)
        padded[y:y + h, x:x + w] = (cv2.resize(truth.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST) > 0) * 2.0 - 1.0
        padded[padded == 0] = -1.0
        back = restore(padded, region, truth.shape) > 0
        roundtrip.append(float((back & truth).sum() / (back | truth).sum()))
        m = frame_metrics(truth, truth, np.array(r["annotation"]["corners_tl_tr_br_bl"], np.float32))
        sym.append(m["iou"])
    shifted = np.roll(truth, 30, axis=1)
    return {"pad_top_left_mask_roundtrip_iou": {"min": min(roundtrip), "mean": float(np.mean(roundtrip)), "n": len(rows)},
            "metric_identity_iou_min": min(sym),
            "metric_sanity_shifted_mask_iou": frame_metrics(shifted, truth, np.zeros((4, 2), np.float32))["iou"],
            "mask_equals_official_quad_on_all_train_val": all(
                np.array_equal(cv2.imread(str(CORPUS / q["mask"]), cv2.IMREAD_GRAYSCALE),
                               rasterize(q["annotation"]["corners_tl_tr_br_bl"], q["height"], q["width"]))
                for q in [r for r in json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))["frames"]
                          if r["positive"] and r["split"] in ("VAL", "TRAIN")])}


def unet_failure_mode(meta=META):
    """VAL probe: precision/recall, predicted-to-true area ratio and a scale oracle (crop that gives the page
    the median synthetic share). Diagnostic only; the oracle uses VAL ground truth and is never a method."""
    import torch
    from scripts.v3_cv.p212_baseline_val import torch_mask
    from scripts.v3_cv.p212_parity import MODELS
    from scripts.v3_cv.unet import MobileSmallUNet
    target = None
    syn = json.loads((SYN / "manifest.json").read_text(encoding="utf-8"))
    shares = [(cv2.imread(str(SYN / r["mask"]), cv2.IMREAD_GRAYSCALE) > 0).mean() for r in syn[::10] if not r["scenario"].startswith("negative")]
    target = float(np.median([s for s in shares if s > 0]))
    rows = [r for r in json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))["frames"] if r["positive"] and r["split"] == "VAL"]
    torch.set_num_threads(2)
    out = {"target_page_share_from_synthetic_median": target}
    for name, (ckpt, _) in MODELS.items():
        model = MobileSmallUNet().eval()
        model.load_state_dict(torch.load(ckpt, map_location="cpu", weights_only=True))
        base, oracle = [], []
        for r in rows:
            image = cv2.imread(str(CORPUS / r["image"]))
            truth = cv2.imread(str(CORPUS / r["mask"]), cv2.IMREAD_GRAYSCALE) > 0
            for bucket, (img, tr) in ((base, (image, truth)), (oracle, crop_to_share(image, truth, target))):
                pred = torch_mask(model, img, "pad_top_left")
                inter = int((pred & tr).sum())
                bucket.append({"iou": inter / max(int((pred | tr).sum()), 1), "precision": inter / max(int(pred.sum()), 1),
                               "recall": inter / int(tr.sum()), "area_ratio": float(pred.sum() / tr.sum())})
        agg = lambda b: {k: float(np.mean([x[k] for x in b])) for k in b[0]}
        out[name] = {"full_frame": agg(base), "scale_oracle_crop": agg(oracle)}
    return out


def crop_to_share(image, truth, share):
    h, w = truth.shape
    ys, xs = np.nonzero(truth)
    cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
    side_area = truth.sum() / share
    cw = int(min(w, math.sqrt(side_area * (w / h))))
    ch = int(min(h, cw * h / w))
    x0 = int(np.clip(cx - cw / 2, 0, w - cw))
    y0 = int(np.clip(cy - ch / 2, 0, h - ch))
    return image[y0:y0 + ch, x0:x0 + cw], truth[y0:y0 + ch, x0:x0 + cw]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=META / "p213-diagnostic.json")
    a = ap.parse_args()
    report = {"scope": "TRAIN and VAL only; DEV/TEST never opened; no training", "distributions": distributions(),
              "opencv_zero_on_val": opencv_cause(), "coherence": coherence(), "unet_failure_mode_on_val": unet_failure_mode()}
    a.output.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "distributions"}, indent=1))
    d = report["distributions"]
    for k in ("area_share", "persp_tb", "gray_inside", "page_contrast", "bg_edge_density", "solidity", "width"):
        print(k.ljust(16), "syn", {x: round(y, 3) for x, y in d["synthetic"]["summary"][k].items()},
              "| smartdoc", {x: round(y, 3) for x, y in d["smartdoc_train"]["summary"][k].items()},
              "| KS", round(d["ks_distance_synthetic_vs_smartdoc"][k]["statistic"], 2))
