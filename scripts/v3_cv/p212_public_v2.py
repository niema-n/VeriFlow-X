"""Build the P2.12 public proxy v2 corpus from the official SmartDoc 2015 archive.

Pre-registered rules live in data/p212_public_proxy_v2/protocol-v2.1.json. Nothing
here reads model outputs: partitions, frame choice and deduplication depend only on
identifiers, ground-truth quadrilaterals and pixel statistics. Heavy files are kept
outside the repository (CORPUS); the manifest and evidence stay under data/.
"""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile

REPO = Path(__file__).resolve().parents[2]
META = REPO / "data" / "p212_public_proxy_v2"
BASE = Path(os.environ.get("LOCALAPPDATA", str(REPO))) / "VeriFlowX-P212-public"
CORPUS = BASE / "corpus-v2"
SEED = "P212-public-proxy-v2-2026-12-21"
VIDEO_RE = re.compile(r"(?:^|/)(?P<bg>background\d+)/(?P<doc>[a-z]+\d+)\.avi$")
GT_RE = re.compile(r"(?:^|/)(?P<bg>background\d+)/(?P<doc>[a-z]+\d+)\.gt\.xml$")
DOC_RE = re.compile(r"^(?P<kind>[a-z]+)(?P<number>\d+)$")
FRAMES_PER_VIDEO = 5
CANDIDATE_STEP = 3          # descriptors are computed on every 3rd valid frame only
MIN_DHASH_DISTANCE = 20     # of 256 bits (about 8%); closer frames of one physical document are duplicates
FEATURE_SCALE = (0.5, 0.15, 0.15, 10.0, 0.15, 0.15, 0.7, 25.0)  # fixed, pre-registered


def sha_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def doc_rank(doc_id):
    return hashlib.sha256(f"{SEED}:{doc_id}".encode()).hexdigest()


def layout(names):
    """Pair every video with its ground-truth file; refuse any orphan."""
    videos, truths = {}, {}
    for name in names:
        if m := VIDEO_RE.search(name):
            videos[(m["bg"], m["doc"])] = name
        elif m := GT_RE.search(name):
            truths[(m["bg"], m["doc"])] = name
    if set(videos) != set(truths):
        raise ValueError(f"videos/ground truth mismatch: {sorted(set(videos) ^ set(truths))[:5]}")
    return {key: {"video": videos[key], "gt": truths[key]} for key in sorted(videos)}


def partition_plan(pairs):
    """pairs: iterable of (background, document). Returns (doc_split, bg_split, retained)."""
    docs = sorted({d for _, d in pairs})
    kinds = {}
    for doc in docs:
        kinds.setdefault(DOC_RE.match(doc)["kind"], []).append(doc)
    doc_split = {}
    for kind, members in kinds.items():
        if len(members) != 5:
            raise ValueError(f"{kind}: expected 5 physical documents, found {len(members)}")
        ordered = sorted(members, key=doc_rank)
        for doc in ordered[:3]:
            doc_split[doc] = "TRAIN"
        doc_split[ordered[3]] = "VAL"
        doc_split[ordered[4]] = "DEV"
    backgrounds = sorted({b for b, _ in pairs})
    if len(backgrounds) < 4:
        raise ValueError(f"expected at least 4 backgrounds, found {backgrounds}")
    # one background each for VAL and DEV, all the others (lexical order) for TRAIN
    bg_split = dict(zip(backgrounds, ["TRAIN"] * (len(backgrounds) - 2) + ["VAL", "DEV"]))
    retained = [(b, d) for b, d in sorted(pairs) if bg_split[b] == doc_split[d]]
    return doc_split, bg_split, retained


def read_gt(path):
    frames = []
    for frame in ET.parse(path).getroot().iter("frame"):
        points = {p.get("name"): (float(p.get("x")), float(p.get("y"))) for p in frame.findall("point")}
        if set(points) != {"tl", "tr", "br", "bl"}:
            continue
        frames.append({"index": int(frame.get("index")), "rejected": frame.get("rejected") != "false",
                       "quad": [points[k] for k in ("tl", "tr", "br", "bl")]})
    return sorted(frames, key=lambda f: f["index"])


def quad_inside(quad, width, height):
    return all(0 <= x < width and 0 <= y < height for x, y in quad)


