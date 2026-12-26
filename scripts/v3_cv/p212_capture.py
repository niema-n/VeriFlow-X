"""Local P2.12 capture/import helper. Never labels an image or opens TEST."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import time

from scripts.v3_cv.p212_corpus import PILOT_STRATA, export_cvat, import_cvat, pilot_check, sha, validate, verify_annotations


ROOT = Path(__file__).resolve().parents[2] / "data" / "p212_real"
POSITIVE = tuple(sorted(s for s in PILOT_STRATA if s.startswith("positive")))
SCENARIOS = tuple(sorted(PILOT_STRATA))
IDENTIFIER = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{1,63}$")


def cv():
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("OpenCV absent. Utilisez un Python isolé avec 'opencv-python' et NumPy ; aucun paquet n'est téléchargé automatiquement.") from exc
    return cv2, np


def dhash(image, cv2):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return value


def select_candidates(candidates, count=5, min_hamming=8):
    """Rank by image quality, then reject perceptual duplicates and close timestamps."""
    if not 1 <= count <= 5:
        raise ValueError("Entre une et cinq frames par import")
    ranked = sorted(candidates, key=lambda x: (-x["quality"], x["seconds"]))
    chosen = []
    for item in ranked:
        if any(abs(item["seconds"] - old["seconds"]) < .7 or
               (item["hash"] ^ old["hash"]).bit_count() < min_hamming for old in chosen):
            continue
        chosen.append(item)
        if len(chosen) == count:
            break
    return sorted(chosen, key=lambda x: x["seconds"])


def extract(path, count=5, interval_s=.5):
    cv2, np = cv()
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    if not capture.isOpened():
        raise ValueError("MP4 illisible")
    fps = capture.get(cv2.CAP_PROP_FPS)
    if not np.isfinite(fps) or fps <= 0:
        capture.release()
        raise ValueError("FPS invalide")
    candidates, frame_index, last_s = [], 0, -1e9
    try:
        while frame_index < 3600:
            ok, image = capture.read()
            if not ok:
                break
            seconds = frame_index / fps
            if seconds - last_s >= interval_s:
                gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
                sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
                brightness = float(gray.mean())
                # Only prioritization; dark frames remain eligible for low-light strata.
                quality = min(sharpness, 2000) + 40 * (1 - abs(brightness - 115) / 255)
                candidates.append(dict(index=frame_index, seconds=seconds, image=image.copy(),
                                       sharpness=sharpness, brightness=brightness,
                                       quality=quality, hash=dhash(image, cv2)))
                last_s = seconds
            frame_index += 1
    finally:
        capture.release()
    return select_candidates(candidates, count), dict(fps=fps, decoded_frames=frame_index,
                                                       candidate_frames=len(candidates))


def record_video(root, source_video, *, scenario, source_id, session_id, video_id,
                 authorization_path, provenance, split="TRAIN", count=5):
    root, source_video, authorization_path = map(Path, (root, source_video, authorization_path))
    cv2, _ = cv()
    if scenario not in SCENARIOS or split not in {"TRAIN", "VAL", "DEV"}:
        raise ValueError("Scénario ou partition invalide")
    if any(not IDENTIFIER.fullmatch(value) for value in (source_id, session_id, video_id)):
        raise ValueError("Identifiant invalide")
    if source_video.suffix.lower() != ".mp4" or not source_video.is_file():
        raise ValueError("Vidéo MP4 requise")
    if not authorization_path.is_file() or not provenance.strip():
        raise ValueError("Autorisation et provenance requises")
    authorization_id = authorization_path.stem
    if not IDENTIFIER.fullmatch(authorization_id):
        raise ValueError("Nom de fichier d'autorisation invalide")
    scope = authorization_path.read_text(encoding="utf-8").lower()
    if "train" not in scope or "evaluate" not in scope:
        raise ValueError("L'autorisation doit couvrir train et evaluate")
    manifest_path = root / "manifest-v1.json"
    if (root / "annotations" / "annotations-v1.json").exists():
        raise ValueError("Manifeste v1 gelé par les annotations ; créer une nouvelle version")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    old = manifest["frames"]
    if any(x["video_id"] == video_id for x in old):
        raise ValueError("video_id déjà présent")
    if any((x["source_id"] == source_id or x["session_id"] == session_id) and x["split"] != split for x in old):
        raise ValueError("Source ou session dans une autre partition")
    chosen, extraction = extract(source_video, count=count)
    previous_hashes = []
    for previous in (root / "captures").glob("*.json") if (root / "captures").exists() else ():
        evidence = json.loads(previous.read_text(encoding="utf-8"))
        if evidence.get("source_id") == source_id:
            previous_hashes.extend(x["hash"] for x in evidence.get("selected", []))
    chosen = [item for item in chosen if all((item["hash"] ^ old).bit_count() >= 8 for old in previous_hashes)]
    if not chosen:
        raise ValueError("Aucune frame exploitable ; refaire une vidéo plus variée")
    (root / "raw").mkdir(exist_ok=True)
    (root / "frames").mkdir(exist_ok=True)
    (root / "authorizations").mkdir(exist_ok=True)
    (root / "captures").mkdir(exist_ok=True)
    raw = root / "raw" / f"{video_id}.mp4"
    auth = root / "authorizations" / f"{authorization_id}.txt"
    meta = root / "captures" / f"{video_id}.json"
    if raw.exists() or meta.exists() or (auth.exists() and sha(auth) != sha(authorization_path)):
        raise FileExistsError("Vidéo, métadonnées ou autorisation déjà présentes")
    rows = []
    for frame in chosen:
        frame_id = f"{video_id}_{frame['index']:06d}"
        image = root / "frames" / f"{frame_id}.png"
        if image.exists():
            raise FileExistsError(image)
        height, width = frame["image"].shape[:2]
        rows.append(dict(frame_id=frame_id, source_id=source_id, session_id=session_id,
                         video_id=video_id, frame_index=frame["index"], split=split,
                         image=f"frames/{frame_id}.png", image_sha256="", width=width, height=height,
                         positive=scenario.startswith("positive"), conditions=[scenario], pilot_stratum=scenario,
                         provenance=provenance, authorization_id=authorization_id,
                         authorization_file=f"authorizations/{authorization_id}.txt",
                         authorization_sha256=sha(authorization_path), authorization_scope="train,evaluate"))
    shutil.copy2(source_video, raw)
    if not auth.exists():
        shutil.copy2(authorization_path, auth)
    for row, frame in zip(rows, chosen):
        image = root / row["image"]
        if not cv2.imwrite(str(image), frame["image"]):
            raise OSError(f"Échec d'écriture PNG : {image}")
        row["image_sha256"] = sha(image)
    evidence = dict(video_id=video_id, source_id=source_id, session_id=session_id, scenario=scenario,
                    split=split, raw_video_sha256=sha(raw), raw_video_bytes=raw.stat().st_size,
                    extraction=extraction, selected=[{k: x[k] for k in ("index", "seconds", "sharpness", "brightness", "quality", "hash")}
                                                     for x in chosen], authorization_sha256=sha(auth))
    meta.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    manifest["frames"] = old + rows
    staging = manifest_path.with_suffix(".pending")
    staging.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    staging.replace(manifest_path)
    return dict(video_id=video_id, selected_frames=len(rows), raw_sha256=evidence["raw_video_sha256"],
                manifest_sha256=sha(manifest_path))


def capture_webcam(destination, seconds=12, camera=0):
    cv2, _ = cv()
    if seconds < 3 or seconds > 60:
        raise ValueError("Durée webcam entre 3 et 60 secondes")
    capture = cv2.VideoCapture(camera, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
    if not capture.isOpened():
        raise RuntimeError("Webcam indisponible")
    fps = 15.0
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)) or 640
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 480
    destination.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(destination), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    if not writer.isOpened():
        capture.release()
        raise RuntimeError("Encodeur MP4 indisponible")
    deadline, written = time.monotonic() + seconds, 0
    try:
        while time.monotonic() < deadline:
            ok, frame = capture.read()
            if not ok:
                break
            writer.write(cv2.resize(frame, (width, height)))
            written += 1
            time.sleep(max(0, 1 / fps))
    finally:
        writer.release()
        capture.release()
    if written == 0:
        destination.unlink(missing_ok=True)
        raise RuntimeError("Aucune frame webcam")
    return dict(path=str(destination), frames=written, sha256=sha(destination))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("status", "webcam", "import-mp4", "export-cvat", "import-cvat", "verify", "pilot-check"))
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--video", type=Path)
    parser.add_argument("--scenario", choices=SCENARIOS)
    parser.add_argument("--source-id")
    parser.add_argument("--session-id")
    parser.add_argument("--video-id")
    parser.add_argument("--authorization", type=Path)
    parser.add_argument("--provenance")
    parser.add_argument("--split", choices=("TRAIN", "VAL", "DEV"), default="TRAIN")
    parser.add_argument("--frames", type=int, default=5)
    parser.add_argument("--seconds", type=int, default=12)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--xml", type=Path)
    args = parser.parse_args()
    if args.command == "status":
        result = validate(args.root)
    elif args.command in {"webcam", "import-mp4"}:
        for field in ("scenario", "source_id", "session_id", "video_id", "authorization", "provenance"):
            if getattr(args, field) is None:
                parser.error(f"--{field.replace('_', '-')} requis")
        video = args.video
        if args.command == "webcam":
            video = args.root / "incoming" / f"{args.video_id}.mp4"
            if video.exists():
                raise FileExistsError(video)
            capture_webcam(video, seconds=args.seconds, camera=args.camera)
        elif video is None:
            parser.error("--video requis pour import-mp4")
        result = record_video(args.root, video, scenario=args.scenario, source_id=args.source_id,
                              session_id=args.session_id, video_id=args.video_id,
                              authorization_path=args.authorization, provenance=args.provenance,
                              split=args.split, count=args.frames)
        if args.command == "webcam":
            video.unlink(missing_ok=True)
    elif args.command == "export-cvat":
        result = export_cvat(args.root, args.root / "exports" / "pilot-images.zip")
    elif args.command == "import-cvat":
        if args.xml is None:
            parser.error("--xml requis")
        result = import_cvat(args.root, args.xml)
    elif args.command == "verify":
        result = verify_annotations(args.root)
    else:
        result = pilot_check(args.root)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
