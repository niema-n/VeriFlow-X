"""Isolated MP4 frame reader and quality measurements. No application imports."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Protocol

import cv2
import numpy as np


@dataclass(frozen=True)
class Frame:
    index: int
    seconds: float
    image: np.ndarray
    sharpness: float
    brightness: float
    stability: float | None


class Segmenter(Protocol):
    def segment(self, frame: Frame) -> np.ndarray: ...


class Tracker(Protocol):
    def update(self, frame: Frame, mask: np.ndarray) -> object: ...


class Deduplicator(Protocol):
    def is_duplicate(self, frame: Frame, track: object) -> bool: ...


class PerspectiveCorrector(Protocol):
    def rectify(self, frame: Frame, mask: np.ndarray) -> np.ndarray: ...


def inspect_video(path: Path, *, every_n: int = 1, interval_s: float | None = None,
                  max_frames: int | None = None):
    if path.suffix.lower() != ".mp4" or not path.is_file():
        raise ValueError("Fichier MP4 requis")
    if every_n < 1 or interval_s is not None and interval_s <= 0 or max_frames is not None and max_frames < 1:
        raise ValueError("Paramètres d'échantillonnage invalides")
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    if not capture.isOpened():
        raise ValueError("Vidéo illisible")
    fps = capture.get(cv2.CAP_PROP_FPS)
    if not np.isfinite(fps) or fps <= 0:
        capture.release()
        raise ValueError("Cadence vidéo invalide")
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if width < 1 or height < 1 or width * height > 20_000_000:
        capture.release()
        raise ValueError("Dimensions vidéo invalides")
    selected = []
    index = 0
    last_selected_s = -float("inf")
    previous = None
    start = perf_counter()
    try:
        while True:
            ok, image = capture.read()
            if not ok:
                break
            seconds = index / fps
            eligible = index % every_n == 0 and (interval_s is None or seconds - last_selected_s >= interval_s - 1e-9)
            if eligible:
                gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
                small = cv2.resize(gray, (160, 160), interpolation=cv2.INTER_AREA).astype(np.float32)
                sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
                brightness = float(gray.mean())
                stability = None
                if previous is not None:
                    shift, response = cv2.phaseCorrelate(previous, small)
                    displacement = float(np.hypot(*shift) / np.hypot(160, 160))
                    stability = float(max(0, 1 - displacement) * max(0, min(1, response)))
                selected.append(Frame(index, seconds, image, sharpness, brightness, stability))
                previous = small
                last_selected_s = seconds
                if max_frames is not None and len(selected) >= max_frames:
                    break
            index += 1
    finally:
        capture.release()
    return selected, dict(path=str(path), fps=fps, width=width, height=height,
                          decoded_frames=index + 1 if selected and max_frames and len(selected) >= max_frames else index,
                          selected_frames=len(selected), elapsed_s=perf_counter() - start)


def report(frames, metadata):
    if not frames:
        raise ValueError("Aucune frame sélectionnée")
    return {**metadata, "frames": [
        dict(index=frame.index, seconds=frame.seconds, sharpness=frame.sharpness,
             brightness=frame.brightness, stability=frame.stability) for frame in frames],
        "median_sharpness": median(frame.sharpness for frame in frames),
        "median_brightness": median(frame.brightness for frame in frames),
        "median_stability": median(frame.stability for frame in frames if frame.stability is not None)
        if len(frames) > 1 else None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--every-n", type=int, default=1)
    parser.add_argument("--interval-s", type=float)
    parser.add_argument("--max-frames", type=int)
    args = parser.parse_args()
    frames, metadata = inspect_video(args.video, every_n=args.every_n, interval_s=args.interval_s,
                                     max_frames=args.max_frames)
    print(json.dumps(report(frames, metadata), indent=2))
