"""Frozen P2.5 DEV scenarios and evaluation of the existing OpenCV baseline."""

import hashlib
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
from scripts.v3_cv.synthetic import partition, scene
from scripts.v3_cv.video import inspect_video


SCENARIOS = ("reference", "perspective", "low_light", "bright_glare", "motion_blur",
             "occlusion", "clutter", "negative_plain", "negative_distractor")
FRAMES_PER_VIDEO = 8
SOURCES_PER_SCENARIO = 3


def render(source_id, scenario, index):
    image, mask, corners = scene(source_id, index, seed=2505)
    height, width = mask.shape
    rng = np.random.default_rng(int(hashlib.sha256(
        f"p25:{source_id}:{scenario}:{index}".encode()).hexdigest()[:16], 16))
    if scenario == "perspective":
        destination = np.float32([[180, 85], [415, 22], [550, 400], [95, 440]])
        destination += rng.normal(0, 9, destination.shape).astype(np.float32)
        matrix = cv2.getPerspectiveTransform(np.float32(corners), destination)
        image = cv2.warpPerspective(image, matrix, (width, height), borderValue=(55, 60, 65))
        mask = cv2.warpPerspective(mask, matrix, (width, height), flags=cv2.INTER_NEAREST)
        corners = order_corners(destination)
    elif scenario == "low_light":
        image = np.clip(image.astype(np.float32) * .23 + 12, 0, 255).astype(np.uint8)
    elif scenario == "bright_glare":
        image = np.clip(image.astype(np.float32) * 1.4 + 35, 0, 255).astype(np.uint8)
        cv2.ellipse(image, (320 + index * 2, 220), (100, 55), 20, 0, 360, (255, 255, 255), -1)
    elif scenario == "motion_blur":
        kernel = np.zeros((19, 19), np.float32)
        kernel[9, :] = 1 / 19
        image = cv2.filter2D(image, -1, kernel)
    elif scenario == "occlusion":
        cv2.rectangle(image, (115, 130), (355, 355), (28, 40, 65), -1)
        mask[130:356, 115:356] = 0
    elif scenario == "clutter":
        for _ in range(10):
            x = int(rng.integers(0, width - 100))
            y = int(rng.integers(0, height - 60))
            cv2.rectangle(image, (x, y), (x + 90, y + 40), (145, 170, 180), 2)
    elif scenario.startswith("negative"):
        image = np.full((height, width, 3), (52, 64, 79), np.uint8)
        image = np.clip(image.astype(np.int16) + rng.integers(-18, 19, (height, width, 1)), 0, 255).astype(np.uint8)
        if scenario == "negative_distractor":
            cv2.rectangle(image, (145, 55), (470, 420), (220, 220, 220), -1)
            cv2.rectangle(image, (160, 70), (455, 405), (55, 55, 55), 9)
            cv2.putText(image, "DISPLAY", (215, 240), cv2.FONT_HERSHEY_SIMPLEX, 1, (190, 190, 190), 2)
        mask[:] = 0
        corners = None
    return image, mask, corners


def source_ids():
    result = []
    for index in range(1000):
        name = f"p25-source-{index:04}"
        if partition(name) == "DEV":
            result.append(name)
        if len(result) == len(SCENARIOS) * SOURCES_PER_SCENARIO:
            return result
    raise RuntimeError("Sources DEV insuffisantes")


