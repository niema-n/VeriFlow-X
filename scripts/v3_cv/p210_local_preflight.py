"""CPU-only checkpoint and dependency preflight before P2.10 evaluation."""

import argparse
import hashlib
import json
from pathlib import Path
import platform

import cv2
import numpy as np
import onnx
import onnxruntime
import onnxscript
import psutil
import torch
import torchvision

from scripts.v3_cv.unet import MobileSmallUNet


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def preflight(root, output):
    root, output = Path(root), Path(output)
    config = json.loads((root / "scripts/v3_cv/p210_config.json").read_text(encoding="utf-8"))
    if (torch.__version__.split("+")[0] != config["torch_version"] or
            torchvision.__version__.split("+")[0] != config["torchvision_version"] or
            onnx.__version__ != config["onnx_version"] or
            onnxscript.__version__ != config["onnxscript_version"] or
            onnxruntime.__version__ != config["onnxruntime_version"]):
        raise ValueError("Versions de dépendances différentes")
    if "CPUExecutionProvider" not in onnxruntime.get_available_providers():
        raise RuntimeError("ONNX Runtime CPU indisponible")
    torch.set_num_threads(2)
    checks = {}
    for name, checkpoint in (("p28", root / "reference/p28-best.pt"),
                             ("p210", output / "unet-p210.pt")):
        state = torch.load(checkpoint, map_location="cpu", weights_only=True)
        model = MobileSmallUNet().cpu().eval()
        model.load_state_dict(state, strict=True)
        with torch.inference_mode():
            logits = model(torch.zeros(1, 3, 64, 64))
        if logits.shape != (1, 1, 64, 64) or not torch.isfinite(logits).all():
            raise ValueError(f"Inférence CPU invalide : {name}")
        checks[name] = sha(checkpoint)
    decision = json.loads((output / "training/selection.json").read_text(encoding="utf-8"))
    selected = output / "training" / decision["selected_checkpoint"]
    if sha(selected) != checks["p210"]:
        raise ValueError("Checkpoint sélectionné différent")
    for seed in config["seeds"]:
        last = torch.load(output / "training" / f"seed-{seed}" / "last.pt",
                          map_location="cpu", weights_only=True)
        if last["seed"] != seed or last["epoch"] < config["min_epochs_per_seed"]:
            raise ValueError("Checkpoint de graine invalide")
    result = dict(device="cpu", cuda_available=torch.cuda.is_available(), python=platform.python_version(),
                  torch=torch.__version__, torchvision=torchvision.__version__, numpy=np.__version__,
                  opencv=cv2.__version__, onnx=onnx.__version__, onnxscript=onnxscript.__version__,
                  onnxruntime=onnxruntime.__version__, checkpoints_sha256=checks,
                  selected_seed=decision["selected_seed"], training_restarted=False,
                  rss_bytes=psutil.Process().memory_info().rss)
    (output / "cpu-preflight.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    print(json.dumps(preflight(**vars(parser.parse_args())), indent=2))
