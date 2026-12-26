"""Verify P2.9 corpus hashes, source partitions and DEV mask regeneration."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import cv2

from scripts.v3_cv.p29_data import render
from scripts.v3_cv.synthetic import partition


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify(old_train, old_dev, new_train, new_dev, destination):
    roots = [Path(old_train), Path(old_dev), Path(new_train), Path(new_dev)]
    manifests = [json.loads((root / "manifest.json").read_text(encoding="utf-8")) for root in roots]
    groups = [{row["source_id"] for row in rows} for rows in manifests]
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            if groups[i] & groups[j]:
                raise ValueError("Source commune entre corpus")
    for root, rows, split in zip(roots, manifests, ("TRAIN", "DEV", "TRAIN", "DEV")):
        if any(row["split"] != split or partition(row["source_id"]) != split for row in rows):
            raise ValueError("Partition erronée")
    for row in manifests[2]:
        for field in ("image", "mask"):
            path = roots[2] / row[field]
            if path.name != row[field] or sha(path) != row[field + "_sha256"]:
                raise ValueError("Paire TRAIN corrompue")
        mask = cv2.imread(str(roots[2] / row["mask"]), cv2.IMREAD_GRAYSCALE)
        _, expected, _ = render(row["source_id"], row["scenario"], row["frame"])
        if mask is None or not ((mask > 127) == (expected > 0)).all():
            raise ValueError("Masque TRAIN différent du générateur")
    for row in manifests[3]:
        video = roots[3] / row["video"]
        if video.name != row["video"] or sha(video) != row["video_sha256"]:
            raise ValueError("Vidéo DEV corrompue")
        if len(row["frames"]) != 8:
            raise ValueError("Nombre de frames DEV inattendu")
        for label in row["frames"]:
            _, mask, _ = render(row["source_id"], row["scenario"], label["index"])
            if hashlib.sha256(mask.tobytes()).hexdigest() != label["mask_sha256"]:
                raise ValueError("Masque DEV différent du générateur")
    result = dict(historical_train_manifest_sha256=sha(roots[0] / "manifest.json"),
                  historical_dev_manifest_sha256=sha(roots[1] / "manifest.json"),
                  new_train_manifest_sha256=sha(roots[2] / "manifest.json"),
                  new_dev_manifest_sha256=sha(roots[3] / "manifest.json"),
                  historical_train_frames=len(manifests[0]), historical_dev_frames=sum(len(x["frames"]) for x in manifests[1]),
                  new_train_frames=len(manifests[2]), new_train_sources=len(groups[2]),
                  new_dev_videos=len(manifests[3]), new_dev_frames=sum(len(x["frames"]) for x in manifests[3]),
                  new_train_scenarios=dict(Counter(row["scenario"] for row in manifests[2])),
                  new_dev_scenarios=dict(Counter(row["scenario"] for row in manifests[3])))
    Path(destination).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old_train", "old_dev", "new_train", "new_dev", "destination"):
        parser.add_argument(name, type=Path)
    print(json.dumps(verify(**vars(parser.parse_args())), indent=2))
