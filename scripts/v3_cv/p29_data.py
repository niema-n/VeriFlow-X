"""Create independent P2.9 synthetic TRAIN and DEV corpora without opening TEST."""

import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from scripts.v3_cv.baseline import order_corners
from scripts.v3_cv.synthetic import partition, scene


SCENARIOS = (
    "reference_texture", "low_light_warm", "low_light_cold", "low_light_noise",
    "perspective_extreme", "occlusion_heavy", "motion_blur", "clutter_texture",
    "negative_screen", "negative_book", "negative_tablet", "negative_box",
    "negative_rectangles",
)
FRAMES = 8
TRAIN_SOURCES_PER_SCENARIO = 8
DEV_SOURCES_PER_SCENARIO = 3
SEED = 2909


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def render(source_id, scenario, index):
    if scenario not in SCENARIOS or not 0 <= index < FRAMES:
        raise ValueError("Scénario ou frame invalide")
    rng = np.random.default_rng(int(hashlib.sha256(
        f"p29:{source_id}:{scenario}:{index}:{SEED}".encode()).hexdigest()[:16], 16))
    image, mask, corners = scene(source_id, index, seed=SEED)
    height, width = mask.shape
    background = rng.integers(25, 125, image.shape, dtype=np.uint8)
    background = cv2.GaussianBlur(background, (23, 23), 0)
    for _ in range(14):
        x, y = int(rng.integers(0, width)), int(rng.integers(0, height))
        color = tuple(int(value) for value in rng.integers(45, 195, 3))
        cv2.line(background, (x, y), (min(width - 1, x + int(rng.integers(20, 180))), y), color, 2)
    if scenario.startswith("negative"):
        image = background.copy()
        mask[:] = 0
        corners = None
        quad = np.int32([[135, 65], [480, 55], [495, 410], [120, 420]])
        if scenario == "negative_rectangles":
            for _ in range(6):
                x, y = int(rng.integers(25, 480)), int(rng.integers(20, 350))
                cv2.rectangle(image, (x, y), (x + 115, y + 75), (130, 165, 180), 3)
        else:
            colors = {"negative_screen": (25, 25, 25), "negative_book": (155, 80, 45),
                      "negative_tablet": (45, 50, 65), "negative_box": (120, 145, 160)}
            cv2.fillConvexPoly(image, quad, colors[scenario])
            if scenario in {"negative_screen", "negative_tablet"}:
                cv2.polylines(image, [quad], True, (220, 225, 230), 8)
                cv2.rectangle(image, (155, 90), (460, 375), (75, 120, 150), -1)
                for row in range(5):
                    cv2.line(image, (175, 135 + row * 42), (425, 135 + row * 42), (225, 220, 210), 3)
            elif scenario == "negative_book":
                cv2.line(image, (180, 60), (175, 415), (45, 35, 25), 15)
                cv2.putText(image, "BOOK", (205, 185), cv2.FONT_HERSHEY_SIMPLEX, 1.2,
                            (225, 220, 205), 3)
            else:
                cv2.line(image, (135, 65), (75, 105), (220, 210, 185), 5)
                cv2.line(image, (480, 55), (530, 120), (55, 65, 75), 5)
                cv2.putText(image, "BOX", (240, 230), cv2.FONT_HERSHEY_SIMPLEX, 1.2,
                            (215, 220, 220), 3)
        return image, mask, corners

    image = np.where(mask[..., None] > 0, image, background)
    paper_noise = rng.normal(0, 8, image.shape[:2]).astype(np.int16)
    image = np.where(mask[..., None] > 0,
                     np.clip(image.astype(np.int16) + paper_noise[..., None], 0, 255),
                     image).astype(np.uint8)
    if scenario == "perspective_extreme":
        destination = np.float32([[190, 85], [420, 20], [550, 410], [85, 450]])
        destination += rng.normal(0, 7, destination.shape).astype(np.float32)
        matrix = cv2.getPerspectiveTransform(np.float32(corners), destination)
        image = cv2.warpPerspective(image, matrix, (width, height), borderValue=(40, 55, 70))
        mask = cv2.warpPerspective(mask, matrix, (width, height), flags=cv2.INTER_NEAREST)
        corners = order_corners(destination)
    elif scenario == "occlusion_heavy":
        cv2.rectangle(image, (95, 145), (380, 380), (45, 75, 100), -1)
        mask[145:381, 95:381] = 0
    elif scenario == "motion_blur":
        kernel = np.zeros((23, 23), np.float32)
        kernel[11] = 1 / 23
        image = cv2.filter2D(image, -1, kernel)
    elif scenario == "clutter_texture":
        for _ in range(12):
            x, y = int(rng.integers(0, width - 70)), int(rng.integers(0, height - 50))
            cv2.rectangle(image, (x, y), (x + 70, y + 50), (120, 160, 185), 2)
    elif scenario.startswith("low_light"):
        factor = {"low_light_warm": .35, "low_light_cold": .27,
                  "low_light_noise": .18}[scenario]
        tint = np.array({"low_light_warm": (9, 14, 25), "low_light_cold": (22, 13, 8),
                         "low_light_noise": (10, 10, 10)}[scenario])
        noise = rng.normal(0, 8 if scenario == "low_light_noise" else 3, image.shape)
        image = np.clip(image.astype(np.float32) * factor + tint + noise, 0, 255).astype(np.uint8)
    return image, mask, corners


