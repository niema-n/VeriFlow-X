"""P2.12 real-frame registry, CVAT image-task bridge and integrity checks (stdlib)."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import xml.etree.ElementTree as ET
import zipfile


SCHEMA = "p212-real-v1"
SPLITS = {"TRAIN", "VAL", "DEV"}
LABELS = {"invoice_visible", "screen", "book", "box", "tablet", "other_rectangle"}
PILOT_STRATA = {"positive_reference", "positive_low_light", "positive_perspective",
                "positive_occlusion", "positive_clutter", "positive_blur",
                "negative_screen_light", "negative_screen_dark", "negative_book",
                "negative_box", "negative_tablet", "negative_empty"}
ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{1,63}$")


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def png_size(path):
    with Path(path).open("rb") as stream:
        header = stream.read(24)
    if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"PNG attendu : {path}")
    return struct.unpack(">II", header[16:24])


def safe_image(root, name):
    if not re.fullmatch(r"frames/[a-zA-Z0-9_-]+\.png", name):
        raise ValueError(f"Chemin image interdit : {name}")
    return root / name


def load(root, manifest_version=1):
    root = Path(root)
    path = root / f"manifest-v{manifest_version}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA or not isinstance(data.get("frames"), list):
        raise ValueError("Schéma manifeste invalide")
    return data


def validate(root, manifest_version=1):
    root = Path(root)
    data = load(root, manifest_version)
    seen = set()
    source_splits, session_splits, videos, video_indices = {}, {}, {}, set()
    for row in data["frames"]:
        for field in ("frame_id", "source_id", "session_id", "video_id", "authorization_id"):
            if not isinstance(row.get(field), str) or not ID.fullmatch(row[field]):
                raise ValueError(f"Identifiant invalide : {field}")
        frame_id = row["frame_id"]
        if frame_id in seen:
            raise ValueError(f"Frame dupliquée : {frame_id}")
        seen.add(frame_id)
        if row.get("split") not in SPLITS or row.get("image") != f"frames/{frame_id}.png":
            raise ValueError(f"Split ou nom image invalide : {frame_id}")
        if type(row.get("frame_index")) is not int or row["frame_index"] < 0:
            raise ValueError(f"Index frame invalide : {frame_id}")
        video_frame = (row["video_id"], row["frame_index"])
        if video_frame in video_indices:
            raise ValueError(f"Index dupliqué dans la vidéo : {video_frame}")
        video_indices.add(video_frame)
        if type(row.get("positive")) is not bool or not isinstance(row.get("conditions"), list):
            raise ValueError(f"Étiquette frame invalide : {frame_id}")
        scope = row.get("authorization_scope")
        if not isinstance(scope, str) or not {"train", "evaluate"}.issubset({part.strip().lower() for part in scope.split(",")}):
            raise ValueError(f"Droit d'utilisation incomplet : {frame_id}")
        if not isinstance(row.get("provenance"), str) or not row["provenance"].strip():
            raise ValueError(f"Provenance absente : {frame_id}")
        authorization = row.get("authorization_file")
        if authorization != f"authorizations/{row['authorization_id']}.txt" or not (root / authorization).is_file() or sha(root / authorization) != row.get("authorization_sha256"):
            raise ValueError(f"Autorisation absente ou modifiée : {frame_id}")
        path = safe_image(root, row["image"])
        if not path.is_file() or sha(path) != row.get("image_sha256"):
            raise ValueError(f"Image absente ou SHA différent : {frame_id}")
        if list(png_size(path)) != [row.get("width"), row.get("height")]:
            raise ValueError(f"Dimensions PNG différentes : {frame_id}")
        for group, table in ((row["source_id"], source_splits), (row["session_id"], session_splits), (row["video_id"], videos)):
            if group in table and table[group] != row["split"]:
                raise ValueError(f"Fuite entre partitions : {group}")
            table[group] = row["split"]
    for video_id in videos:
        evidence_path = root / "captures" / f"{video_id}.json"
        if evidence_path.exists():
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            raw = root / "raw" / f"{video_id}.mp4"
            if evidence.get("video_id") != video_id or not raw.is_file() or sha(raw) != evidence.get("raw_video_sha256"):
                raise ValueError(f"Vidéo brute ou preuve altérée : {video_id}")
    return {"frames": len(seen), "sources": len(source_splits), "sessions": len(session_splits),
            "splits": {split: sum(x["split"] == split for x in data["frames"]) for split in sorted(SPLITS)},
            "manifest_sha256": sha(root / f"manifest-v{manifest_version}.json")}


def export_cvat(root, destination, manifest_version=1):
    root, destination = Path(root), Path(destination)
    proof = validate(root, manifest_version)
    if proof["frames"] == 0:
        raise ValueError("Aucune frame à exporter")
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for row in load(root, manifest_version)["frames"]:
            archive.write(safe_image(root, row["image"]), f"{row['frame_id']}.png")
    (destination.parent / f"{destination.stem}-map.json").write_text(
        json.dumps({"schema": SCHEMA, "manifest_sha256": proof["manifest_sha256"],
                    "zip_sha256": sha(destination), "frames": proof["frames"]}, indent=2), encoding="utf-8")
    return proof


def polygon(points, width, height):
    pairs = []
    for token in points.split(";"):
        parts = token.split(",")
        if len(parts) != 2:
            raise ValueError("Point de polygone invalide")
        x, y = map(float, parts)
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("Point hors image")
        pairs.append([x, y])
    if len(pairs) < 3 or len(set(map(tuple, pairs))) < 3:
        raise ValueError("Polygone dégénéré")
    area = abs(sum(pairs[i][0] * pairs[(i + 1) % len(pairs)][1] -
                   pairs[(i + 1) % len(pairs)][0] * pairs[i][1]
                   for i in range(len(pairs)))) / 2
    if area < 4:
        raise ValueError("Aire de polygone trop petite")
    return pairs


def invoice_corners(shape, width, height):
    attributes = {child.get("name"): (child.text or "").strip() for child in shape.findall("attribute")}
    observable = attributes.get("corners_observable")
    if observable not in {"true", "false"}:
        raise ValueError("Attribut corners_observable requis pour invoice_visible")
    coordinates = attributes.get("corners", "")
    if observable == "false":
        if coordinates:
            raise ValueError("Coins fournis malgré non-observabilité")
        return False, None
    corners = polygon(coordinates, width, height)
    if len(corners) != 4:
        raise ValueError("Quatre coins requis")
    return True, corners


def import_cvat(root, xml_path, version=1, manifest_version=1):
    root, xml_path = Path(root), Path(xml_path)
    proof = validate(root, manifest_version)
    target = root / "annotations" / f"annotations-v{version}.json"
    raw = root / "annotations" / f"cvat-raw-v{version}.xml"
    digest_file = root / "annotations" / f"annotations-v{version}.sha256"
    if target.exists() or raw.exists() or digest_file.exists():
        raise FileExistsError(target)
    rows = {f"{row['frame_id']}.png": row for row in load(root, manifest_version)["frames"]}
    xml_root = ET.parse(xml_path).getroot()
    if xml_root.tag != "annotations" or xml_root.findall("track"):
        raise ValueError("Export CVAT for image attendu, sans pistes vidéo")
    annotations = []
    used = set()
    for image in xml_root.findall("image"):
        name = image.get("name")
        if name not in rows or name in used:
            raise ValueError(f"Image CVAT inconnue ou dupliquée : {name}")
        used.add(name)
        row = rows[name]
        if (int(image.get("width", -1)), int(image.get("height", -1))) != (row["width"], row["height"]):
            raise ValueError(f"Dimensions CVAT différentes : {name}")
        if any(child.tag != "polygon" for child in image):
            raise ValueError(f"Forme CVAT non polygonale : {name}")
        shapes = []
        for shape in image.findall("polygon"):
            label = shape.get("label")
            if label not in LABELS:
                raise ValueError(f"Classe CVAT inconnue : {label}")
            record = {"label": label, "points": polygon(shape.get("points", ""), row["width"], row["height"]),
                      "occluded": shape.get("occluded", "0") == "1"}
            if label == "invoice_visible":
                observable, corners = invoice_corners(shape, row["width"], row["height"])
                record.update(corners_observable=observable, corners=corners)
            shapes.append(record)
        invoice_count = sum(x["label"] == "invoice_visible" for x in shapes)
        if invoice_count != int(row["positive"]):
            raise ValueError(f"Présence facture différente du manifeste : {name}")
        annotations.append({"frame_id": row["frame_id"], "image_sha256": row["image_sha256"], "shapes": shapes})
    if used != set(rows):
        raise ValueError(f"Images CVAT manquantes : {len(set(rows) - used)}")
    target.parent.mkdir(parents=True, exist_ok=True)
    result = {"schema": SCHEMA, "version": version, "manifest_sha256": proof["manifest_sha256"],
              "cvat_xml_sha256": sha(xml_path), "frames": annotations}
    target.write_text(json.dumps(result, indent=2), encoding="utf-8")
    shutil.copyfile(xml_path, raw)
    digest_file.write_text(sha(target) + "\n", encoding="ascii")
    return {"frames": len(annotations), "annotation_sha256": sha(target), "cvat_xml_sha256": sha(raw)}


def verify_annotations(root, version=1, manifest_version=1):
    root = Path(root)
    proof = validate(root, manifest_version)
    data = json.loads((root / "annotations" / f"annotations-v{version}.json").read_text(encoding="utf-8"))
    expected_digest = (root / "annotations" / f"annotations-v{version}.sha256").read_text(encoding="ascii").strip()
    if expected_digest != sha(root / "annotations" / f"annotations-v{version}.json"):
        raise ValueError("Empreinte des annotations différente")
    if data["manifest_sha256"] != proof["manifest_sha256"] or data["cvat_xml_sha256"] != sha(root / "annotations" / f"cvat-raw-v{version}.xml"):
        raise ValueError("Annotation ou export CVAT différent du manifeste")
    if len(data["frames"]) != proof["frames"]:
        raise ValueError("Annotations incomplètes")
    return {"frames": proof["frames"], "annotation_sha256": sha(root / "annotations" / f"annotations-v{version}.json")}


def mask_for_frame(frame, width, height):
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("OpenCV et NumPy requis pour rasteriser les masques") from exc
    mask = np.zeros((height, width), dtype=np.uint8)
    for shape in frame["shapes"]:
        if shape["label"] == "invoice_visible":
            points = np.rint(np.asarray(shape["points"], dtype=np.float32)).astype(np.int32)
            cv2.fillPoly(mask, [points], 255)
    return mask


def export_masks(root, version=1, manifest_version=1):
    root = Path(root)
    proof = verify_annotations(root, version, manifest_version)
    target = root / "masks" / f"v{version}"
    if target.exists():
        raise FileExistsError(target)
    import cv2
    target.mkdir(parents=True)
    rows = {row["frame_id"]: row for row in load(root, manifest_version)["frames"]}
    annotations = json.loads((root / "annotations" / f"annotations-v{version}.json").read_text(encoding="utf-8"))
    records = []
    for frame in annotations["frames"]:
        row = rows[frame["frame_id"]]
        path = target / f"{frame['frame_id']}.png"
        mask = mask_for_frame(frame, row["width"], row["height"])
        if not cv2.imwrite(str(path), mask):
            raise OSError(f"Échec masque {path}")
        records.append({"frame_id": frame["frame_id"], "path": path.name, "sha256": sha(path),
                        "positive_pixels": int((mask > 0).sum())})
    manifest = {"schema": SCHEMA, "version": version, "annotation_sha256": proof["annotation_sha256"],
                "frames": records}
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"frames": len(records), "manifest_sha256": sha(target / "manifest.json")}


def verify_masks(root, version=1, manifest_version=1):
    root = Path(root)
    proof = verify_annotations(root, version, manifest_version)
    target = root / "masks" / f"v{version}"
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    annotations = json.loads((root / "annotations" / f"annotations-v{version}.json").read_text(encoding="utf-8"))
    rows = {row["frame_id"]: row for row in load(root, manifest_version)["frames"]}
    if manifest["annotation_sha256"] != proof["annotation_sha256"] or len(manifest["frames"]) != len(annotations["frames"]):
        raise ValueError("Manifeste des masques incohérent")
    import cv2
    for frame, entry in zip(annotations["frames"], manifest["frames"]):
        if frame["frame_id"] != entry["frame_id"] or entry["path"] != f"{frame['frame_id']}.png":
            raise ValueError("Ordre ou nom de masque différent")
        path = target / entry["path"]
        actual = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        expected = mask_for_frame(frame, rows[frame["frame_id"]]["width"], rows[frame["frame_id"]]["height"])
        if not path.is_file() or sha(path) != entry["sha256"] or actual is None or actual.shape != expected.shape or not (actual == expected).all():
            raise ValueError(f"Masque différent du polygone : {entry['frame_id']}")
    return {"frames": len(manifest["frames"]), "manifest_sha256": sha(target / "manifest.json")}


def pilot_check(root):
    root = Path(root)
    proof = verify_annotations(root)
    mask_proof = verify_masks(root)
    frames = load(root)["frames"]
    if len(frames) != 60:
        raise ValueError("Pilote attendu : 60 frames")
    for stratum in PILOT_STRATA:
        group = [x for x in frames if x.get("pilot_stratum") == stratum]
        if len(group) != 5 or len({x["source_id"] for x in group}) < 2:
            raise ValueError(f"Strate pilote incomplète : {stratum}")
        if any(x["positive"] != stratum.startswith("positive") for x in group):
            raise ValueError(f"Signe de strate incorrect : {stratum}")
    if {x.get("pilot_stratum") for x in frames} != PILOT_STRATA:
        raise ValueError("Strates supplémentaires ou absentes")
    qc = json.loads((root / "annotations" / "pilot-qc-v1.json").read_text(encoding="utf-8"))
    if qc.get("annotation_sha256") != proof["annotation_sha256"]:
        raise ValueError("QC non lié aux annotations")
    reviews = qc.get("reviews", [])
    if {x.get("frame_id") for x in reviews} != {x["frame_id"] for x in frames} or len(reviews) != 60:
        raise ValueError("Revue QC incomplète")
    by_id = {x["frame_id"]: x for x in frames}
    double = 0
    for review in reviews:
        frame = by_id[review["frame_id"]]
        if not review.get("accepted") or not review.get("reviewer_id"):
            raise ValueError("Frame non acceptée ou réviseur absent")
        if review.get("second_reviewer_id"):
            if review["second_reviewer_id"] == review["reviewer_id"]:
                raise ValueError("Double annotation non indépendante")
            double += 1
            if frame["positive"] and (review.get("mask_iou_interannotator") is None or review["mask_iou_interannotator"] < .90):
                raise ValueError("Concordance des masques insuffisante")
            if frame["positive"] and review.get("corners_observable") and (review.get("corner_error_px") is None or review["corner_error_px"] > 5):
                raise ValueError("Concordance des coins insuffisante")
        if not frame["positive"] and review.get("false_invoice_label"):
            raise ValueError("Négatif mal étiqueté")
    if double < 12 or any(x["pilot_stratum"] in {"positive_low_light", "positive_occlusion", "negative_screen_light"}
                          and not next(y for y in reviews if y["frame_id"] == x["frame_id"]).get("second_reviewer_id") for x in frames):
        raise ValueError("Double annotation insuffisante sur les cas difficiles")
    return {"frames": 60, "double_reviewed": double, "annotation_sha256": proof["annotation_sha256"],
            "mask_manifest_sha256": mask_proof["manifest_sha256"],
            "qc_sha256": sha(root / "annotations" / "pilot-qc-v1.json")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("validate", "export-cvat", "import-cvat", "verify-annotations", "export-masks", "verify-masks", "pilot-check"))
    parser.add_argument("root", type=Path)
    parser.add_argument("argument", nargs="?")
    parser.add_argument("--version", type=int, default=1, help="Version immuable des annotations CVAT")
    parser.add_argument("--manifest-version", type=int, default=1, help="Version immuable du manifeste")
    args = parser.parse_args()
    if args.version < 1 or args.manifest_version < 1:
        parser.error("Les versions doivent être positives")
    if args.command == "validate":
        result = validate(args.root, manifest_version=args.manifest_version)
    elif args.command == "export-cvat":
        result = export_cvat(args.root, args.argument, manifest_version=args.manifest_version)
    elif args.command == "import-cvat":
        result = import_cvat(args.root, args.argument, version=args.version, manifest_version=args.manifest_version)
    elif args.command == "verify-annotations":
        result = verify_annotations(args.root, version=args.version, manifest_version=args.manifest_version)
    elif args.command == "export-masks":
        result = export_masks(args.root, version=args.version, manifest_version=args.manifest_version)
    elif args.command == "verify-masks":
        result = verify_masks(args.root, version=args.version, manifest_version=args.manifest_version)
    else:
        result = pilot_check(args.root)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
