"""Verify the P2.8 pilot and measure ONNX CPU parity on the sealed DEV input."""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

import cv2
import numpy as np
import onnxruntime as ort
import torch

from scripts.v3_cv.export_onnx import benchmark
from scripts.v3_cv.synthetic import partition
from scripts.v3_cv.unet import MobileSmallUNet
from scripts.v3_cv.video import inspect_video


def sha(data):
    return hashlib.sha256(data).hexdigest()


def qualify(archive, input_archive, train_root, dev_root, results_root, destination, expected_sha):
    archive, input_archive = Path(archive), Path(input_archive)
    train_root, dev_root = Path(train_root), Path(dev_root)
    results_root, destination = Path(results_root), Path(destination)
    if sha(archive.read_bytes()) != expected_sha:
        raise ValueError("Archive pilote différente du SHA-256 attendu")
    with zipfile.ZipFile(archive) as package:
        checks = json.loads(package.read("SHA256.json"))
        if not all(sha(package.read(name)) == digest for name, digest in checks.items()):
            raise ValueError("Fichier pilote corrompu")
        run = json.loads(package.read("run.json"))
        history = json.loads(package.read("history.json"))
        comparison = json.loads(package.read("dev-comparison.json"))
        environment = json.loads(package.read("environment.json"))
        config = json.loads(package.read("pilot-config.json"))
        onnx_verification = json.loads(package.read("onnx-verification.json"))
        best_bytes = package.read("best.pt")
        if sha(best_bytes) != comparison["checkpoint_sha256"]:
            raise ValueError("Checkpoint et comparaison non concordants")
        if any(sha((results_root / name).read_bytes()) != digest for name, digest in checks.items()):
            raise ValueError("Extraction du pilote corrompue")
    with zipfile.ZipFile(input_archive) as inputs:
        if sha(inputs.read("pilot/SHA256.json")) != environment["input_manifest_sha256"]:
            raise ValueError("Manifeste du paquet d'entrée différent")
        if sha(inputs.read("pilot/train/manifest.json")) != run["train_manifest_sha256"]:
            raise ValueError("TRAIN différent du paquet d'entrée")
        if sha(inputs.read("pilot/dev/manifest.json")) != sha((dev_root / "manifest.json").read_bytes()):
            raise ValueError("DEV différent du paquet d'entrée")
    if sha((train_root / "manifest.json").read_bytes()) != run["train_manifest_sha256"]:
        raise ValueError("TRAIN local différent")
    if sha((dev_root / "evaluation.json").read_bytes()) != comparison["baseline_report_sha256"]:
        raise ValueError("Baseline historique différente")
    if run["seed"] != config["seed"] or run["epochs"] != config["epochs"] or len(history) > 8:
        raise ValueError("Configuration pilote différente")
    if {row["source_id"] for row in json.loads((train_root / "manifest.json").read_text())} & {
            row["source_id"] for row in json.loads((dev_root / "manifest.json").read_text())}:
        raise ValueError("Fuite TRAIN/DEV")
    if not (5 <= len(history) <= 8 and comparison["frames"] == 216):
        raise ValueError("Pilote ou comparaison incomplet")
    torch.set_num_threads(2)
    model = MobileSmallUNet().eval()
    model.load_state_dict(torch.load(results_root / "best.pt", map_location="cpu", weights_only=True))
    session = ort.InferenceSession(str(results_root / "unet.onnx"), providers=["CPUExecutionProvider"])
    max_abs = 0.0
    sum_abs = 0.0
    nvalues = 0
    disagreements = 0
    masks = 0
    frames = 0
    for item in json.loads((dev_root / "manifest.json").read_text(encoding="utf-8")):
        if item["split"] != "DEV" or partition(item["source_id"]) != "DEV":
            raise ValueError("Partition DEV invalide")
        video = dev_root / item["video"]
        if sha(video.read_bytes()) != item["video_sha256"]:
            raise ValueError("Vidéo DEV modifiée")
        decoded, _ = inspect_video(video)
        for frame in decoded:
            rgb = cv2.cvtColor(cv2.resize(frame.image, (256, 256)), cv2.COLOR_BGR2RGB)
            sample = np.transpose(rgb, (2, 0, 1))[None].astype(np.float32) / 255
            with torch.inference_mode():
                reference = model(torch.from_numpy(sample)).numpy()
            actual = session.run(None, {"image": sample})[0]
            delta = np.abs(reference - actual)
            max_abs = max(max_abs, float(delta.max()))
            sum_abs += float(delta.sum())
            nvalues += delta.size
            disagreements += int(np.count_nonzero((reference > 0) != (actual > 0)))
            masks += reference.size
            frames += 1
    if frames != 216 or max_abs > onnx_verification["tolerance"]:
        raise ValueError("Concordance ONNX insuffisante")
    result = dict(archive_sha256=expected_sha, input_manifest_sha256=environment["input_manifest_sha256"],
                  best_sha256=sha(best_bytes), best_epoch=max(history, key=lambda x: x["validation_iou"])["epoch"],
                  completed_epochs=len(history), dev_frames=frames,
                  dev_onnx_max_abs_difference=max_abs, dev_onnx_mean_abs_difference=sum_abs / nvalues,
                  dev_mask_disagreement_rate=disagreements / masks,
                  cpu_onnx=benchmark(results_root / "unet.onnx", size=256, repetitions=100),
                  colab_onnx_verification=onnx_verification)
    destination.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "input_archive", "train_root", "dev_root", "results_root", "destination"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--expected-sha", required=True)
    print(json.dumps(qualify(**vars(parser.parse_args())), indent=2))
