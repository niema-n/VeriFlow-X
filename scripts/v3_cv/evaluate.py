"""Evaluate the OpenCV baseline on generated DEV videos only."""

import json
from math import ceil
from pathlib import Path
import statistics
import sys
from time import perf_counter

import cv2
import numpy as np
import psutil

from scripts.v3_cv.baseline import CaptureSelector, detect, order_corners
from scripts.v3_cv.synthetic import generate, partition, scene
from scripts.v3_cv.video import inspect_video


def run(directory):
    source_ids = [f"invoice-{index:03}" for index in range(200) if partition(f"invoice-{index:03}") == "DEV"][:8]
    if len(source_ids) != 8:
        raise RuntimeError("Corpus DEV incomplet")
    manifest = generate(directory, source_ids)
    process = psutil.Process()
    peak = process.memory_info().rss
    cases = []
    for item in manifest:
        video = directory / item["video"]
        frames, _ = inspect_video(video)
        selector = CaptureSelector()
        for frame in frames:
            _, truth, corners = scene(item["source_id"], frame.index, item["seed"])
            start = perf_counter()
            detection = detect(frame.image)
            elapsed = perf_counter() - start
            peak = max(peak, process.memory_info().rss)
            selected = selector.update(frame, detection)
            if detection is None:
                cases.append(dict(source=item["source_id"], index=frame.index, iou=0, dice=0,
                                  recall=0, corner_error_px=None, seconds=elapsed, detected=False))
                continue
            intersection = np.count_nonzero((detection.mask > 0) & (truth > 0))
            union = np.count_nonzero((detection.mask > 0) | (truth > 0))
            predicted = np.count_nonzero(detection.mask)
            expected = np.count_nonzero(truth)
            error = float(np.linalg.norm(order_corners(detection.corners) - order_corners(corners), axis=1).mean())
            cases.append(dict(source=item["source_id"], index=frame.index, iou=intersection / union,
                              dice=2 * intersection / (predicted + expected), recall=intersection / expected,
                              corner_error_px=error, seconds=elapsed, detected=True,
                              track=selected.track))
        item["selected_indices"] = [capture.index for capture in selector.selections()]
        item["tracks"] = len(selector.selections())
    latencies = sorted(row["seconds"] for row in cases)
    successful = [row for row in cases if row["detected"]]
    result = dict(scope="DEV synthetic", sources=len(manifest), frames=len(cases),
                  detected=len(successful), iou=statistics.mean(row["iou"] for row in cases),
                  dice=statistics.mean(row["dice"] for row in cases),
                  recall=statistics.mean(row["recall"] for row in cases),
                  corner_error_px=statistics.mean(row["corner_error_px"] for row in successful) if successful else None,
                  median_s=statistics.median(latencies), p95_s=latencies[ceil(.95 * len(latencies)) - 1],
                  peak_rss_bytes=peak, selections=sum(item["tracks"] for item in manifest),
                  cases=cases, videos=[{key: value for key, value in item.items() if key != "frames"} for item in manifest])
    (directory / "evaluation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key not in ("cases", "videos")}, indent=2))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
