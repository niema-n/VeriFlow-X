"""Validate a human CVAT review against immutable P212-public-proxy-v1 sources."""

import argparse
import csv
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import cv2
import numpy as np

from scripts.v3_cv.p212_corpus import sha
from scripts.v3_cv.p212_public_proxy import ROOT, validate_manifest


LABELS = {"document_page_extent", "screen", "book", "box", "tablet"}


def validate(review_xml, review_csv, root=ROOT):
    root = Path(root)
    proof = validate_manifest(root)
    manifest = json.loads((root / "manifest-v1.json").read_text(encoding="utf-8"))
    expected = {Path(r["image"]).name: r for r in manifest["frames"]}
    tree = ET.parse(review_xml)
    images = tree.findall("./image")
    if len(images) != len(expected) or {x.get("name") for x in images} != set(expected):
        raise ValueError("CVAT: images missing, added, or duplicated")
    with open(review_csv, newline="", encoding="utf-8-sig") as stream:
        reviews = list(csv.DictReader(stream))
    if len(reviews) != len(expected) or {r["id"] for r in reviews} != {r["id"] for r in manifest["frames"]}:
        raise ValueError("Review decisions do not match 21 sources")
    decisions = {r["id"]: r for r in reviews}
    counts = {"reviewed": 0, "accepted": 0, "rejected": 0, "polygons": 0}
    for image in images:
        row = expected[image.get("name")]
        if (int(image.get("width")) != row["width"] or
                int(image.get("height")) != row["height"]):
            raise ValueError(f"CVAT dimension mismatch: {row['id']}")
        decision = decisions[row["id"]]
        status = decision["review_status"].strip().lower()
        if status not in {"accepted", "rejected"} or not decision["reviewer_id"].strip():
            raise ValueError(f"Human review missing: {row['id']}")
        counts["reviewed"] += 1
        counts[status] += 1
        page_shapes = []
        for polygon in image.findall("polygon"):
            label = polygon.get("label")
            if label not in LABELS:
                raise ValueError(f"Unexpected label: {label}")
            points = np.array([[float(v) for v in pair.split(",")]
                               for pair in polygon.get("points", "").split(";")], dtype=np.float32)
            if (points.ndim != 2 or points.shape[1] != 2 or len(points) < 3 or
                    not np.isfinite(points).all() or
                    (points[:, 0] < 0).any() or (points[:, 0] >= row["width"]).any() or
                    (points[:, 1] < 0).any() or (points[:, 1] >= row["height"]).any() or
                    cv2.contourArea(points) <= 0):
                raise ValueError(f"Invalid polygon: {row['id']}")
            if label == "document_page_extent":
                page_shapes.append(points)
            counts["polygons"] += 1
        if status == "accepted":
            if row["positive"] and len(page_shapes) != 1:
                raise ValueError(f"Expected one reviewed page polygon: {row['id']}")
            if not row["positive"] and page_shapes:
                raise ValueError(f"Negative contains a document polygon: {row['id']}")
            if decision["mask_accepted"].strip().lower() not in {"yes", "true", "1"}:
                raise ValueError(f"Mask approval missing: {row['id']}")
    return {"source_manifest_sha256": proof["manifest_sha256"],
            "cvat_xml_sha256": sha(review_xml), "review_csv_sha256": sha(review_csv), **counts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("review_xml", type=Path)
    parser.add_argument("review_csv", type=Path)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    print(json.dumps(validate(args.review_xml, args.review_csv, args.root), indent=2))
