"""P2.12 public proxy v2: Open Images negatives (screens, books, boxes, tablets).

Deterministic selection (seeded by SHA-256, never by model output), individual
Flickr license verification, source object masks, one image per author.
Heavy files live outside the repository (see CORPUS); light evidence is stored in
data/p212_public_proxy_v2/negatives.json.
"""

import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.request import Request, urlopen
import zipfile

REPO = Path(__file__).resolve().parents[2]
V1 = REPO / "data" / "p212_public_proxy_v1"
STAGING = REPO / "data" / "p212_public_proxy_v2_staging"
META = REPO / "data" / "p212_public_proxy_v2"
CORPUS = Path(os.environ.get("LOCALAPPDATA", str(REPO))) / "VeriFlowX-P212-public" / "corpus-v2"
SEED = "P212-public-proxy-v2-negatives-2026-12-21"
LICENSE = "https://creativecommons.org/licenses/by/2.0/"
IMAGE_URL = "https://s3.amazonaws.com/open-images-dataset/validation/{}.jpg"
MASK_ZIP_URL = "https://storage.googleapis.com/openimages/v5/validation-masks/validation-masks-{}.zip"
# Scenario -> (class MID, per-category target, minimum mask area fraction of the image)
CATEGORIES = {
    "negative_screen": ("/m/01c648", 14, 0.08),
    "negative_book": ("/m/0bt_c3", 14, 0.08),
    "negative_box": ("/m/025dyy", 14, 0.08),
    "negative_tablet": ("/m/0bh9flk", 9, 0.03),
}
OVERSAMPLE = 2  # candidates fetched per target slot, to absorb license/visual rejections
# Pre-registered screen-state rule on the mean gray level inside the source mask.
SCREEN_DARK_MAX, SCREEN_LIGHT_MIN = 70.0, 110.0


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rank(image_id):
    return hashlib.sha256(f"{SEED}:{image_id}".encode()).hexdigest()


def already_used():
    used = set()
    for path in (V1 / "manifest-v1.json",):
        used |= {row["id"].removeprefix("openimages_") for row in json.loads(path.read_text(encoding="utf-8"))["frames"]
                 if row["id"].startswith("openimages_")}
    used |= {row["id"] for row in json.loads((STAGING / "manifest-candidates.json").read_text(encoding="utf-8"))["records"]}
    used |= set(json.loads((V1 / "rejected-rights-check.json").read_text(encoding="utf-8")))
    return used


def select_candidates():
    meta = {}
    with (V1 / "validation-images-with-rotation.csv").open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            meta[row["ImageID"]] = row
    rows = {}
    with (V1 / "validation-annotations-object-segmentation.csv").open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            rows.setdefault((row["ImageID"], row["LabelName"]), []).append(row)
    used = already_used()
    chosen, authors = [], set()
    for scenario, (label, target, min_area) in CATEGORIES.items():
        pool = []
        for (image_id, name), masks in rows.items():
            if name != label or image_id in used or image_id not in meta or meta[image_id]["License"] != LICENSE:
                continue
            area = sum((float(m["BoxXMax"]) - float(m["BoxXMin"])) * (float(m["BoxYMax"]) - float(m["BoxYMin"]))
                       for m in masks)
            if area >= min_area:
                pool.append(image_id)
        taken = 0
        for image_id in sorted(pool, key=rank):
            author = meta[image_id]["AuthorProfileURL"]
            if author in authors:
                continue
            authors.add(author)
            chosen.append({"id": image_id, "scenario": scenario, "label": label, "author_profile": author,
                           "masks": [m["MaskPath"] for m in rows[(image_id, label)]]})
            taken += 1
            if taken >= target * OVERSAMPLE:
                break
    return chosen, meta


def fetch(url, destination, retries=3):
    destination = Path(destination)
    if destination.exists():
        return destination
    for attempt in range(retries):
        try:
            with urlopen(Request(url, headers={"User-Agent": "VeriFlowX-P212/1.0"}), timeout=60) as response:
                data = response.read()
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
            return destination
        except OSError:
            time.sleep(2 * (attempt + 1))
    raise OSError(f"download failed: {url}")