def quad_area(quad):
    return 0.5 * abs(sum(quad[i][0] * quad[(i + 1) % 4][1] - quad[(i + 1) % 4][0] * quad[i][1] for i in range(4)))


def valid_frames(gt, width, height):
    """Accepted GT frames with all four corners inside the picture, first/last excluded."""
    inner = gt[1:-1]
    return [f for f in inner if not f["rejected"] and quad_inside(f["quad"], width, height)
            and quad_area(f["quad"]) > 0.02 * width * height]


def temporal_bins(frames, count=FRAMES_PER_VIDEO):
    size = len(frames) / count
    return [frames[int(i * size):int((i + 1) * size)] for i in range(count)]


def dist(a, b):
    return math.sqrt(sum(((x - y) / s) ** 2 for x, y, s in zip(a, b, FEATURE_SCALE)))


def choose(bin_candidates, taken_features, taken_hashes):
    """Farthest-point choice inside one temporal bin, skipping near-duplicate hashes."""
    def far(c):
        return min((dist(c["features"], t) for t in taken_features), default=1e9)

    for candidate in sorted(bin_candidates, key=lambda c: (-far(c), c["index"])):
        if all(hamming(candidate["dhash"], h) >= MIN_DHASH_DISTANCE for h in taken_hashes):
            return candidate
    return None


def hamming(a, b):
    return bin(a ^ b).count("1")


def dhash(gray):
    import cv2
    small = cv2.resize(gray, (17, 16), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    return sum(int(bit) << i for i, bit in enumerate(bits))


def features(gray, quad):
    """Geometry, blur and light of the page: [log area, log top/bottom, log left/right,
    top-edge angle, cx, cy, log sharpness, mean gray]. All in 960-px-wide coordinates."""
    import cv2
    import numpy as np
    height, width = gray.shape
    (tl, tr, br, bl) = quad
    length = lambda p, q: math.hypot(p[0] - q[0], p[1] - q[1]) + 1e-6
    mask = np.zeros(gray.shape, np.uint8)
    cv2.fillConvexPoly(mask, np.rint(np.asarray(quad)).astype(np.int32), 255)
    x0, y0 = max(int(min(p[0] for p in quad)), 0), max(int(min(p[1] for p in quad)), 0)
    x1, y1 = min(int(max(p[0] for p in quad)) + 1, width), min(int(max(p[1] for p in quad)) + 1, height)
    lap = cv2.Laplacian(gray[y0:y1, x0:x1], cv2.CV_32F)
    inside = mask[y0:y1, x0:x1] > 0
    sharp = float(lap[inside].var()) if inside.any() else 0.0
    cx = sum(p[0] for p in quad) / 4 / width
    cy = sum(p[1] for p in quad) / 4 / height
    return (math.log(quad_area(quad) / (width * height)),
            math.log(length(tl, tr) / length(bl, br)), math.log(length(tl, bl) / length(tr, br)),
            math.degrees(math.atan2(tr[1] - tl[1], tr[0] - tl[0])), cx, cy,
            math.log(sharp + 1.0), float(gray[mask > 0].mean()) if mask.any() else 0.0)


def rasterize(quad, height, width):
    import cv2
    import numpy as np
    mask = np.zeros((height, width), np.uint8)
    cv2.fillConvexPoly(mask, np.rint(np.asarray(quad)).astype(np.int32), 255)
    return mask


def process_video(video_path, gt_frames, taken_hashes):
    """Sequential decode; descriptors only on candidate frames; returns chosen frames with pixels."""
    import cv2
    capture = cv2.VideoCapture(str(video_path), cv2.CAP_FFMPEG)
    width, height = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    valid = valid_frames(gt_frames, width, height)
    if count != len(gt_frames) or len(valid) < FRAMES_PER_VIDEO * 4:
        capture.release()
        raise ValueError(f"{video_path.name}: {count} frames, {len(gt_frames)} GT, {len(valid)} valid")
    bins = temporal_bins(valid)
    candidate_index = {f["index"]: (b, f) for b, members in enumerate(bins) for f in members[::CANDIDATE_STEP]}
    scale = 960 / width
    found, pixels = {b: [] for b in range(FRAMES_PER_VIDEO)}, {}
    for index in range(1, count + 1):
        ok, image = capture.read()
        if not ok:
            capture.release()
            raise ValueError(f"unreadable frame {index} in {video_path.name}")
        if index in candidate_index:
            b, f = candidate_index[index]
            gray = cv2.cvtColor(cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA),
                                cv2.COLOR_BGR2GRAY)
            quad = [(x * scale, y * scale) for x, y in f["quad"]]
            found[b].append({"index": index, "features": features(gray, quad), "dhash": dhash(gray), "gt": f})
            pixels[index] = image
    capture.release()
    chosen, feats, hashes = [], [], list(taken_hashes)
    for b in (2, 0, 4, 1, 3):  # centre first, then the extremes, then the in-between bins
        pick = choose(found[b], feats, hashes)
        if pick is None:
            continue
        chosen.append({**pick, "bin": b, "image": pixels[pick["index"]]})
        feats.append(pick["features"])
        hashes.append(pick["dhash"])
    return sorted(chosen, key=lambda c: c["index"]), (width, height, count, len(valid))


