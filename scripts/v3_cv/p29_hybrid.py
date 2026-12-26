"""Prototype: use a U-Net mask for presence and OpenCV geometry for four corners."""

import argparse
import json
from pathlib import Path
import statistics

import cv2
import numpy as np
import torch

from scripts.v3_cv.baseline import detect, order_corners
from scripts.v3_cv.compare import infer
from scripts.v3_cv.p25 import render as historical_render
from scripts.v3_cv.unet import MobileSmallUNet
from scripts.v3_cv.video import inspect_video


def corners(image, mask):
    binary = (mask > 0).astype(np.uint8)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None, "abstain"
    contour = max(contours, key=cv2.contourArea)
    if cv2.contourArea(contour) < .08 * mask.size:
        return None, "abstain"
    found = detect(image)
    if found is not None:
        overlap = np.count_nonzero((found.mask > 0) & (binary > 0))
        union = np.count_nonzero((found.mask > 0) | (binary > 0))
        if union and overlap / union >= .85:
            return order_corners(found.corners), "opencv_agreement"
    hull = cv2.convexHull(contour)
    for fraction in (.005, .01, .02, .04):
        polygon = cv2.approxPolyDP(hull, fraction * cv2.arcLength(hull, True), True)
        if len(polygon) == 4 and cv2.isContourConvex(polygon):
            return order_corners(polygon[:, 0, :].astype(np.float32)), "mask_quadrilateral"
    return order_corners(cv2.boxPoints(cv2.minAreaRect(contour))), "mask_rectangle"


def evaluate(checkpoint, dev, destination):
    torch.set_num_threads(2)
    model = MobileSmallUNet().eval()
    model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
    rows = []
    for item in json.loads((Path(dev) / "manifest.json").read_text(encoding="utf-8")):
        frames, _ = inspect_video(Path(dev) / item["video"])
        for frame in frames:
            _, _, truth = historical_render(item["source_id"], item["scenario"], frame.index)
            mask = infer(model, frame.image)
            predicted, method = corners(frame.image, mask)
            rows.append(dict(scenario=item["scenario"], source_id=item["source_id"], index=frame.index,
                             positive=truth is not None, detected=predicted is not None, method=method,
                             corner_error_px=float(np.linalg.norm(predicted - truth, axis=1).mean())
                             if predicted is not None and truth is not None else None))
    positives = [row for row in rows if row["positive"]]
    negatives = [row for row in rows if not row["positive"]]
    detected = [row for row in positives if row["detected"]]
    result = dict(frames=len(rows), positive_coverage=len(detected) / len(positives),
                  negative_false_positive_rate=sum(row["detected"] for row in negatives) / len(negatives),
                  corner_error_px=statistics.mean(row["corner_error_px"] for row in detected),
                  method_counts={key:sum(row["method"] == key for row in rows)
                                 for key in ("abstain", "opencv_agreement", "mask_quadrilateral", "mask_rectangle")},
                  scenarios={scenario:dict(detected=sum(row["detected"] for row in rows if row["scenario"] == scenario),
                                           corner_error_px=statistics.mean(row["corner_error_px"] for row in rows
                                                                          if row["scenario"] == scenario and row["corner_error_px"] is not None)
                                           if any(row["scenario"] == scenario and row["corner_error_px"] is not None
                                                  for row in rows) else None)
                             for scenario in sorted({row["scenario"] for row in rows})})
    Path(destination).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("dev", type=Path)
    parser.add_argument("destination", type=Path)
    print(json.dumps(evaluate(**vars(parser.parse_args())), indent=2))
