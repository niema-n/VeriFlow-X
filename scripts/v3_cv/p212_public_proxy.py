"""Build and verify the isolated P2.12 public proxy from checked source files."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
import zipfile

from scripts.v3_cv.p212_corpus import sha


ROOT = Path(__file__).resolve().parents[2] / "data" / "p212_public_proxy_v1"
SMARTDOC_MD5 = "1ee5b7c290d707bd51c59f0b1c1a36f5"
OI_LICENSE = "https://creativecommons.org/licenses/by/2.0/"
SELECTED = {
    "403656193dc35cad": ("negative_screen_light", "/m/01c648", "TRAIN"),
    "4b523b5b89444fcf": ("negative_book", "/m/0bt_c3", "TRAIN"),
    "1cd9ac0169ec7df0": ("negative_book", "/m/0bt_c3", "DEV"),
    "16374cbdb62f53de": ("negative_box", "/m/025dyy", "TRAIN"),
    "1c15b52782e87852": ("negative_box", "/m/025dyy", "VAL"),
    "1bf773db87da415a": ("negative_tablet", "/m/0bh9flk", "TRAIN"),
}


def md5(path):
    h = hashlib.md5()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def oi_metadata(root):
    with (root / "validation-images-with-rotation.csv").open(encoding="utf-8") as stream:
        return {row["ImageID"]: row for row in csv.DictReader(stream) if row["ImageID"] in SELECTED}


def verify_one_license(item):
    image_id, row = item
    if row["License"] != OI_LICENSE or not row["OriginalLandingURL"].startswith("https://www.flickr.com/photos/"):
        raise ValueError(f"Licence ou origine inconnue : {image_id}")
    request = Request(row["OriginalLandingURL"], headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=25) as response:
        page = response.read(1000000)
        if response.status != 200:
            raise ValueError(f"Flickr indisponible : {image_id}")
    if not re.search(rb'"license"\s*:\s*"https://creativecommons\.org/licenses/by/2\.0/"', page):
        raise ValueError(f"Licence Flickr non confirmée : {image_id}")
    return image_id, {"verified": True, "license": OI_LICENSE,
                      "landing_url": row["OriginalLandingURL"], "landing_sha256": hashlib.sha256(page).hexdigest(),
                      "author": row["Author"], "author_profile": row["AuthorProfileURL"],
                      "original_url": row["OriginalURL"], "official_metadata_sha256": None}


def verify_licenses(root=ROOT):
    root = Path(root)
    metadata = oi_metadata(root)
    if set(metadata) != set(SELECTED):
        raise ValueError("Métadonnées Open Images manquantes")
    def check(item):
        try:
            return verify_one_license(item)
        except Exception as exc:
            return item[0], {"verified": False, "landing_url": item[1]["OriginalLandingURL"],
                             "error": f"{type(exc).__name__}: {exc}"}

    with ThreadPoolExecutor(max_workers=3) as pool:
        checked = dict(pool.map(check, metadata.items()))
    digest = sha(root / "validation-images-with-rotation.csv")
    for item in checked.values():
        item["official_metadata_sha256"] = digest
    path = root / "rights-evidence.json"
    path.write_text(json.dumps(checked, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"licenses_verified": sum(x["verified"] for x in checked.values()),
            "failed": {k: v["error"] for k, v in checked.items() if not v["verified"]},
            "rights_sha256": sha(path)}


def smartdoc_records(root, images, masks):
    import cv2
    import numpy as np

    archive = root / "sampleDataset.tar.gz"
    if archive.stat().st_size != 21203716 or md5(archive) != SMARTDOC_MD5:
        raise ValueError("Archive SmartDoc différente de Zenodo")
    sample = root / "sampleDataset"
    records = []
    for doc in ("datasheet001", "letter001", "magazine001"):
        video = sample / "input_sample" / "background00" / f"{doc}.avi"
        xml = sample / "input_sample_groundtruth" / "background00_gt" / f"{doc}.gt.xml"
        frames = {int(frame.get("index")): frame for frame in ET.parse(xml).getroot().iter("frame")}
        capture = cv2.VideoCapture(str(video), cv2.CAP_FFMPEG)
        count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if count != len(frames) or count < 100:
            capture.release()
            raise ValueError(f"Frame count/GT SmartDoc incohérent : {doc}")
        selected = sorted({round(count * fraction) for fraction in (.1, .3, .5, .7, .9)})
        for index in selected:
            frame_gt = frames[index]
            if frame_gt.get("rejected") != "false":
                raise ValueError(f"Frame rejetée : {doc} {index}")
            capture.set(cv2.CAP_PROP_POS_FRAMES, index - 1)
            ok, image = capture.read()
            if not ok:
                raise ValueError(f"Frame illisible : {doc} {index}")
            height, width = image.shape[:2]
            points = {p.get("name"): [float(p.get("x")), float(p.get("y"))] for p in frame_gt.findall("point")}
            corners = [points[key] for key in ("tl", "tr", "br", "bl")]
            if len(points) != 4 or any(not (0 <= x < width and 0 <= y < height) for x, y in corners):
                raise ValueError(f"Quadrilatère invalide : {doc} {index}")
            mask = np.zeros((height, width), np.uint8)
            cv2.fillConvexPoly(mask, np.rint(np.asarray(corners)).astype(np.int32), 255)
            stem = f"smartdoc_{doc}_{index:04}"
            image_path, mask_path = images / f"{stem}.png", masks / f"{stem}.png"
            if not cv2.imwrite(str(image_path), image) or not cv2.imwrite(str(mask_path), mask):
                raise OSError(stem)
            records.append({"id": stem, "dataset": "SmartDoc2015Challenge1_sample", "real_acquisition": True,
                            "document_content": "printed_public_document", "positive": True,
                            "scenario_candidate": "positive_reference", "split": "DEV",
                            "source_id": f"smartdoc_{doc}", "session_id": f"smartdoc_video_{doc}",
                            "provenance_group": "smartdoc_sample_background00", "image": str(image_path.relative_to(root)).replace('\\', '/'),
                            "image_sha256": sha(image_path), "mask": str(mask_path.relative_to(root)).replace('\\', '/'),
                            "mask_sha256": sha(mask_path), "width": width, "height": height,
                            "annotation": {"type": "source_quadrilateral", "corners_tl_tr_br_bl": corners,
                                           "xml": str(xml.relative_to(root)).replace('\\', '/'), "xml_sha256": sha(xml),
                                           "frame_index_1_based": index, "mask_semantics": "page_quadrilateral_extent",
                                           "human_review": "pending"},
                            "video": str(video.relative_to(root)).replace('\\', '/'), "video_sha256": sha(video),
                            "license": "CC-BY-4.0", "license_url": "https://zenodo.org/records/1230218"})
        capture.release()
    return records


def openimages_records(root, images, masks, object_masks):
    import cv2
    import numpy as np

    metadata = oi_metadata(root)
    rights = json.loads((root / "rights-evidence.json").read_text(encoding="utf-8"))
    if set(rights) != set(SELECTED) or not all(x["verified"] for x in rights.values()):
        raise ValueError("Licences individuelles non confirmées")
    with (root / "validation-annotations-object-segmentation.csv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    records = []
    for image_id, (scenario, label, split) in SELECTED.items():
        match = [x for x in rows if x["ImageID"] == image_id and x["LabelName"] == label]
        if not match:
            raise ValueError(f"Masque d'objet absent : {image_id}")
        source_image = root / "openimages_candidates" / f"{image_id}.jpg"
        image = cv2.imread(str(source_image))
        if image is None:
            raise ValueError(f"Image manquante : {image_id}")
        archive = root / f"validation-masks-{image_id[0]}.zip"
        with zipfile.ZipFile(archive) as z:
            originals = [(x["MaskPath"], z.read(x["MaskPath"])) for x in match]
        aligned = np.zeros(image.shape[:2], np.uint8)
        for mask_name, raw in originals:
            raw_mask = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
            if raw_mask is None or not np.any(raw_mask):
                raise ValueError(f"Masque source vide : {image_id} {mask_name}")
            aligned |= (cv2.resize(raw_mask, (image.shape[1], image.shape[0]),
                                   interpolation=cv2.INTER_NEAREST) > 0).astype(np.uint8) * 255
        image_path = images / f"openimages_{image_id}.jpg"
        mask_path = object_masks / f"openimages_{image_id}.png"
        image_path.write_bytes(source_image.read_bytes())
        if not cv2.imwrite(str(mask_path), aligned):
            raise OSError(mask_path)
        row = metadata[image_id]
        records.append({"id": f"openimages_{image_id}", "dataset": "OpenImagesV7_validation", "real_acquisition": True,
                        "document_content": "none_confirmed_by_visual_selection_review_pending", "positive": False,
                        "scenario_candidate": scenario, "split": split, "source_id": f"oi_{image_id}",
                        "session_id": None, "provenance_group": row["AuthorProfileURL"],
                        "image": str(image_path.relative_to(root)).replace('\\', '/'), "image_sha256": sha(image_path),
                        "object_mask": str(mask_path.relative_to(root)).replace('\\', '/'), "object_mask_sha256": sha(mask_path),
                        "mask": None, "width": image.shape[1], "height": image.shape[0],
                        "annotation": {"type": "source_object_mask", "label_mid": label,
                                       "source_masks": [{"path": name, "sha256": hashlib.sha256(content).hexdigest()}
                                                        for name, content in originals],
                                       "mask_zip": archive.name, "mask_zip_sha256": sha(archive),
                                       "resize": "nearest_to_cvdf_image", "human_review": "pending"},
                        "license": "CC-BY-2.0", "license_url": row["License"], "author": row["Author"],
                        "landing_url": row["OriginalLandingURL"], "rights_evidence_sha256": sha(root / "rights-evidence.json")})
    return records


def validate_manifest(root=ROOT):
    import cv2
    import numpy as np
    root = Path(root)
    manifest = json.loads((root / "manifest-v1.json").read_text(encoding="utf-8"))
    if manifest.get("schema") != "P212-public-proxy-v1" or manifest.get("source_archive_sha256") != sha(root / "sampleDataset.tar.gz"):
        raise ValueError("Schéma ou archive modifié")
    seen, groups = set(), {}
    rights = json.loads((root / "rights-evidence.json").read_text(encoding="utf-8"))
    metadata = oi_metadata(root)
    for row in manifest["frames"]:
        if row["id"] in seen or row["split"] not in {"TRAIN", "VAL", "DEV"}:
            raise ValueError("Identifiant ou split invalide")
        seen.add(row["id"])
        for key in ("source_id", "session_id", "provenance_group"):
            group = row.get(key)
            if group:
                tag = (key, group)
                if tag in groups and groups[tag] != row["split"]:
                    raise ValueError(f"Fuite entre partitions : {tag}")
                groups[tag] = row["split"]
        for key in ("image", "mask", "object_mask"):
            rel = row.get(key)
            if not rel:
                continue
            path = (root / rel).resolve()
            if not path.is_relative_to(root.resolve()) or not path.is_file() or sha(path) != row[f"{key}_sha256"]:
                raise ValueError(f"Fichier absent ou altéré : {rel}")
            if key != "image":
                mask = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
                if mask is None or mask.shape != (row["height"], row["width"]) or not set(map(int, set(mask.flat))).issubset({0, 255}):
                    raise ValueError(f"Masque invalide : {rel}")
        image = cv2.imread(str(root / row["image"]))
        if image is None or image.shape[:2] != (row["height"], row["width"]):
            raise ValueError(f"Dimensions image : {row['id']}")
        if row["dataset"].startswith("OpenImages"):
            if row["license"] != "CC-BY-2.0" or row["rights_evidence_sha256"] != sha(root / "rights-evidence.json"):
                raise ValueError("Droits Open Images non vérifiés")
            image_id = row["id"].removeprefix("openimages_")
            evidence = rights.get(image_id)
            if (not evidence or not evidence.get("verified") or evidence["license"] != OI_LICENSE or
                    evidence["author"] != row["author"] or evidence["landing_url"] != row["landing_url"] or
                    metadata[image_id]["License"] != OI_LICENSE or
                    evidence["official_metadata_sha256"] != sha(root / "validation-images-with-rotation.csv") or
                    sha(root / "openimages_candidates" / f"{image_id}.jpg") != row["image_sha256"]):
                raise ValueError(f"Provenance ou licence Open Images : {image_id}")
            annotation = row["annotation"]
            archive = root / annotation["mask_zip"]
            if sha(archive) != annotation["mask_zip_sha256"]:
                raise ValueError(f"Archive de masques Open Images : {image_id}")
            rebuilt = np.zeros(image.shape[:2], np.uint8)
            with zipfile.ZipFile(archive) as z:
                for original in annotation["source_masks"]:
                    raw = z.read(original["path"])
                    if hashlib.sha256(raw).hexdigest() != original["sha256"]:
                        raise ValueError(f"Masque source Open Images : {image_id}")
                    decoded = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
                    rebuilt |= (cv2.resize(decoded, (row["width"], row["height"]),
                                           interpolation=cv2.INTER_NEAREST) > 0).astype(np.uint8) * 255
            if not np.array_equal(rebuilt, cv2.imread(str(root / row["object_mask"]), cv2.IMREAD_GRAYSCALE)):
                raise ValueError(f"Masque aligné différent : {image_id}")
        else:
            annotation = row["annotation"]
            if (row["license"] != "CC-BY-4.0" or sha(root / annotation["xml"]) != annotation["xml_sha256"] or
                    sha(root / row["video"]) != row["video_sha256"]):
                raise ValueError("Droits, vidéo ou GT SmartDoc incohérents")
            expected = np.zeros(image.shape[:2], np.uint8)
            cv2.fillConvexPoly(expected, np.rint(np.asarray(annotation["corners_tl_tr_br_bl"])).astype(np.int32), 255)
            if not np.array_equal(expected, cv2.imread(str(root / row["mask"]), cv2.IMREAD_GRAYSCALE)):
                raise ValueError(f"Masque quadrilatère différent : {row['id']}")
    return {"frames": len(seen), "smartdoc": sum(x["dataset"].startswith("SmartDoc") for x in manifest["frames"]),
            "openimages": sum(x["dataset"].startswith("OpenImages") for x in manifest["frames"]),
            "splits": {s: sum(x["split"] == s for x in manifest["frames"]) for s in ("TRAIN", "VAL", "DEV")},
            "manifest_sha256": sha(root / "manifest-v1.json")}


def build(root=ROOT):
    root = Path(root)
    target = root / "manifest-v1.json"
    if target.exists():
        raise FileExistsError(target)
    images, masks, objects = (root / x for x in ("frames", "page_masks", "object_masks"))
    for folder in (images, masks, objects):
        folder.mkdir(parents=True, exist_ok=True)
    records = smartdoc_records(root, images, masks) + openimages_records(root, images, masks, objects)
    manifest = {"schema": "P212-public-proxy-v1", "source_archive_sha256": sha(root / "sampleDataset.tar.gz"),
                "source_urls": ["https://zenodo.org/records/1230218",
                                "https://storage.googleapis.com/openimages/web/download_v7.html"],
                "annotation_policy": "source annotations converted; human review pending; not P2.12 real invoice corpus",
                "frames": records}
    target.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return validate_manifest(root)


def export_cvat(root=ROOT):
    root = Path(root)
    proof = validate_manifest(root)
    manifest = json.loads((root / "manifest-v1.json").read_text(encoding="utf-8"))
    target = root / "cvat-review-images.zip"
    if target.exists():
        with zipfile.ZipFile(target) as z:
            if z.testzip() is not None or set(z.namelist()) != {Path(row["image"]).name for row in manifest["frames"]}:
                raise ValueError("ZIP CVAT existant incohérent")
    else:
        with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as z:
            for row in manifest["frames"]:
                z.write(root / row["image"], Path(row["image"]).name)
    annotations = ET.Element("annotations")
    ET.SubElement(annotations, "version").text = "1.1"
    task = ET.SubElement(ET.SubElement(annotations, "meta"), "task")
    ET.SubElement(task, "name").text = "P212-public-proxy-v1-review"
    ET.SubElement(task, "size").text = str(len(manifest["frames"]))
    ET.SubElement(task, "mode").text = "annotation"
    labels = ET.SubElement(task, "labels")
    for name in ("document_page_extent", "screen", "book", "box", "tablet"):
        ET.SubElement(ET.SubElement(labels, "label"), "name").text = name
    for index, row in enumerate(sorted(manifest["frames"], key=lambda item: Path(item["image"]).name)):
        image = ET.SubElement(annotations, "image", id=str(index), name=Path(row["image"]).name,
                              width=str(row["width"]), height=str(row["height"]))
        if row["positive"]:
            corners = row["annotation"]["corners_tl_tr_br_bl"]
            points = ";".join(f"{x:.3f},{y:.3f}" for x, y in corners)
            ET.SubElement(image, "polygon", label="document_page_extent", source="manual", occluded="0",
                          points=points, z_order="0")
    xml = root / "cvat-preannotations.xml"
    ET.ElementTree(annotations).write(xml, encoding="utf-8", xml_declaration=True)
    return {**proof, "cvat_zip_sha256": sha(target), "cvat_zip": str(target),
            "preannotations_sha256": sha(xml), "preannotations_xml": str(xml)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify-rights", "build", "validate", "export-cvat"))
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    result = {"verify-rights": verify_licenses, "build": build,
              "validate": validate_manifest, "export-cvat": export_cvat}[args.command](args.root)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
