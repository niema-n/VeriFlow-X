"""Generate TRAIN-only invoice masks and hard negative rectangular objects."""

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from scripts.v3_cv.p25 import render
from scripts.v3_cv.synthetic import partition

TRAIN_SCENARIOS = ("reference", "perspective", "low_light", "bright_glare", "motion_blur",
                   "occlusion", "clutter", "negative_plain", "negative_distractor",
                   "negative_book", "negative_box")


def train_scene(source_id, scenario, index):
    if scenario not in {"negative_book", "negative_box"}:
        return render(source_id, scenario, index)
    rng = np.random.default_rng(int(hashlib.sha256(
        f"train:{source_id}:{scenario}:{index}".encode()).hexdigest()[:16], 16))
    image = rng.integers(35, 100, (480, 640, 3), dtype=np.uint8)
    image = cv2.GaussianBlur(image, (21, 21), 0)
    mask = np.zeros((480, 640), np.uint8)
    if scenario == "negative_book":
        cv2.rectangle(image, (120, 55), (470, 430), (140, 70, 55), -1)
        cv2.line(image, (295, 60), (295, 425), (35, 25, 20), 9)
        cv2.putText(image, "BOOK", (165, 160), cv2.FONT_HERSHEY_SIMPLEX, 1, (230, 220, 195), 2)
    else:
        cv2.rectangle(image, (135, 75), (475, 390), (105, 125, 145), -1)
        cv2.line(image, (135, 75), (210, 35), (185, 190, 195), 8)
        cv2.line(image, (475, 390), (530, 340), (45, 60, 70), 8)
    return image, mask, None


def create_train(root, sources_per_scenario=6, frames_per_source=8):
    if root.exists():
        raise FileExistsError(root)
    root.mkdir(parents=True)
    source_ids = [f"p26-source-{number:05}" for number in range(10000)
                  if partition(f"p26-source-{number:05}") == "TRAIN"]
    needed = len(TRAIN_SCENARIOS) * sources_per_scenario
    if len(source_ids) < needed:
        raise RuntimeError("Sources TRAIN insuffisantes")
    manifest = []
    for scenario_index, scenario in enumerate(TRAIN_SCENARIOS):
        names = source_ids[scenario_index * sources_per_scenario:(scenario_index + 1) * sources_per_scenario]
        for source_id in names:
            for index in range(frames_per_source):
                image, mask, _ = train_scene(source_id, scenario, index)
                image_name = f"{source_id}-{index:02}-image.png"
                mask_name = f"{source_id}-{index:02}-mask.png"
                cv2.imwrite(str(root / image_name), image)
                cv2.imwrite(str(root / mask_name), mask * 255)
                manifest.append(dict(source_id=source_id, split="TRAIN", scenario=scenario, frame=index,
                                     image=image_name, mask=mask_name,
                                     image_sha256=hashlib.sha256((root / image_name).read_bytes()).hexdigest(),
                                     mask_sha256=hashlib.sha256((root / mask_name).read_bytes()).hexdigest()))
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