def source_ids(split, count):
    names = (f"p29-source-{number:05}" for number in range(100000))
    return [name for name in names if partition(name) == split][:count]


def create_train(root, historical_train, historical_dev):
    root = Path(root)
    if root.exists():
        raise FileExistsError(root)
    existing = json.loads((Path(historical_train) / "manifest.json").read_text(encoding="utf-8"))
    dev = json.loads((Path(historical_dev) / "manifest.json").read_text(encoding="utf-8"))
    forbidden = {row["source_id"] for row in existing + dev}
    names = source_ids("TRAIN", len(SCENARIOS) * TRAIN_SOURCES_PER_SCENARIO)
    if forbidden & set(names):
        raise ValueError("Fuite de source")
    root.mkdir(parents=True)
    manifest = []
    for scenario_index, scenario in enumerate(SCENARIOS):
        sources = names[scenario_index * TRAIN_SOURCES_PER_SCENARIO:(scenario_index + 1) * TRAIN_SOURCES_PER_SCENARIO]
        for source_id in sources:
            for index in range(FRAMES):
                image, mask, _ = render(source_id, scenario, index)
                image_name = f"{source_id}-{index:02}-image.png"
                mask_name = f"{source_id}-{index:02}-mask.png"
                if not cv2.imwrite(str(root / image_name), image) or not cv2.imwrite(str(root / mask_name), mask * 255):
                    raise OSError("Écriture PNG échouée")
                manifest.append(dict(source_id=source_id, split="TRAIN", scenario=scenario, frame=index,
                                     image=image_name, mask=mask_name,
                                     image_sha256=digest(root / image_name), mask_sha256=digest(root / mask_name)))
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def create_dev(root, historical_train, historical_dev, new_train):
    root = Path(root)
    if root.exists():
        raise FileExistsError(root)
    roots = [Path(historical_train), Path(historical_dev), Path(new_train)]
    forbidden = set().union(*(set(row["source_id"] for row in json.loads(
        (path / "manifest.json").read_text(encoding="utf-8"))) for path in roots))
    names = source_ids("DEV", len(SCENARIOS) * DEV_SOURCES_PER_SCENARIO)
    if forbidden & set(names):
        raise ValueError("Fuite de source")
    root.mkdir(parents=True)
    manifest = []
    for scenario_index, scenario in enumerate(SCENARIOS):
        sources = names[scenario_index * DEV_SOURCES_PER_SCENARIO:(scenario_index + 1) * DEV_SOURCES_PER_SCENARIO]
        for source_id in sources:
            video = root / f"{source_id}-{scenario}.mp4"
            writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 12, (640, 480))
            if not writer.isOpened():
                raise RuntimeError("Encodeur MP4 indisponible")
            labels = []
            try:
                for index in range(FRAMES):
                    image, mask, corners = render(source_id, scenario, index)
                    writer.write(image)
                    labels.append(dict(index=index, mask_sha256=hashlib.sha256(mask.tobytes()).hexdigest(),
                                       corners=None if corners is None else corners.tolist()))
            finally:
                writer.release()
            manifest.append(dict(source_id=source_id, split="DEV", scenario=scenario,
                                 video=video.name, video_sha256=digest(video), frames=labels))
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("train", type=Path)
    parser.add_argument("dev", type=Path)
    parser.add_argument("historical_train", type=Path)
    parser.add_argument("historical_dev", type=Path)
    args = parser.parse_args()
    print("TRAIN", len(create_train(args.train, args.historical_train, args.historical_dev)))
    print("DEV", len(create_dev(args.dev, args.historical_train, args.historical_dev, args.train)))
