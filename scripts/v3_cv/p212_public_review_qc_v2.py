"""Validate the human CVAT review of the public proxy v2 against the immutable manifest.

Usage: python -m scripts.v3_cv.p212_public_review_qc_v2 DEV=dev.xml VAL=val.xml TRAIN=train.xml decisions.csv
Refuses a missing image, a changed size, an out-of-frame polygon, an accepted positive
without exactly one page polygon, an accepted negative with a page polygon, or a
required decision without reviewer id. Writes data/p212_public_proxy_v2/review-qc-v2.json.
"""

import csv
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import cv2
import numpy as np

from scripts.v3_cv.p212_public_v2 import META, sha_file

LABELS = {"document_page_extent", "screen", "book", "box", "tablet"}
CONDITIONS = ("low_light", "strong_perspective", "blur", "cluttered_background")


def truthy(value):
    return str(value).strip().lower() in {"yes", "true", "1"}


def parse_xml(path, rows_by_name):
    images = {}
    for image in ET.parse(path).getroot().findall("./image"):
        row = rows_by_name.get(image.get("name"))
        if row is None or (int(image.get("width")), int(image.get("height"))) != (row["width"], row["height"]):
            raise ValueError(f"CVAT image unknown or resized: {image.get('name')}")
        shapes = []
        for polygon in image.findall("polygon"):
            if polygon.get("label") not in LABELS:
                raise ValueError(f"Unexpected label {polygon.get('label')}")
            points = np.array([[float(v) for v in p.split(",")] for p in polygon.get("points").split(";")], np.float32)
            if (len(points) < 3 or not np.isfinite(points).all() or (points < 0).any() or
                    (points[:, 0] >= row["width"]).any() or (points[:, 1] >= row["height"]).any() or
                    cv2.contourArea(points) <= 0):
                raise ValueError(f"Invalid polygon in {row['id']}")
            attrs = {a.get("name"): (a.text or "").strip().lower() == "true" for a in polygon.findall("attribute")}
            shapes.append({"label": polygon.get("label"), "attrs": attrs, "occluded": polygon.get("occluded") == "1"})
        images[row["id"]] = shapes
    return images


def validate(xml_by_split, decisions_csv, meta=META):
    manifest = json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))
    rows = {r["id"]: r for r in manifest["frames"]}
    by_name = {Path(r["image"]).name: r for r in rows.values()}
    shapes = {}
    for split, path in xml_by_split.items():
        parsed = parse_xml(path, {n: r for n, r in by_name.items() if r["split"] == split})
        shapes.update(parsed)
    with open(decisions_csv, newline="", encoding="utf-8-sig") as stream:
        decisions = {d["id"]: d for d in csv.DictReader(stream)}
    if set(decisions) != set(rows):
        raise ValueError("decision table does not list exactly the manifest images")
    counts = {"required": 0, "reviewed": 0, "accepted": 0, "rejected": 0}
    per_split = {s: {"required": 0, "reviewed": 0, "accepted": 0} for s in ("TRAIN", "VAL", "DEV")}
    conditions = {c: 0 for c in CONDITIONS}
    occluded = tagged_ok = dev_val_pos = 0
    negatives = {"required": 0, "reviewed": 0, "accepted": 0}
    for id_, row in rows.items():
        d = decisions[id_]
        required = d["review_required"].strip().lower() == "yes"
        status = d["review_status"].strip().lower()
        if not required and status == "unreviewed":
            continue
        if status not in {"accepted", "rejected"} or not d["reviewer_id"].strip():
            if required:
                continue  # counted as not reviewed below
            raise ValueError(f"invalid decision for {id_}")
        if id_ not in shapes:
            raise ValueError(f"no CVAT image for reviewed {id_}")
        pages = [s for s in shapes[id_] if s["label"] == "document_page_extent"]
        if status == "accepted":
            if row["positive"] and (len(pages) != 1 or not truthy(d["mask_accepted"])):
                raise ValueError(f"accepted positive needs one polygon and mask_accepted: {id_}")
            if not row["positive"] and (pages or not truthy(d["document_absent"])):
                raise ValueError(f"accepted negative needs document_absent and no page polygon: {id_}")
        counts["reviewed"] += 1
        counts["accepted" if status == "accepted" else "rejected"] += 1
        per_split[row["split"]]["reviewed"] += 1
        per_split[row["split"]]["accepted"] += status == "accepted"
        if not row["positive"]:
            negatives["reviewed"] += 1
            negatives["accepted"] += status == "accepted"
        elif row["split"] in ("VAL", "DEV") and status == "accepted":
            dev_val_pos += 1
            page = pages[0]
            tagged_ok += bool(page["attrs"].get("visible_extent_correct"))
            occluded += page["occluded"]
            for c in CONDITIONS:
                conditions[c] += bool(page["attrs"].get(c))
    for id_, row in rows.items():
        d = decisions[id_]
        if d["review_required"].strip().lower() == "yes":
            counts["required"] += 1
            per_split[row["split"]]["required"] += 1
            if not row["positive"]:
                negatives["required"] += 1
    done = lambda s: per_split[s]["required"] and per_split[s]["reviewed"] == per_split[s]["required"]
    def train_positive_decisions(*statuses):
        return sum(1 for i, r in rows.items() if r["split"] == "TRAIN" and r["positive"]
                   and decisions[i]["review_status"].strip().lower() in statuses)
    train_positives = sum(1 for r in rows.values() if r["split"] == "TRAIN" and r["positive"])
    train_reviewed = train_positive_decisions("accepted", "rejected")
    train_accepted = train_positive_decisions("accepted")
    report = {
        "manifest_sha256": sha_file(meta / "manifest-v2.json"), "decisions_sha256": sha_file(decisions_csv),
        "counts": counts, "per_split": per_split, "negatives": negatives,
        "dev_val_fully_reviewed": bool(done("DEV") and done("VAL")),
        "dev_val": {"DEV": per_split["DEV"], "VAL": per_split["VAL"]},
        "train_sample_share": round(train_reviewed / max(train_positives, 1), 3),
        "train_sample_accept_rate": round(train_accepted / max(train_reviewed, 1), 3),
        "train_fully_reviewed": bool(train_positives and train_reviewed == train_positives),
        "negatives_fully_reviewed": bool(negatives["required"] and negatives["reviewed"] == negatives["required"]),
        "condition_tags_set": bool(dev_val_pos and tagged_ok == dev_val_pos),
        "dev_val_positive_conditions": {"accepted_positives": dev_val_pos, "occluded": occluded, **conditions},
        "single_reviewer_note": "inter-annotator IoU is not available and is not claimed"}
    (meta / "review-qc-v2.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


if __name__ == "__main__":
    args = sys.argv[1:]
    xmls = dict(a.split("=", 1) for a in args[:-1])
    print(json.dumps(validate({k: Path(v) for k, v in xmls.items()}, Path(args[-1])), indent=1))
