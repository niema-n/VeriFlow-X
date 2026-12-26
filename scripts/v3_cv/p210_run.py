"""Colab GPU entry point for P2.10 training, paired DEV reports and ONNX evidence."""

import hashlib
import json
from pathlib import Path
import platform
import shutil
import zipfile

import cv2
import numpy as np
import onnx
import onnxruntime as ort
import onnxscript
import psutil
import torch
import torchvision

from scripts.v3_cv.export_onnx import export, benchmark
from scripts.v3_cv.p210_compare import compare, load_model
from scripts.v3_cv.p210_train import campaign
from scripts.v3_cv.p28_pilot import curves
from scripts.v3_cv.video import inspect_video


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def parity(checkpoint, onnx_path, dev_roots, size=512):
    torch.set_num_threads(2)
    model = load_model(checkpoint)
    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    maximum = 0.0
    total = 0.0
    values = 0
    different = 0
    frames = 0
    for dev in dev_roots:
        manifest = json.loads((dev / "manifest.json").read_text(encoding="utf-8"))
        for item in manifest:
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


def run(bundle_root, output):
    root, output = Path(bundle_root), Path(output)
    config = json.loads((root / "scripts/v3_cv/p210_config.json").read_text(encoding="utf-8"))
    if torch.__version__.split("+")[0] != config["torch_version"] or torchvision.__version__.split("+")[0] != config["torchvision_version"]:
        raise RuntimeError("Versions PyTorch différentes du protocole")
    if (onnx.__version__ != config["onnx_version"] or onnxscript.__version__ != config["onnxscript_version"] or
            ort.__version__ != config["onnxruntime_version"]):
        raise RuntimeError("Versions ONNX différentes du protocole")
    if not torch.cuda.is_available():
        raise RuntimeError("GPU CUDA requis")
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    (output / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    (output / "environment.json").write_text(json.dumps(dict(python=platform.python_version(),
        torch=torch.__version__, torchvision=torchvision.__version__, onnx=onnx.__version__,
        onnxruntime=ort.__version__, onnxscript=onnxscript.__version__, numpy=np.__version__,
        opencv=cv2.__version__, psutil=psutil.__version__, gpu=torch.cuda.get_device_name(0),
        input_manifest_sha256=sha(root / "SHA256.json")), indent=2), encoding="utf-8")
    selected, decision = campaign(root / "train", output / "training", config)
    shutil.copy2(selected, output / "unet-p210.pt")
    for seed in config["seeds"]:
        curves(json.loads((output / "training" / f"seed-{seed}" / "history.json").read_text()),
               output / f"curves-{seed}.png")
    old_dev, new_dev = root / "dev_historical", root / "dev_new"
    old_checkpoint = root / "reference/p28-best.pt"
    reports = {}
    for corpus, dev in (("historical", old_dev), ("new", new_dev)):
        report = compare(dev, corpus, old_checkpoint, output / "unet-p210.pt",
                         output / f"comparison-{corpus}.json")
        reports[corpus] = {name: {key: value for key, value in metrics.items() if key != "scenarios"}
                           for name, metrics in report["methods"].items()}
    for name, checkpoint in (("p28", old_checkpoint), ("p210", output / "unet-p210.pt")):
        graph = output / f"unet-{name}-512.onnx"
        export(checkpoint, graph, size=512)
        result = parity(checkpoint, graph, (old_dev, new_dev), size=512)
        if result["frames"] != 528 or result["max_abs_difference"] > config["onnx_parity_tolerance"]:
            raise RuntimeError("Concordance ONNX insuffisante")
        result["cpu_onnx_512"] = benchmark(graph, size=512, repetitions=50)
        (output / f"onnx-{name}-verification.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (output / "summary.json").write_text(json.dumps(dict(selection=decision, dev=reports), indent=2), encoding="utf-8")
    archive, digest = package(output)
    return dict(selected_seed=decision["selected_seed"], train_gate_passed=decision["train_gate_passed"],
                archive=str(archive), sha256=digest)
