"""PyTorch vs ONNX Runtime parity on public images with an identical input tensor.

Never reads ground-truth masks: it only compares two runtimes (and two input
geometries) with each other, so it consumes no DEV evaluation. Tolerance 1e-3 on
logits is the one fixed in P2.10. Run with an interpreter that has torch and
onnxruntime, from the repository root, e.g.
  python -m scripts.v3_cv.p212_parity --manifest M.json --root R --output out.json
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics

import cv2
import numpy as np
import onnxruntime as ort
import torch

from scripts.v3_cv.p212_preprocess_diagnostic import prepare, restore
from scripts.v3_cv.unet import MobileSmallUNet

LOCAL = Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-P210-local"
MODELS = {
    "unet-p28": (LOCAL / "p210" / "reference" / "p28-best.pt", LOCAL / "P210-results" / "unet-p28-512.onnx"),
    "unet-p210": (LOCAL / "P210-results" / "unet-p210.pt", LOCAL / "P210-results" / "unet-p210-512.onnx"),
}
TOLERANCE = 1e-3
STRATEGY = "pad_top_left"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rectangular_mask(model, image, size=512):
    """The P2.10 PyTorch route (scripts.v3_cv.compare.infer): no padding, native aspect ratio."""
    height, width = image.shape[:2]
    scale = size / max(height, width)
    resized = cv2.resize(image, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
    tensor = torch.from_numpy(cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).copy()).permute(2, 0, 1).unsqueeze(0).float() / 255
    with torch.inference_mode():
        logits = model(tensor)[0, 0].numpy()
    return cv2.resize((logits > 0).astype(np.uint8), (width, height), interpolation=cv2.INTER_NEAREST) > 0


def run(manifest_path, root, output=None, limit=None):
    torch.set_num_threads(2)
    options = ort.SessionOptions()
    options.intra_op_num_threads, options.inter_op_num_threads = 2, 1
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    rows = manifest["frames"][:limit] if limit else manifest["frames"]
    report = {"scope": "runtime parity on identical 512x512 tensors; no ground truth read", "tolerance_logits": TOLERANCE,
              "strategy": STRATEGY, "images": len(rows), "manifest_sha256": sha(manifest_path),
              "versions": {"torch": torch.__version__, "onnxruntime": ort.__version__, "opencv": cv2.__version__,
                           "numpy": np.__version__, "python": platform.python_version()}, "models": {}}
    for name, (checkpoint, onnx_path) in MODELS.items():
        model = MobileSmallUNet().eval()
        model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
        session = ort.InferenceSession(str(onnx_path), sess_options=options, providers=["CPUExecutionProvider"])
        input_name = session.get_inputs()[0].name
        per_image, route_iou, route_failures = [], [], 0
        for row in rows:
            image = cv2.imread(str(Path(root) / row["image"]))
            tensor, region = prepare(image, STRATEGY)
            with torch.inference_mode():
                torch_logits = model(torch.from_numpy(tensor.copy()))[0, 0].numpy()
            onnx_logits = session.run(None, {input_name: tensor})[0][0, 0]
            diff = np.abs(torch_logits - onnx_logits)
            torch_mask, onnx_mask = torch_logits > 0, onnx_logits > 0
            per_image.append({"id": row["id"], "split": row["split"], "positive": row["positive"],
                              "max_abs_logit_diff": float(diff.max()), "mean_abs_logit_diff": float(diff.mean()),
                              "binary_disagreement": float((torch_mask != onnx_mask).mean()),
                              "tensor_sha256": hashlib.sha256(tensor.tobytes()).hexdigest()[:16]})
            try:  # effect of input geometry: PyTorch rectangular vs PyTorch padded, both mapped to the original size
                padded = restore(torch_logits, region, image.shape[:2]) > 0
                rect = rectangular_mask(model, image)
                union = int((padded | rect).sum())
                route_iou.append(int((padded & rect).sum()) / union if union else 1.0)
            except Exception:
                route_failures += 1
        maxima = [r["max_abs_logit_diff"] for r in per_image]
        report["models"][name] = {
            "checkpoint_sha256": sha(checkpoint), "onnx_sha256": sha(onnx_path),
            "max_abs_logit_diff": max(maxima), "median_max_abs_logit_diff": statistics.median(maxima),
            "mean_binary_disagreement": float(np.mean([r["binary_disagreement"] for r in per_image])),
            "max_binary_disagreement": max(r["binary_disagreement"] for r in per_image),
            "images_over_tolerance": sum(m > TOLERANCE for m in maxima),
            "parity_pass": all(m <= TOLERANCE for m in maxima),
            "route_effect": {"images": len(route_iou), "failures": route_failures,
                             "mean_iou_between_padded_and_rectangular_torch": float(np.mean(route_iou)) if route_iou else None,
                             "min_iou": float(min(route_iou)) if route_iou else None},
            "by_split": {s: {"n": sum(r["split"] == s for r in per_image),
                             "max_abs_logit_diff": max((r["max_abs_logit_diff"] for r in per_image if r["split"] == s), default=None)}
                         for s in ("TRAIN", "VAL", "DEV")},
            "worst_images": sorted(per_image, key=lambda r: -r["max_abs_logit_diff"])[:3]}
    report["parity_pass"] = all(m["parity_pass"] for m in report["models"].values())
    if output:
        Path(output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    result = run(args.manifest, args.root, args.output, args.limit)
    print(json.dumps({k: (v if k != "models" else {n: {kk: vv for kk, vv in m.items() if kk != "worst_images"}
                                                    for n, m in v.items()}) for k, v in result.items()}, indent=2))
