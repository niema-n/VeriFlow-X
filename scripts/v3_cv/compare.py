"""Evaluate a trained U-Net on the frozen P2.5 DEV videos."""

import argparse
import hashlib
import json
from math import ceil
from pathlib import Path
import statistics
from time import perf_counter

import cv2
import numpy as np
import psutil
import torch

from scripts.v3_cv.baseline import CaptureSelector, Detection, detect, order_corners
from scripts.v3_cv.p25 import render
from scripts.v3_cv.synthetic import partition
from scripts.v3_cv.unet import MobileSmallUNet
from scripts.v3_cv.video import inspect_video


def infer(model, image, size=512):
    height, width = image.shape[:2]
    scale = size / max(height, width)
    resized = cv2.resize(image, (round(width * scale), round(height * scale)),
                         interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
    tensor = torch.from_numpy(rgb.copy()).permute(2, 0, 1).unsqueeze(0).float() / 255
    with torch.inference_mode():
        logits = model(tensor)[0, 0].numpy()
    mask = cv2.resize((logits > 0).astype(np.uint8), (width, height), interpolation=cv2.INTER_NEAREST)
    return mask


def corners_from_mask(mask):
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    contour = max(contours, key=cv2.contourArea)
    if cv2.contourArea(contour) < .08 * mask.size:
        return None
    return order_corners(cv2.boxPoints(cv2.minAreaRect(contour)))


def contour_precision(mask, truth):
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


def compare(checkpoint, dev, destination):
    torch.set_num_threads(2)
    model = MobileSmallUNet().eval()
    model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
    manifest = json.loads((dev / "manifest.json").read_text(encoding="utf-8"))
    baseline = json.loads((dev / "evaluation.json").read_text(encoding="utf-8"))
    if baseline["scope"] != "P2.5 DEV synthetic":
        raise ValueError("Campagne P2.5 attendue")
    rows = []
    baseline_rows = []
    peak = psutil.Process().memory_info().rss
    for item in manifest:
        if item["split"] != "DEV" or partition(item["source_id"]) != "DEV":
            raise ValueError("Partition invalide")
        video = dev / item["video"]
        if video.name != item["video"] or hashlib.sha256(video.read_bytes()).hexdigest() != item["video_sha256"]:
            raise ValueError("Vidéo DEV modifiée")
        frames, _ = inspect_video(video)
        opencv_selector = CaptureSelector()
        unet_selector = CaptureSelector()
        for frame in frames:
            _, truth, true_corners = render(item["source_id"], item["scenario"], frame.index)
            if hashlib.sha256(truth.tobytes()).hexdigest() != item["frames"][frame.index]["mask_sha256"]:
                raise ValueError("Masque DEV modifié")
            height, width = frame.image.shape[:2]
            scale = 512 / max(height, width)
            resized = cv2.resize(frame.image, (round(width * scale), round(height * scale)),
                                 interpolation=cv2.INTER_AREA)
            baseline_started = perf_counter()
            baseline_detection = detect(resized)
            baseline_elapsed = perf_counter() - baseline_started
            baseline_mask = (cv2.resize(baseline_detection.mask, (width, height),
                                        interpolation=cv2.INTER_NEAREST) if baseline_detection is not None
                             else np.zeros_like(truth))
            if baseline_detection is not None:
                baseline_corners = order_corners(baseline_detection.corners / scale)
                opencv_selector.update(frame, Detection(baseline_corners, baseline_mask,
                                                        float(baseline_mask.mean())))
            base_intersection = np.count_nonzero(baseline_mask & truth)
            base_predicted = np.count_nonzero(baseline_mask)
            expected = np.count_nonzero(truth)
            baseline_rows.append(dict(source_id=item["source_id"], scenario=item["scenario"], index=frame.index,
                                      positive=true_corners is not None,
                                      detected=baseline_detection is not None,
                                      iou=base_intersection / (base_predicted + expected - base_intersection)
                                      if expected else None,
                                      dice=2 * base_intersection / (base_predicted + expected) if expected else None,
                                      recall=base_intersection / expected if expected else None,
                                      contour_precision_3px=contour_precision(baseline_mask, truth)
                                      if expected else None,
                                      corner_error_px=float(np.linalg.norm(baseline_corners - true_corners, axis=1).mean())
                                      if baseline_detection is not None and true_corners is not None else None,
                                      seconds=baseline_elapsed, sharpness=frame.sharpness,
                                      stability=frame.stability))
            started = perf_counter()
            mask = infer(model, frame.image)
            elapsed = perf_counter() - started
            peak = max(peak, psutil.Process().memory_info().rss)
            predicted = np.count_nonzero(mask)
            intersection = np.count_nonzero(mask & truth)
            corners = corners_from_mask(mask)
            if corners is not None:
                unet_selector.update(frame, Detection(corners, mask, float(mask.mean())))
            rows.append(dict(source_id=item["source_id"], scenario=item["scenario"], index=frame.index,
                             positive=true_corners is not None, detected=corners is not None,
                             iou=intersection / (predicted + expected - intersection) if expected else None,
                             dice=2 * intersection / (predicted + expected) if expected else None,
                             recall=intersection / expected if expected else None,
                             contour_precision_3px=contour_precision(mask, truth) if expected else None,
                             corner_error_px=float(np.linalg.norm(corners - true_corners, axis=1).mean())
                             if corners is not None and true_corners is not None else None,
                             seconds=elapsed, sharpness=frame.sharpness, stability=frame.stability))
        for name, selector in (("opencv", opencv_selector), ("unet", unet_selector)):
            selected = selector.selections()
            for capture in selected:
                row = next(entry for entry in (baseline_rows if name == "opencv" else rows)
                           if entry["source_id"] == item["source_id"] and entry["index"] == capture.index)
                row["selected"] = True
    positives = [row for row in rows if row["positive"]]
    negatives = [row for row in rows if not row["positive"]]
    latencies = sorted(row["seconds"] for row in rows)
    baseline_positive = [row for row in baseline_rows if row["positive"]]
    baseline_negative = [row for row in baseline_rows if not row["positive"]]
    baseline_times = sorted(row["seconds"] for row in baseline_rows)
    result = dict(protocol="P2.5 DEV", checkpoint_sha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
                  baseline_report_sha256=hashlib.sha256((dev / "evaluation.json").read_bytes()).hexdigest(),
                  frozen_opencv=dict(iou=baseline["iou"], dice=baseline["dice"],
                                     recall=baseline["recall"],
                                     negative_false_positive_rate=baseline["negative_false_positive_rate"],
                                     corner_error_px=baseline["corner_error_px"],
                                     detection_median_s=baseline["detection_median_s"],
                                     detection_p95_s=baseline["detection_p95_s"],
                                     peak_rss_bytes=baseline["peak_rss_bytes"]),
                  frames=len(rows), iou=statistics.mean(row["iou"] for row in positives),
                  dice=statistics.mean(row["dice"] for row in positives),
                  recall=statistics.mean(row["recall"] for row in positives),
                  contour_precision_3px=statistics.mean(row["contour_precision_3px"] for row in positives),
                  negative_false_positive_rate=sum(row["detected"] for row in negatives) / len(negatives),
                  corner_error_px=statistics.mean(row["corner_error_px"] for row in positives
                                                  if row["corner_error_px"] is not None)
                  if any(row["corner_error_px"] is not None for row in positives) else None,
                  median_s=statistics.median(latencies), p95_s=latencies[ceil(.95 * len(latencies)) - 1],
                  peak_rss_bytes=peak,
                  matched_opencv=dict(iou=statistics.mean(row["iou"] for row in baseline_positive),
                                      dice=statistics.mean(row["dice"] for row in baseline_positive),
                                      recall=statistics.mean(row["recall"] for row in baseline_positive),
                                      corner_error_px=statistics.mean(row["corner_error_px"] for row in baseline_positive
                                                                      if row["corner_error_px"] is not None)
                                      if any(row["corner_error_px"] is not None for row in baseline_positive) else None,
                                      contour_precision_3px=statistics.mean(
                                          row["contour_precision_3px"] for row in baseline_positive),
                                      negative_false_positive_rate=sum(row["detected"] for row in baseline_negative)
                                      / len(baseline_negative),
                                      median_s=statistics.median(baseline_times),
                                      p95_s=baseline_times[ceil(.95 * len(baseline_times)) - 1],
                                      selected_captures=sum(row.get("selected", False) for row in baseline_rows),
                                      selected_sharpness=statistics.mean(row["sharpness"] for row in baseline_rows
                                                                        if row.get("selected"))
                                      if any(row.get("selected") for row in baseline_rows) else None,
                                      selected_stability=statistics.mean(row["stability"] for row in baseline_rows
                                                                        if row.get("selected") and row["stability"] is not None)
                                      if any(row.get("selected") and row["stability"] is not None
                                             for row in baseline_rows) else None,
                                      false_captures=sum(row.get("selected", False) and not row["positive"]
                                                         for row in baseline_rows)),
                  selected_captures=sum(row.get("selected", False) for row in rows),
                  selected_sharpness=statistics.mean(row["sharpness"] for row in rows if row.get("selected"))
                  if any(row.get("selected") for row in rows) else None,
                  selected_stability=statistics.mean(row["stability"] for row in rows
                                                     if row.get("selected") and row["stability"] is not None)
                  if any(row.get("selected") and row["stability"] is not None for row in rows) else None,
                  false_captures=sum(row.get("selected", False) and not row["positive"] for row in rows),
                  details=rows)
    destination.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("dev", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(json.dumps({key: value for key, value in compare(args.checkpoint, args.dev, args.destination).items()
                      if key != "details"}, indent=2))
