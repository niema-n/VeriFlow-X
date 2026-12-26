"""Small external proxy comparison; never changes P2.5 thresholds or frozen DEV."""

import argparse
from math import ceil
import json
from pathlib import Path
import statistics
from time import perf_counter

import cv2
import numpy as np
import onnxruntime as ort
import psutil

from scripts.v3_cv.baseline import detect, order_corners
from scripts.v3_cv.p212_corpus import sha
from scripts.v3_cv.p212_public_proxy import ROOT, validate_manifest


def resize_for_frozen_baseline(image):
    height, width = image.shape[:2]
    scale = 512 / max(height, width)
    return cv2.resize(image, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA), scale


def opencv_mask(image):
    small, scale = resize_for_frozen_baseline(image)
    found = detect(small)
    mask = (cv2.resize(found.mask, (image.shape[1], image.shape[0]), interpolation=cv2.INTER_NEAREST)
            if found is not None else np.zeros(image.shape[:2], np.uint8))
    corners = order_corners(found.corners / scale) if found is not None else None
    return mask.astype(np.uint8), corners


def onnx_mask(session, image):
    small, _ = resize_for_frozen_baseline(image)
    height, width = small.shape[:2]
    square = np.zeros((512, 512, 3), np.uint8)
    square[:height, :width] = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    tensor = np.ascontiguousarray(square.transpose(2, 0, 1)[None]).astype(np.float32) / 255
    logits = session.run(None, {session.get_inputs()[0].name: tensor})[0][0, 0]
    small_mask = (logits[:height, :width] > 0).astype(np.uint8)
    mask = cv2.resize(small_mask, (image.shape[1], image.shape[0]), interpolation=cv2.INTER_NEAREST)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    corners = None
    if contours:
        contour = max(contours, key=cv2.contourArea)
        if cv2.contourArea(contour) >= .08 * mask.size:
            corners = order_corners(cv2.boxPoints(cv2.minAreaRect(contour)))
    return mask, corners


def boundary_precision(mask, truth):
    factor = 512 / max(truth.shape)
    size = (round(truth.shape[1] * factor), round(truth.shape[0] * factor))
    predicted = cv2.resize(mask, size, interpolation=cv2.INTER_NEAREST)
    expected = cv2.resize(truth, size, interpolation=cv2.INTER_NEAREST)
    kernel = np.ones((3, 3), np.uint8)
    edge = predicted - cv2.erode(predicted, kernel)
    count = np.count_nonzero(edge)
    if not count:
        return 0.0
    expected_edge = expected - cv2.erode(expected, kernel)
    tolerance = cv2.dilate(expected_edge, np.ones((7, 7), np.uint8))
    return float(np.count_nonzero((edge > 0) & (tolerance > 0)) / count)


def score(mask, corners, row, root, latency):
    result = {"id": row["id"], "split": row["split"], "scenario": row["scenario_candidate"],
              "positive": row["positive"], "detected": corners is not None,
              "predicted_pixels": int(np.count_nonzero(mask)), "latency_ms": latency * 1000}
    if not row["positive"]:
        result["false_positive_candidate"] = corners is not None
        return result
    truth = (cv2.imread(str(root / row["mask"]), cv2.IMREAD_GRAYSCALE) > 0).astype(np.uint8)
    pred = (mask > 0).astype(np.uint8)
    intersection = int(np.count_nonzero(pred & truth))
    predicted = int(np.count_nonzero(pred))
    expected = int(np.count_nonzero(truth))
    result.update(iou=intersection / (predicted + expected - intersection),
                  dice=2 * intersection / (predicted + expected),
                  precision=intersection / predicted if predicted else 0.0,
                  recall=intersection / expected,
                  contour_precision_3px=boundary_precision(pred, truth),
                  corner_error_px=float(np.linalg.norm(order_corners(corners) -
                                                        order_corners(row["annotation"]["corners_tl_tr_br_bl"]),
                                                        axis=1).mean()) if corners is not None else None)
    return result


def summarize(rows):
    pos = [row for row in rows if row["positive"]]
    neg = [row for row in rows if not row["positive"]]
    times = sorted(row["latency_ms"] for row in rows)
    return {"frames": len(rows), "positive": len(pos), "negative": len(neg),
            "positive_coverage": sum(x["detected"] for x in pos) / len(pos) if pos else None,
            "iou": statistics.mean(x["iou"] for x in pos) if pos else None,
            "dice": statistics.mean(x["dice"] for x in pos) if pos else None,
            "precision": statistics.mean(x["precision"] for x in pos) if pos else None,
            "recall": statistics.mean(x["recall"] for x in pos) if pos else None,
            "contour_precision_3px": statistics.mean(x["contour_precision_3px"] for x in pos) if pos else None,
            "corner_error_px_detected": statistics.mean(x["corner_error_px"] for x in pos if x["corner_error_px"] is not None)
            if any(x["corner_error_px"] is not None for x in pos) else None,
            "negative_false_positive_candidate_rate": sum(x["false_positive_candidate"] for x in neg) / len(neg) if neg else None,
            "latency_median_ms": statistics.median(times), "latency_p95_ms": times[ceil(.95 * len(times)) - 1]}


def compare(root=ROOT):
    root = Path(root)
    proof = validate_manifest(root)
    manifest = json.loads((root / "manifest-v1.json").read_text(encoding="utf-8"))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    sessions = {name: ort.InferenceSession(str(root / "models_experimental" / f"{name}-512.onnx"),
                                           sess_options=opts, providers=["CPUExecutionProvider"])
                for name in ("unet-p28", "unet-p210")}
    process = psutil.Process()
    peak = process.memory_info().rss
    rows = {name: [] for name in ("opencv", "unet-p28", "unet-p210")}
    for row in manifest["frames"]:
        image = cv2.imread(str(root / row["image"]))
        for name in rows:
            started = perf_counter()
            mask, corners = opencv_mask(image) if name == "opencv" else onnx_mask(sessions[name], image)
            elapsed = perf_counter() - started
            rows[name].append(score(mask, corners, row, root, elapsed))
            peak = max(peak, process.memory_info().rss)
    report = {"scope": "public proxy exploratory, source annotations unreviewed; no threshold optimization",
              "manifest_sha256": proof["manifest_sha256"], "runtime": {"opencv": cv2.__version__, "onnxruntime": ort.__version__,
                                                             "threads": 2, "process_peak_rss_bytes": peak},
              "input_long_side": 512, "onnx_preprocessing": "aspect-preserving resize, black pad bottom/right to 512 square",
              "model_sha256": {name: sha(root / "models_experimental" / f"{name}-512.onnx") for name in sessions},
              "models": {name: {"summary": summarize(items),
                                "dev_only": summarize([x for x in items if x["split"] == "DEV"]),
                                "rows": items} for name, items in rows.items()}}
    path = root / "exploratory-comparison.json"
    if path.exists():
        raise FileExistsError(path)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return {"report": str(path), "summaries": {name: entry["summary"] for name, entry in report["models"].items()},
            "peak_rss_bytes": peak}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    print(json.dumps(compare(args.root), indent=2))


if __name__ == "__main__":
    main()