def corpus_tags(rows):
    """Objective, descriptive tags from corpus quantiles. They never qualify a stratum."""
    import numpy as np
    sharp = np.array([r["features"]["log_sharpness"] for r in rows])
    gray = np.array([r["features"]["mean_gray"] for r in rows])
    low_blur, low_light = float(np.quantile(sharp, 0.2)), float(np.quantile(gray, 0.2))
    for r in rows:
        f = r["features"]
        r["auto_tags"] = {"blur_candidate": f["log_sharpness"] <= low_blur,
                          "low_light_candidate": f["mean_gray"] <= low_light,
                          "perspective_candidate": max(abs(f["log_top_bottom"]), abs(f["log_left_right"])) >= 0.15,
                          "small_page_candidate": f["log_area"] <= -1.6}
    return {"blur_log_sharpness_p20": low_blur, "mean_gray_p20": low_light}


def build_positives(archive_dir, corpus=CORPUS):
    """archive_dir holds the extracted GT XML files and the videos of retained pairs."""
    import cv2
    archive_dir, corpus = Path(archive_dir), Path(corpus)
    names = [p.relative_to(archive_dir).as_posix() for p in archive_dir.rglob("*") if p.is_file()]
    pairs = layout(names)
    doc_split, bg_split, retained = partition_plan(list(pairs))
    (corpus / "frames").mkdir(parents=True, exist_ok=True)
    (corpus / "page_masks").mkdir(exist_ok=True)
    rows, hashes_by_doc, exclusions = [], {}, []
    for bg, doc in sorted(retained, key=lambda p: doc_rank(p[1] + p[0])):
        item = pairs[(bg, doc)]
        video, gt_path = archive_dir / item["video"], archive_dir / item["gt"]
        video_sha, gt_sha = sha_file(video), sha_file(gt_path)
        hashes = hashes_by_doc.setdefault(doc, [])
        chosen, (width, height, count, n_valid) = process_video(video, read_gt(gt_path), hashes)
        if len(chosen) < FRAMES_PER_VIDEO:
            exclusions.append({"video": item["video"], "reason": "fewer than 5 non-duplicate frames",
                               "kept": len(chosen)})
        for c in chosen:
            hashes.append(c["dhash"])
            stem = f"smartdoc_{doc}_{bg}_{c['index']:04}"
            image_path, mask_path = corpus / "frames" / f"{stem}.png", corpus / "page_masks" / f"{stem}.png"
            quad = c["gt"]["quad"]
            if not (cv2.imwrite(str(image_path), c["image"]) and
                    cv2.imwrite(str(mask_path), rasterize(quad, height, width))):
                raise OSError(stem)
            names_ = ("log_area", "log_top_bottom", "log_left_right", "top_edge_angle_deg", "cx", "cy",
                      "log_sharpness", "mean_gray")
            rows.append({
                "id": stem, "dataset": "SmartDoc2015Challenge1_full", "real_acquisition": True,
                "document_content": "printed_public_document_not_invoice", "positive": True,
                "document_kind": DOC_RE.match(doc)["kind"], "source_id": f"smartdoc_{doc}",
                "session_id": f"smartdoc_{doc}_{bg}", "provenance_group": f"smartdoc_{doc}",
                "background": bg, "split": doc_split[doc], "image": f"frames/{stem}.png",
                "image_sha256": sha_file(image_path), "mask": f"page_masks/{stem}.png",
                "mask_sha256": sha_file(mask_path), "width": width, "height": height,
                "video": item["video"], "video_sha256": video_sha, "gt_sha256": gt_sha,
                "frame_index_1_based": c["index"], "temporal_bin": c["bin"],
                "video_frames": count, "valid_frames": n_valid,
                "features": dict(zip(names_, c["features"])), "dhash256": f"{c['dhash']:064x}",
                "annotation": {"type": "source_quadrilateral", "corners_tl_tr_br_bl": quad, "gt_file": item["gt"],
                               "mask_semantics": "page_quadrilateral_extent_incl_occluded_part",
                               "rasterization": "cv2.fillConvexPoly on rounded corners (v1 convention)"},
                "license": "CC-BY-4.0", "license_url": "https://zenodo.org/records/1230218",
                "human_review": "pending"})
    stats = corpus_tags(rows)
    return rows, {"doc_split": doc_split, "background_split": bg_split, "retained_videos": len(retained),
                  "discarded_cross_videos": len(pairs) - len(retained), "exclusions": exclusions, "quantiles": stats}


