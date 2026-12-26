"""Paired P2.10 comparison on either frozen synthetic DEV corpus."""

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
from scripts.v3_cv.compare import contour_precision, corners_from_mask, infer
from scripts.v3_cv.p29_hybrid import corners as hybrid_corners
from scripts.v3_cv.synthetic import partition
from scripts.v3_cv.unet import MobileSmallUNet
from scripts.v3_cv.video import inspect_video


def load_model(checkpoint):
    model = MobileSmallUNet().eval()
    model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
    return model


def reference(dev, item, frame):
    """Read source-environment reference bytes, then check the frozen raw-mask SHA."""
    label = item["frames"][frame.index]
    if label["index"] != frame.index:
        raise ValueError("Index d'annotation DEV différent")
    name = f"{item['source_id']}-{frame.index:02}.png"
    path = dev / "masks" / name
    if path.name != name or not path.is_file():
        raise ValueError(f"Masque de référence DEV absent : {name}")
    mask = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if (mask is None or mask.dtype != np.uint8 or mask.shape != frame.image.shape[:2] or
            not np.isin(mask, (0, 1)).all()):
        raise ValueError(f"Masque de référence DEV invalide : {name}")
    actual = hashlib.sha256(mask.tobytes()).hexdigest()
    if actual != label["mask_sha256"]:
        raise ValueError(f"Masque DEV différent : {name}, {actual} != {label['mask_sha256']}")
    corners = None if label["corners"] is None else order_corners(np.asarray(label["corners"], np.float32))
    return mask, corners


def summary(rows):
    positives = [row for row in rows if row["positive"]]
    negatives = [row for row in rows if not row["positive"]]
    times = sorted(row["latency_s"] for row in rows)
    detected = [row for row in positives if row["detected"]]
    selected = [row for row in rows if row.get("selected")]
    return dict(frames=len(rows), positive_frames=len(positives), negative_frames=len(negatives),
                positive_coverage=len(detected) / len(positives),
                iou=statistics.mean(row["iou"] for row in positives),
                dice=statistics.mean(row["dice"] for row in positives),
                recall=statistics.mean(row["recall"] for row in positives),
                contour_precision_3px=statistics.mean(row["contour_precision_3px"] for row in positives),
                negative_false_positive_rate=sum(row["detected"] for row in negatives) / len(negatives),
                corner_error_px=statistics.mean(row["corner_error_px"] for row in detected)
                if detected else None,
                latency_median_s=statistics.median(times),
                latency_p95_s=times[ceil(.95 * len(times)) - 1],
                selected_captures=len(selected),
                selected_sharpness=statistics.mean(row["sharpness"] for row in selected) if selected else None,
                selected_stability=statistics.mean(row["stability"] for row in selected
                                                   if row["stability"] is not None)
                if any(row["stability"] is not None for row in selected) else None,
                false_captures=sum(not row["positive"] for row in selected),
                scenarios={scenario:dict(frames=sum(row["scenario"] == scenario for row in rows),
                                         detected=sum(row["scenario"] == scenario and row["detected"] for row in rows),
                                         iou=statistics.mean(row["iou"] for row in positives
                                                             if row["scenario"] == scenario)
                                         if any(row["scenario"] == scenario for row in positives) else None)
                           for scenario in sorted({row["scenario"] for row in rows})})


def compare(dev, corpus, p28_checkpoint, p210_checkpoint, destination):
    dev, destination = Path(dev), Path(destination)
    if corpus not in {"historical", "new"}:
        raise ValueError("Corpus DEV inconnu")
    torch.set_num_threads(2)
    models = {"unet_p28": load_model(p28_checkpoint), "unet_p210": load_model(p210_checkpoint)}
    manifest = json.loads((dev / "manifest.json").read_text(encoding="utf-8"))
    rows = {name: [] for name in ("opencv", "unet_p28", "unet_p210", "hybrid_p210")}
    process = psutil.Process()
    peak = process.memory_info().rss
    for item in manifest:
        video = dev / item["video"]
        if (item["split"] != "DEV" or partition(item["source_id"]) != "DEV" or
                video.name != item["video"] or hashlib.sha256(video.read_bytes()).hexdigest() != item["video_sha256"]):
            raise ValueError("Vidéo ou partition DEV invalide")
        frames, _ = inspect_video(video)
        if len(frames) != len(item["frames"]):
            raise ValueError("Nombre de frames DEV différent")
        selectors = {name: CaptureSelector() for name in rows}
        for frame in frames:
            truth, true_corners = reference(dev, item, frame)
            h, w = frame.image.shape[:2]
            scale = 512 / max(h, w)
            resized = cv2.resize(frame.image, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
            started = perf_counter()
            found = detect(resized)
            elapsed = perf_counter() - started
            opencv_mask = cv2.resize(found.mask, (w, h), interpolation=cv2.INTER_NEAREST) if found else np.zeros_like(truth)
            opencv_corners = order_corners(found.corners / scale) if found else None
            variants = {"opencv": (opencv_mask, opencv_corners, elapsed)}
            for name, model in models.items():
                started = perf_counter()
                mask = infer(model, frame.image, size=512)
                corners = corners_from_mask(mask)
                variants[name] = (mask, corners, perf_counter() - started)
            started = perf_counter()
            p210_mask = variants["unet_p210"][0]
            scaled_mask = cv2.resize(p210_mask, (resized.shape[1], resized.shape[0]), interpolation=cv2.INTER_NEAREST)
            hybrid, _ = hybrid_corners(resized, scaled_mask)
            hybrid = order_corners(hybrid / scale) if hybrid is not None else None
            variants["hybrid_p210"] = (p210_mask, hybrid, variants["unet_p210"][2] + perf_counter() - started)
            for name, (mask, corners, latency) in variants.items():
                intersection = np.count_nonzero((mask > 0) & (truth > 0))
                predicted = np.count_nonzero(mask)
                expected = np.count_nonzero(truth)
                positive = true_corners is not None
                row = dict(source_id=item["source_id"], scenario=item["scenario"], index=frame.index,
                           positive=positive, detected=corners is not None,
                           iou=intersection / (predicted + expected - intersection) if positive else None,
                           dice=2 * intersection / (predicted + expected) if positive else None,
                           recall=intersection / expected if positive else None,
                           contour_precision_3px=contour_precision(mask, truth) if positive else None,
                           corner_error_px=float(np.linalg.norm(corners - true_corners, axis=1).mean())
                           if positive and corners is not None else None,
                           latency_s=latency, sharpness=frame.sharpness, stability=frame.stability)
                rows[name].append(row)
                if corners is not None:
                    selectors[name].update(frame, Detection(corners, mask, float(mask.mean())))
            peak = max(peak, process.memory_info().rss)
        for name, selector in selectors.items():
            selected = {capture.index for capture in selector.selections()}
            for row in rows[name]:
                if row["source_id"] == item["source_id"] and row["index"] in selected:
                    row["selected"] = True
    result = dict(corpus=corpus, dev_manifest_sha256=hashlib.sha256((dev / "manifest.json").read_bytes()).hexdigest(),
                  p28_checkpoint_sha256=hashlib.sha256(Path(p28_checkpoint).read_bytes()).hexdigest(),
                  p210_checkpoint_sha256=hashlib.sha256(Path(p210_checkpoint).read_bytes()).hexdigest(),
                  input_long_side=512, cpu_threads=2, peak_process_rss_bytes=peak,
                  methods={name:summary(values) for name, values in rows.items()}, details=rows)
    destination.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