def make_corpus(directory):
    if directory.exists():
        raise FileExistsError(directory)
    directory.mkdir(parents=True)
    manifest = []
    names = source_ids()
    for scenario_index, scenario in enumerate(SCENARIOS):
        for source_id in names[scenario_index * SOURCES_PER_SCENARIO:(scenario_index + 1) * SOURCES_PER_SCENARIO]:
            video = directory / f"{source_id}-{scenario}.mp4"
            writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 12, (640, 480))
            if not writer.isOpened():
                raise RuntimeError("Encodeur MP4 indisponible")
            labels = []
            try:
                for index in range(FRAMES_PER_VIDEO):
                    image, mask, corners = render(source_id, scenario, index)
                    writer.write(image)
                    labels.append(dict(index=index, mask_sha256=hashlib.sha256(mask.tobytes()).hexdigest(),
                                       corners=None if corners is None else corners.tolist()))
            finally:
                writer.release()
            manifest.append(dict(source_id=source_id, split="DEV", scenario=scenario, video=video.name,
                                 video_sha256=hashlib.sha256(video.read_bytes()).hexdigest(), frames=labels))
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def evaluate(directory):
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    process = psutil.Process()
    peak = process.memory_info().rss
    rows = []
    videos = []
    for item in manifest:
        path = directory / item["video"]
        if path.name != item["video"] or hashlib.sha256(path.read_bytes()).hexdigest() != item["video_sha256"]:
            raise ValueError("Vidéo DEV modifiée")
        if item["split"] != "DEV" or partition(item["source_id"]) != "DEV":
            raise ValueError("Partition inattendue")
        frames, _ = inspect_video(path)
        selector = CaptureSelector()
        frame_rows = []
        for frame in frames:
            _, truth, true_corners = render(item["source_id"], item["scenario"], frame.index)
            label = item["frames"][frame.index]
            if hashlib.sha256(truth.tobytes()).hexdigest() != label["mask_sha256"]:
                raise ValueError("Masque DEV modifié")
            started = perf_counter()
            found = detect(frame.image)
            elapsed = perf_counter() - started
            peak = max(peak, process.memory_info().rss)
            selector.update(frame, found)
            positive = true_corners is not None
            intersection = np.count_nonzero((found.mask > 0) & (truth > 0)) if found else 0
            predicted = np.count_nonzero(found.mask) if found else 0
            expected = np.count_nonzero(truth)
            union = predicted + expected - intersection
            boundary_precision = None
            if found and positive:
                factor = 512 / max(truth.shape)
                size = (round(truth.shape[1] * factor), round(truth.shape[0] * factor))
                predicted_small = cv2.resize(found.mask, size, interpolation=cv2.INTER_NEAREST)
                truth_small = cv2.resize(truth, size, interpolation=cv2.INTER_NEAREST)
                kernel = np.ones((3, 3), np.uint8)
                predicted_edge = predicted_small - cv2.erode(predicted_small, kernel)
                truth_edge = truth_small - cv2.erode(truth_small, kernel)
                tolerance = cv2.dilate(truth_edge, np.ones((7, 7), np.uint8))
                boundary_precision = (np.count_nonzero((predicted_edge > 0) & (tolerance > 0))
                                      / np.count_nonzero(predicted_edge))
            corner_error = (float(np.linalg.norm(found.corners - true_corners, axis=1).mean())
                            if found and positive else None)
            row = dict(source_id=item["source_id"], scenario=item["scenario"], index=frame.index,
                       positive=positive, detected=found is not None, iou=intersection / union if union else None,
                       dice=2 * intersection / (predicted + expected) if predicted + expected else None,
                       recall=intersection / expected if expected else None, corner_error_px=corner_error,
                       boundary_precision_3px=boundary_precision,
                       sharpness=frame.sharpness, brightness=frame.brightness, stability=frame.stability,
                       detection_s=elapsed)
            rows.append(row)
            frame_rows.append(row)
        selected = selector.selections()
        videos.append(dict(source_id=item["source_id"], scenario=item["scenario"], frames=len(frames),
                           tracks=len(selected), selected_indices=[capture.index for capture in selected],
                           selected_quality=[next(row["sharpness"] for row in frame_rows if row["index"] == capture.index)
                                             for capture in selected],
                           best_detected_sharpness=max((row["sharpness"] for row in frame_rows if row["detected"]),
                                                       default=None)))
    positive = [row for row in rows if row["positive"]]
    negative = [row for row in rows if not row["positive"]]
    times = sorted(row["detection_s"] for row in rows)
    group = {}
    for scenario in SCENARIOS:
        sample = [row for row in rows if row["scenario"] == scenario]
        group[scenario] = dict(frames=len(sample), detected=sum(row["detected"] for row in sample),
                               iou=statistics.mean(row["iou"] for row in sample if row["iou"] is not None)
                               if sample[0]["positive"] else None,
                               recall=statistics.mean(row["recall"] for row in sample if row["recall"] is not None)
                               if sample[0]["positive"] else None)
    result = dict(scope="P2.5 DEV synthetic", source_groups=len(manifest), videos=len(videos), frames=len(rows),
                  positive_frames=len(positive), negative_frames=len(negative),
                  detected_positive=sum(row["detected"] for row in positive),
                  false_positive=sum(row["detected"] for row in negative),
                  negative_false_positive_rate=sum(row["detected"] for row in negative) / len(negative),
                  iou=statistics.mean(row["iou"] for row in positive),
                  dice=statistics.mean(row["dice"] for row in positive),
                  recall=statistics.mean(row["recall"] for row in positive),
                  corner_error_px=statistics.mean(row["corner_error_px"] for row in positive
                                                  if row["corner_error_px"] is not None),
                  boundary_precision_3px=statistics.mean(row["boundary_precision_3px"] for row in positive
                                                         if row["boundary_precision_3px"] is not None),
                  detection_median_s=statistics.median(times), detection_p95_s=times[ceil(.95 * len(times)) - 1],
                  peak_rss_bytes=peak, groups=group,
                  selected_tracks=sum(video["tracks"] for video in videos),
                  selected_sharpness_median=statistics.median(
                      quality for video in videos for quality in video["selected_quality"]),
                  selected_best_sharpness_ratio=statistics.mean(
                      max(video["selected_quality"]) / video["best_detected_sharpness"]
                      for video in videos if video["selected_quality"] and video["best_detected_sharpness"]),
                  video_details=videos, frames_detail=rows)
    (directory / "evaluation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key not in ("video_details", "frames_detail")},
                     indent=2))
    return result


if __name__ == "__main__":
    destination = Path(sys.argv[1])
    if not destination.exists():
        make_corpus(destination)
    evaluate(destination)