def apply_prescreen(records, prescreen):
    out, excluded = [], []
    for r in records:
        decision = prescreen["decisions"].get(r["image_id"][:6])
        if decision and decision["action"] == "exclude":
            excluded.append({"id": r["id"], "note": decision["note"]})
            continue
        r = dict(r)
        if decision:
            r["prescreen"] = decision
            if decision["action"] == "recategorize":
                r["scenario_candidate"] = decision["scenario"]
        out.append(r)
    return out, excluded


def negative_family(scenario):
    return scenario.split("_")[1] if scenario.startswith("negative_") else scenario


def assign_negative_splits(records):
    """Whole authors go to one split; within each category family the author groups
    are ranked by SHA-256 and cut 70/15/15, keeping one author in VAL and DEV when n >= 4."""
    families = {}
    for r in records:
        families.setdefault(negative_family(r.get("scenario_candidate", "")), set()).add(r["provenance_group"])
    cut = {}
    for family, authors in families.items():
        ranked = sorted(authors, key=doc_rank)
        n = len(ranked)
        n_val = max(1, round(0.15 * n)) if n >= 4 else 0
        n_dev = max(1, round(0.15 * n)) if n >= 4 else 0
        for i, author in enumerate(ranked):
            cut[(family, author)] = "TRAIN" if i < n - n_val - n_dev else "VAL" if i < n - n_dev else "DEV"
    # an author photographed in two families must stay in one split: first family wins
    owner = {}
    for r in records:
        owner.setdefault(r["provenance_group"], cut[(negative_family(r.get("scenario_candidate", "")), r["provenance_group"])])
    for r in records:
        r["split"] = owner[r["provenance_group"]]
    return records


def check_no_leakage(rows):
    seen = {}
    for r in rows:
        for key in ("source_id", "session_id", "provenance_group"):
            if r.get(key):
                tag = (key, r[key])
                if seen.setdefault(tag, r["split"]) != r["split"]:
                    raise ValueError(f"leakage across partitions: {tag}")
        if r["positive"]:
            tag = ("document", r["source_id"])
            if seen.setdefault(tag, r["split"]) != r["split"]:
                raise ValueError(f"document in two partitions: {tag}")
    return True


def coverage(rows):
    splits = ("TRAIN", "VAL", "DEV")
    out = {"images": {s: sum(r["split"] == s for r in rows) for s in splits}}
    out["positives"] = {s: sum(r["split"] == s and r["positive"] for r in rows) for s in splits}
    out["negatives"] = {s: sum(r["split"] == s and not r["positive"] for r in rows) for s in splits}
    out["independent_sources"] = {s: len({r["source_id"] for r in rows if r["split"] == s}) for s in splits}
    out["independent_physical_documents"] = {s: len({r["source_id"] for r in rows if r["split"] == s and r["positive"]})
                                             for s in splits}
    out["independent_videos"] = {s: len({r["video"] for r in rows if r["split"] == s and r["positive"]}) for s in splits}
    out["negative_authors"] = {s: len({r["provenance_group"] for r in rows if r["split"] == s and not r["positive"]})
                               for s in splits}
    out["backgrounds"] = {s: sorted({r["background"] for r in rows if r["split"] == s and r["positive"]}) for s in splits}
    out["document_kinds"] = {s: sorted({r["document_kind"] for r in rows if r["split"] == s and r["positive"]}) for s in splits}
    scenarios = {}
    for r in rows:
        key = r["scenario_candidate"] if not r["positive"] else "positive_reference"
        scenarios.setdefault(key, {s: 0 for s in splits})[r["split"]] += 1
        if r["positive"]:
            for tag, on in r["auto_tags"].items():
                if on:
                    scenarios.setdefault(f"positive_auto_{tag}", {s: 0 for s in splits})[r["split"]] += 1
    out["scenario_candidates"] = scenarios
    total = len(rows)
    out["balance"] = {s: round(out["images"][s] / total, 3) for s in splits}
    out["positive_balance"] = {s: round(out["positives"][s] / max(sum(out["positives"].values()), 1), 3) for s in splits}
    return out


