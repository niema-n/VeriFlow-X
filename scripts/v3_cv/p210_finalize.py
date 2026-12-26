"""Evaluation-only ONNX parity and result packaging for interrupted P2.10 runs."""

import hashlib
import json
from pathlib import Path
import zipfile

import cv2
import numpy as np
import onnxruntime as ort
import torch

from scripts.v3_cv.p210_compare import load_model
from scripts.v3_cv.video import inspect_video


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def parity(checkpoint, onnx_path, dev_roots, size=512):
    torch.set_num_threads(2)
    model = load_model(checkpoint)
    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    maximum, total, values, different, frames = 0.0, 0.0, 0, 0, 0
    for dev in dev_roots:
        for item in json.loads((dev / "manifest.json").read_text(encoding="utf-8")):
            decoded, _ = inspect_video(dev / item["video"])
            for frame in decoded:
                image = cv2.cvtColor(cv2.resize(frame.image, (size, size)), cv2.COLOR_BGR2RGB)
                sample = np.transpose(image, (2, 0, 1))[None].astype(np.float32) / 255
                with torch.inference_mode():
                    expected = model(torch.from_numpy(sample)).numpy()
                actual = session.run(None, {"image": sample})[0]
                delta = np.abs(expected - actual)
                maximum = max(maximum, float(delta.max()))
                total += float(delta.sum())
                values += delta.size
                different += int(np.count_nonzero((expected > 0) != (actual > 0)))
                frames += 1
    return dict(frames=frames, max_abs_difference=maximum, mean_abs_difference=total / values,
                mask_disagreement_rate=different / values, input_shape=[1, 3, size, size])


def package(root):
    files = [path for path in root.rglob("*") if path.is_file() and path.name != "P210-results.zip"]
    hashes = {str(path.relative_to(root)).replace("\\", "/"): sha(path) for path in files}
    (root / "SHA256.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")
    archive = root / "P210-results.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as output:
        for path in files + [root / "SHA256.json"]:
            output.write(path, str(path.relative_to(root)).replace("\\", "/"))
    with zipfile.ZipFile(archive) as output:
        if any(hashlib.sha256(output.read(name)).hexdigest() != expected for name, expected in hashes.items()):
            raise ValueError("Archive de sortie corrompue")
    return archive, sha(archive)