def verify_license(item):
    image_id, row = item
    try:
        request = Request(row["OriginalLandingURL"], headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(request, timeout=25) as response:
            page = response.read(1_000_000)
        if not re.search(rb'"license"\s*:\s*"https://creativecommons\.org/licenses/by/2\.0/"', page):
            return image_id, {"verified": False, "error": "Flickr page does not show CC BY 2.0"}
        return image_id, {"verified": True, "license": LICENSE, "landing_url": row["OriginalLandingURL"],
                          "landing_sha256": hashlib.sha256(page).hexdigest(), "author": row["Author"],
                          "author_profile": row["AuthorProfileURL"], "original_url": row["OriginalURL"]}
    except Exception as exc:  # network/404: the candidate is rejected, never accepted by default
        return image_id, {"verified": False, "error": f"{type(exc).__name__}: {exc}"}


def build(corpus=CORPUS):
    import cv2
    import numpy as np

    corpus = Path(corpus)
    candidates, meta = select_candidates()
    images, objects = corpus / "negatives" / "images", corpus / "negatives" / "object_masks"
    zips = corpus / "negatives" / "mask_zips"
    for candidate in candidates:
        fetch(IMAGE_URL.format(candidate["id"]), images / f"{candidate['id']}.jpg")
    for prefix in sorted({c["id"][0] for c in candidates}):
        fetch(MASK_ZIP_URL.format(prefix), zips / f"validation-masks-{prefix}.zip")
    with ThreadPoolExecutor(max_workers=4) as pool:
        rights = dict(pool.map(verify_license, [(c["id"], meta[c["id"]]) for c in candidates]))
    metadata_sha = sha(V1 / "validation-images-with-rotation.csv")
    records, rejected = [], {}
    per_scenario = {}
    for candidate in candidates:
        image_id, scenario = candidate["id"], candidate["scenario"]
        evidence = rights[image_id]
        if not evidence["verified"]:
            rejected[image_id] = evidence
            continue
        if per_scenario.get(scenario, 0) >= CATEGORIES[scenario][1]:
            continue
        image = cv2.imread(str(images / f"{image_id}.jpg"))
        if image is None:
            rejected[image_id] = {"verified": False, "error": "unreadable image"}
            continue
        with zipfile.ZipFile(zips / f"validation-masks-{image_id[0]}.zip") as archive:
            originals = [(name, archive.read(name)) for name in candidate["masks"]]
        aligned = np.zeros(image.shape[:2], np.uint8)
        for name, raw in originals:
            decoded = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
            if decoded is None or not np.any(decoded):
                raise ValueError(f"empty source mask {name}")
            aligned |= (cv2.resize(decoded, (image.shape[1], image.shape[0]),
                                   interpolation=cv2.INTER_NEAREST) > 0).astype(np.uint8) * 255
        mask_path = objects / f"{image_id}.png"
        mask_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(mask_path), aligned)
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        mean_gray = float(gray[aligned > 0].mean())
        sub = scenario
        if scenario == "negative_screen":
            sub = ("negative_screen_dark" if mean_gray <= SCREEN_DARK_MAX else
                   "negative_screen_light" if mean_gray >= SCREEN_LIGHT_MIN else "negative_screen_ambiguous")
        per_scenario[scenario] = per_scenario.get(scenario, 0) + 1
        records.append({
            "id": f"openimages_{image_id}", "image_id": image_id, "dataset": "OpenImagesV7_validation",
            "positive": False, "scenario_candidate": sub, "source_category": scenario, "label_mid": candidate["label"],
            "source_id": f"oi_{image_id}", "session_id": None, "provenance_group": candidate["author_profile"],
            "image": f"negatives/images/{image_id}.jpg", "image_sha256": sha(images / f"{image_id}.jpg"),
            "object_mask": f"negatives/object_masks/{image_id}.png", "object_mask_sha256": sha(mask_path),
            "width": int(image.shape[1]), "height": int(image.shape[0]), "mask_mean_gray": round(mean_gray, 1),
            "source_masks": [{"path": n, "sha256": hashlib.sha256(r).hexdigest()} for n, r in originals],
            "mask_zip": f"negatives/mask_zips/validation-masks-{image_id[0]}.zip",
            "mask_zip_sha256": sha(zips / f"validation-masks-{image_id[0]}.zip"),
            "license": "CC-BY-2.0", "license_evidence": evidence, "author": evidence["author"],
            "human_review": {"document_absent": "pending", "category": "pending", "visual_prescreen": "pending"}})
    META.mkdir(parents=True, exist_ok=True)
    report = {"schema": "P212-public-proxy-v2-negatives", "seed": SEED, "metadata_csv_sha256": metadata_sha,
              "selection_rule": "per category: CC-BY-2.0 per CSV, mask area >= threshold, one image per author, "
                                "SHA-256(seed:id) order, excluding every image already used or rejected in v1/staging; "
                                "Flickr page confirmed per image; no model output used",
              "screen_state_rule": {"dark_max_mean_gray": SCREEN_DARK_MAX, "light_min_mean_gray": SCREEN_LIGHT_MIN},
              "records": records, "rejected_license": rejected}
    (META / "negatives.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    counts = {}
    for r in records:
        counts[r["scenario_candidate"]] = counts.get(r["scenario_candidate"], 0) + 1
    return {"selected": len(records), "license_rejected": len(rejected), "by_scenario": counts,
            "authors": len({r["provenance_group"] for r in records})}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    print(json.dumps(build(parser.parse_args().corpus), indent=2))