def export_cvat(rows, corpus=CORPUS, directory=META):
    """One CVAT task per partition so DEV and VAL can be reviewed first and in full."""
    from scripts.v3_cv.p212_cvat_import import POLYGON_ATTRIBUTES
    results = {}
    directory.mkdir(parents=True, exist_ok=True)
    sample = train_sample(rows)
    for split in ("DEV", "VAL", "TRAIN"):
        # TRAIN task = review-required images only (stratified sample + every negative)
        subset = sorted((r for r in rows if r["split"] == split and (split != "TRAIN" or not r["positive"] or r["id"] in sample)),
                        key=lambda r: Path(r["image"]).name)
        archive = Path(corpus) / f"cvat-{split}.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as z:
            for r in subset:
                z.write(Path(corpus) / r["image"], Path(r["image"]).name)
        root = ET.Element("annotations")
        ET.SubElement(root, "version").text = "1.1"
        task = ET.SubElement(ET.SubElement(root, "meta"), "task")
        ET.SubElement(task, "name").text = f"P212-public-proxy-v2-{split}"
        ET.SubElement(task, "size").text = str(len(subset))
        ET.SubElement(task, "mode").text = "annotation"
        labels = ET.SubElement(task, "labels")
        for name in ("document_page_extent", "screen", "book", "box", "tablet"):
            label = ET.SubElement(labels, "label")
            ET.SubElement(label, "name").text = name
            ET.SubElement(label, "type").text = "polygon" if name == "document_page_extent" else "any"
            attrs = ET.SubElement(label, "attributes")
            if name == "document_page_extent":
                for a in POLYGON_ATTRIBUTES:
                    el = ET.SubElement(attrs, "attribute")
                    ET.SubElement(el, "name").text = a["name"]
                    ET.SubElement(el, "mutable").text = "False"
                    ET.SubElement(el, "input_type").text = "checkbox"
                    ET.SubElement(el, "default_value").text = "false"
                    ET.SubElement(el, "values").text = "false"
        for index, r in enumerate(subset):
            image = ET.SubElement(root, "image", id=str(index), name=Path(r["image"]).name,
                                  width=str(r["width"]), height=str(r["height"]))
            if r["positive"]:
                points = ";".join(f"{x:.3f},{y:.3f}" for x, y in r["annotation"]["corners_tl_tr_br_bl"])
                poly = ET.SubElement(image, "polygon", label="document_page_extent", source="manual", occluded="0",
                                     points=points, z_order="0")
                for a in POLYGON_ATTRIBUTES:
                    ET.SubElement(poly, "attribute", name=a["name"]).text = "false"
        xml_path = Path(corpus) / f"cvat-{split}.xml"
        ET.ElementTree(root).write(xml_path, encoding="utf-8", xml_declaration=True)
        results[split] = {"zip": str(archive), "xml": str(xml_path), "images": len(subset),
                          "polygons": sum(r["positive"] for r in subset),
                          "zip_sha256": sha_file(archive), "xml_sha256": sha_file(xml_path)}
    return results


