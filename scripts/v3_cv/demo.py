"""Generate a synthetic, non-sensitive document video and measure the reader."""

import hashlib
import json
from pathlib import Path
import sys

import cv2
import numpy as np

from scripts.v3_cv.video import inspect_video, report


def main(directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    video = directory / "synthetic-invoice.mp4"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 12, (640, 480))
    if not writer.isOpened():
        raise RuntimeError("Encodeur MP4 indisponible")
    try:
        for index in range(36):
            image = np.full((480, 640, 3), 48, dtype=np.uint8)
            x = 120 + index // 3
            cv2.rectangle(image, (x, 45), (x + 360, 430), (237, 237, 237), -1)
            cv2.putText(image, "INVOICE DEMO", (x + 25, 105), cv2.FONT_HERSHEY_SIMPLEX,
                        .9, (25, 25, 25), 2)
            for line in range(6):
                cv2.line(image, (x + 25, 150 + line * 35), (x + 330, 150 + line * 35),
                         (70, 70, 70), 2)
            writer.write(image)
    finally:
        writer.release()
    frames, metadata = inspect_video(video, every_n=3, interval_s=.5)
    result = report(frames, metadata)
    result["video_sha256"] = hashlib.sha256(video.read_bytes()).hexdigest()
    result["generator"] = "synthetic rectangles and text"
    (directory / "video-report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "frames"}, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
