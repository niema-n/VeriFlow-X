"""Deterministic invoice-in-scene generator with source-group partitioning."""

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from scripts.v3_cv.baseline import order_corners


def partition(source_id):
    bucket = int(hashlib.sha256(source_id.encode()).hexdigest()[:8], 16) % 10
    return "TRAIN" if bucket < 7 else "DEV" if bucket < 9 else "TEST"


def scene(source_id, frame_index, seed=23, width=640, height=480):
    rng = np.random.default_rng(int(hashlib.sha256(f"{source_id}:{frame_index}:{seed}".encode()).hexdigest()[:16], 16))
    background = rng.integers(25, 105, size=(height, width, 3), dtype=np.uint8)
    background = cv2.GaussianBlur(background, (25, 25), 0)
    document = np.full((380, 300, 3), 245, np.uint8)
    cv2.putText(document, f"INVOICE {source_id}", (18, 50), cv2.FONT_HERSHEY_SIMPLEX, .55, (15, 15, 15), 1)
    for line in range(9):
        cv2.line(document, (18, 85 + line * 28), (270, 85 + line * 28), (55, 55, 55), 1)
    corners = np.float32([[155, 35], [450, 52], [470, 425], [140, 415]])
    corners += rng.normal(0, 5, corners.shape).astype(np.float32)
    corners[:, 0] += frame_index * 1.5
    corners = order_corners(corners)
    source = np.float32([[0, 0], [299, 0], [299, 379], [0, 379]])
    transform = cv2.getPerspectiveTransform(source, corners)
    warped = cv2.warpPerspective(document, transform, (width, height))
    mask = np.zeros((height, width), np.uint8)
    cv2.fillConvexPoly(mask, np.rint(corners).astype(np.int32), 1)
    image = np.where(mask[..., None] > 0, warped, background)
    illumination = np.linspace(rng.uniform(-35, 15), rng.uniform(-10, 35), width, dtype=np.float32)
    image = np.clip(image.astype(np.float32) + illumination[None, :, None], 0, 255).astype(np.uint8)
    if frame_index % 7 == 4:
        image = cv2.GaussianBlur(image, (7, 7), 2)
    if frame_index % 11 == 8:
        cv2.rectangle(image, (300, 250), (390, 330), (40, 55, 65), -1)
        mask[250:331, 300:391] = 0
    return image, mask, corners


def generate(directory: Path, sources, *, seed=23, frames=12, split="DEV"):
    directory.mkdir(parents=True, exist_ok=True)
    manifest = []
    for source_id in sources:
        if partition(source_id) != split:
            raise ValueError(f"Source {source_id} attribuée à {partition(source_id)}")
        path = directory / f"{source_id}.mp4"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 12, (640, 480))
        if not writer.isOpened():
            raise RuntimeError("Encodeur MP4 indisponible")
        labels = []
        try:
            for index in range(frames):
                image, mask, corners = scene(source_id, index, seed)
                writer.write(image)
                labels.append(dict(index=index, corners=corners.tolist(),
                                   mask_sha256=hashlib.sha256(mask.tobytes()).hexdigest()))
        finally:
            writer.release()
        manifest.append(dict(source_id=source_id, split=split, seed=seed, video=path.name,
                             video_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), frames=labels))
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