def validate(corpus=CORPUS, meta=META):
    """Re-verify every file hash, every mask against its source, rights and leakage."""
    import cv2
    import numpy as np
    corpus = Path(corpus)
    manifest = json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))
    rows, seen = manifest["frames"], set()
    errors = []
    for r in rows:
        if r["id"] in seen or r["split"] not in ("TRAIN", "VAL", "DEV"):
            errors.append(f"id/split {r['id']}")
        seen.add(r["id"])
        image_path = corpus / r["image"]
        if not image_path.is_file() or sha_file(image_path) != r["image_sha256"]:
            errors.append(f"image hash {r['id']}")
            continue
        image = cv2.imread(str(image_path))
        if image is None or image.shape[:2] != (r["height"], r["width"]):
            errors.append(f"dimensions {r['id']}")
            continue
        if r["positive"]:
            mask_path = corpus / r["mask"]
            mask = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE)
            expected = rasterize(r["annotation"]["corners_tl_tr_br_bl"], r["height"], r["width"])
            if sha_file(mask_path) != r["mask_sha256"] or mask is None or not np.array_equal(mask, expected):
                errors.append(f"mask != official quadrilateral {r['id']}")
            if not (set(np.unique(mask).tolist()) <= {0, 255}):
                errors.append(f"mask not binary {r['id']}")
        else:
            evidence = r["license_evidence"]
            archive = corpus / r["mask_zip"]
            if not (evidence.get("verified") and evidence["license"] == "https://creativecommons.org/licenses/by/2.0/"
                    and r["license"] == "CC-BY-2.0" and evidence.get("author") == r["author"]):
                errors.append(f"rights {r['id']}")
            if not archive.is_file() or sha_file(archive) != r["mask_zip_sha256"]:
                errors.append(f"mask zip {r['id']}")
                continue
            rebuilt = np.zeros((r["height"], r["width"]), np.uint8)
            with zipfile.ZipFile(archive) as z:
                for original in r["source_masks"]:
                    raw = z.read(original["path"])
                    if hashlib.sha256(raw).hexdigest() != original["sha256"]:
                        errors.append(f"source mask {r['id']}")
                    decoded = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
                    rebuilt |= (cv2.resize(decoded, (r["width"], r["height"]), interpolation=cv2.INTER_NEAREST) > 0).astype(np.uint8) * 255
            if not np.array_equal(rebuilt, cv2.imread(str(corpus / r["object_mask"]), cv2.IMREAD_GRAYSCALE)):
                errors.append(f"object mask {r['id']}")
    try:
        check_no_leakage(rows)
    except ValueError as exc:
        errors.append(str(exc))
    result = {"valid": not errors, "errors": errors[:20], "images": len(rows),
              "manifest_sha256": sha_file(meta / "manifest-v2.json")}
    (meta / "validation-v2.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def train_sample(rows):
    """Deterministic stratified TRAIN review sample: one frame per video plus the 12 next-ranked frames."""
    train = [r for r in rows if r["split"] == "TRAIN" and r["positive"]]
    sample = set()
    for video in sorted({r["video"] for r in train}):
        sample.add(min((r for r in train if r["video"] == video), key=lambda r: doc_rank(r["id"]))["id"])
    for r in sorted((r for r in train if r["id"] not in sample), key=lambda r: doc_rank(r["id"]))[:12]:
        sample.add(r["id"])
    return sample


def review_template(rows, directory=META):
    """CSV of human decisions. DEV, VAL and every negative are mandatory; TRAIN gets a
    deterministic stratified sample: one frame per video plus the 12 next-ranked frames."""
    import csv
    train = [r for r in rows if r["split"] == "TRAIN" and r["positive"]]
    sample = train_sample(rows)
    path = directory / "review-template-v2.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["id", "split", "kind", "review_required", "review_status", "reviewer_id", "mask_accepted",
                         "document_absent", "notes"])
        for r in sorted(rows, key=lambda r: (r["split"], r["id"])):
            required = "yes" if (r["split"] != "TRAIN" or not r["positive"] or r["id"] in sample) else "no"
            writer.writerow([r["id"], r["split"], "positive" if r["positive"] else r["scenario_candidate"], required,
                             "unreviewed", "", "", "" if r["positive"] else "", ""])
    return {"path": str(path), "train_sample": len(sample), "train_positives": len(train),
            "train_sample_share": round(len(sample) / len(train), 3)}


