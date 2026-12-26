"""Run the capped GPU pilot, DEV comparison, ONNX export and output packaging."""

import argparse
import hashlib
import json
from pathlib import Path
import platform
import zipfile

import torch
import torchvision
import numpy as np
import cv2
import psutil
import matplotlib

from scripts.v3_cv.compare import compare
from scripts.v3_cv.export_onnx import export
from scripts.v3_cv.training import train


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def curves(history, destination):
    import matplotlib.pyplot as plt

    keys = ("loss", "validation_iou", "validation_dice", "validation_recall",
            "validation_false_positive_rate")
    fig, axes = plt.subplots(2, 3, figsize=(12, 7))
    for axis, key in zip(axes.flat, keys):
        axis.plot([row["epoch"] for row in history], [row[key] for row in history], marker="o")
        axis.set(xlabel="Époque", title=key)
        axis.grid(alpha=.3)
    axes.flat[-1].axis("off")
    fig.tight_layout()
    fig.savefig(destination, dpi=150)
    plt.close(fig)


def package(output):
    output = Path(output)
    required = ("best.pt", "last.pt", "history.json", "run.json", "dev-comparison.json",
                "unet.onnx", "onnx-verification.json", "curves.png", "pilot-config.json",
                "environment.json")
    files = {name: output / name for name in required}
    if any(not path.is_file() for path in files.values()):
        raise ValueError("Preuve pilote manquante")
    hashes = {name: sha(path) for name, path in files.items()}
    (output / "SHA256.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")
    archive = output / "P28-pilot-results.zip"
    if archive.exists():
        raise FileExistsError(archive)
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as result:
        for name, path in files.items():
            result.write(path, name)
        result.write(output / "SHA256.json", "SHA256.json")
    with zipfile.ZipFile(archive) as result:
        for name, expected in hashes.items():
            if hashlib.sha256(result.read(name)).hexdigest() != expected:
                raise ValueError("Archive de sortie corrompue")
    return archive, sha(archive)


def run(bundle_root, output):
    root = Path(bundle_root)
    output = Path(output)
    config = json.loads((root / "scripts/v3_cv/p28_config.json").read_text(encoding="utf-8"))
    if not 5 <= config["min_epochs"] <= config["epochs"] <= 10 or config["gpu_budget_seconds"] > 5400:
        raise ValueError("Budget pilote dépassé")
    if torch.__version__.split("+")[0] != config["torch_version"] or torchvision.__version__.split("+")[0] != config["torchvision_version"]:
        raise RuntimeError("Versions torch/torchvision différentes du protocole figé")
    if not torch.cuda.is_available():
        raise RuntimeError("GPU Colab requis")
    import onnx
    import onnxscript
    import onnxruntime
    if (onnx.__version__ != config["onnx_version"] or
            onnxscript.__version__ != config["onnxscript_version"] or
            onnxruntime.__version__ != config["onnxruntime_version"]):
        raise RuntimeError("Versions ONNX différentes du protocole figé")
    output.mkdir(parents=True, exist_ok=False)
    (output / "pilot-config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    environment = dict(python=platform.python_version(), torch=torch.__version__,
                       torchvision=torchvision.__version__, onnx=onnx.__version__,
                       onnxscript=onnxscript.__version__,
                       onnxruntime=onnxruntime.__version__, numpy=np.__version__,
                       opencv=cv2.__version__, psutil=psutil.__version__,
                       matplotlib=matplotlib.__version__, gpu=torch.cuda.get_device_name(0),
                       input_manifest_sha256=sha(root / "SHA256.json"))
    (output / "environment.json").write_text(json.dumps(environment, indent=2), encoding="utf-8")
    history = train(root / "train", output, epochs=config["epochs"], batch_size=config["batch_size"],
                    size=config["train_size"], patience=config["patience"], seed=config["seed"],
                    learning_rate=config["learning_rate"], max_seconds=config["gpu_budget_seconds"],
                    require_gpu=True, min_epochs=config["min_epochs"])
    if len(history) < config["min_epochs"]:
        raise RuntimeError("Budget GPU épuisé avant cinq époques ; pilote incomplet")
    curves(history, output / "curves.png")
    compare(output / "best.pt", root / "dev", output / "dev-comparison.json")
    export(output / "best.pt", output / "unet.onnx", size=config["train_size"])
    from scripts.v3_cv.unet import MobileSmallUNet
    model = MobileSmallUNet().eval()
    model.load_state_dict(torch.load(output / "best.pt", map_location="cpu", weights_only=True))
    sample = np.random.default_rng(config["seed"]).random(
        (1, 3, config["train_size"], config["train_size"]), dtype=np.float32)
    with torch.inference_mode():
        reference = model(torch.from_numpy(sample)).numpy()
    session = onnxruntime.InferenceSession(str(output / "unet.onnx"), providers=["CPUExecutionProvider"])
    candidate = session.run(None, {"image": sample})[0]
    max_difference = float(np.max(np.abs(reference - candidate)))
    if max_difference > 1e-3:
        raise RuntimeError(f"Écart PyTorch/ONNX : {max_difference}")
    (output / "onnx-verification.json").write_text(
        json.dumps(dict(max_abs_difference=max_difference, tolerance=1e-3,
                        input_shape=list(sample.shape)), indent=2), encoding="utf-8")
    archive, digest = package(output)
    return dict(epochs_completed=len(history), output_archive=str(archive), sha256=digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle_root", type=Path)
    parser.add_argument("output", type=Path)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2))