def gt_inventory(gt_root, video_root):
    """Inventory of physical documents, backgrounds, videos, annotations and acquisition properties."""
    import cv2
    gt_root, video_root = Path(gt_root), Path(video_root)
    gts = {}
    for path in sorted(gt_root.rglob("*.gt.xml")):
        m = GT_RE.search(path.relative_to(gt_root).as_posix())
        gts[(m["bg"], m["doc"])] = path
    per_video, kinds = [], {}
    for (bg, doc), path in gts.items():
        frames = read_gt(path)
        rejected = sum(f["rejected"] for f in frames)
        areas = [quad_area(f["quad"]) for f in frames if not f["rejected"]]
        entry = {"background": bg, "document": doc, "kind": DOC_RE.match(doc)["kind"], "gt_frames": len(frames),
                 "rejected_frames": rejected, "median_quad_area_px": sorted(areas)[len(areas) // 2] if areas else None}
        video = next(video_root.rglob(f"{bg}/{doc}.avi"), None)
        if video is not None:
            cap = cv2.VideoCapture(str(video), cv2.CAP_FFMPEG)
            entry.update({"video_frames": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                          "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)), "fps": round(cap.get(cv2.CAP_PROP_FPS), 2),
                          "bytes": video.stat().st_size})
            cap.release()
        per_video.append(entry)
        kinds.setdefault(entry["kind"], set()).add(doc)
    return {"videos": len(per_video), "physical_documents": len({d for _, d in gts}),
            "documents_per_kind": {k: len(v) for k, v in sorted(kinds.items())},
            "backgrounds": sorted({b for b, _ in gts}), "gt_frames_total": sum(v["gt_frames"] for v in per_video),
            "rejected_frames_total": sum(v["rejected_frames"] for v in per_video),
            "videos_per_background": {b: sum(v["background"] == b for v in per_video) for b in sorted({b for b, _ in gts})},
            "annotation_format": "per-frame <frame index rejected> with 4 <point name=tl|tr|br|bl x y>; no occlusion or condition attribute",
            "per_video": per_video}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("inventory", "positives", "assemble", "cvat", "validate", "review-template"))
    parser.add_argument("--archive-dir", type=Path)
    parser.add_argument("--gt-dir", type=Path)
    args = parser.parse_args()
    if args.command == "inventory":
        report = gt_inventory(args.gt_dir, args.archive_dir)
        META.mkdir(parents=True, exist_ok=True)
        (META / "smartdoc-inventory-v2.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        print(json.dumps({k: v for k, v in report.items() if k != "per_video"}, indent=1))
    elif args.command == "positives":
        rows, info = build_positives(args.archive_dir)
        META.mkdir(parents=True, exist_ok=True)
        (META / "positives.json").write_text(json.dumps({"rows": rows, "plan": info}, indent=1), encoding="utf-8")
        print(json.dumps({"positives": len(rows), **{k: v for k, v in info.items() if k != "exclusions"},
                          "exclusions": info["exclusions"]}, indent=1))
    elif args.command == "assemble":
        positives = json.loads((META / "positives.json").read_text(encoding="utf-8"))
        negatives = json.loads((META / "negatives.json").read_text(encoding="utf-8"))
        prescreen = json.loads((META / "negatives-prescreen.json").read_text(encoding="utf-8"))
        kept, excluded = apply_prescreen(negatives["records"], prescreen)
        kept = assign_negative_splits(kept)
        rows = positives["rows"] + kept
        check_no_leakage(rows)
        report = coverage(rows)
        manifest = {"schema": "P212-public-proxy-v2", "protocol": "protocol-v2.1.json",
                    "protocol_sha256": sha_file(META / "protocol-v2.1.json"),
                    "annotation_policy": "source annotations converted; human review pending; not P2.12 real-invoice corpus",
                    "plan": positives["plan"], "negative_prescreen_excluded": excluded, "frames": rows}
        (META / "manifest-v2.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
        (META / "coverage-v2.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        print(json.dumps(report, indent=1))
    elif args.command == "validate":
        print(json.dumps(validate(), indent=1))
    elif args.command == "review-template":
        manifest = json.loads((META / "manifest-v2.json").read_text(encoding="utf-8"))
        print(json.dumps(review_template(manifest["frames"]), indent=1))
    elif args.command == "cvat":
        manifest = json.loads((META / "manifest-v2.json").read_text(encoding="utf-8"))
        print(json.dumps(export_cvat(manifest["frames"]), indent=1))


if __name__ == "__main__":
    main()
