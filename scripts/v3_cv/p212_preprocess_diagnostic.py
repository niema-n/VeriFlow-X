"""Frozen, exploratory ONNX preprocessing comparison on the public proxy.

This never changes the P2.5 thresholds or the qualified DEV datasets.
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

from scripts.v3_cv.p212_corpus import sha
from scripts.v3_cv.p212_public_proxy import ROOT, validate_manifest


STRATEGIES = ("pad_top_left", "pad_center", "stretch_square")


def prepare(image, strategy):
    h, w = image.shape[:2]
    if strategy == "stretch_square":
        rgb = cv2.cvtColor(cv2.resize(image, (512, 512), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        region = (0, 0, 512, 512)
    else:
        scale = 512 / max(h, w)
        sw, sh = round(w * scale), round(h * scale)
        resized = cv2.cvtColor(cv2.resize(image, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        x = (512 - sw) // 2 if strategy == "pad_center" else 0
        y = (512 - sh) // 2 if strategy == "pad_center" else 0
        rgb = np.zeros((512, 512, 3), np.uint8)
        rgb[y:y + sh, x:x + sw] = resized
        region = (x, y, sw, sh)
    tensor = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None], dtype=np.float32) / 255.0
    return tensor, region


def restore(logits, region, shape):
    x, y, w, h = region
    binary = (logits[y:y + h, x:x + w] > 0).astype(np.uint8)
    return cv2.resize(binary, (shape[1], shape[0]), interpolation=cv2.INTER_NEAREST)


def evaluate(root=ROOT, output=None):
    root = Path(root)
    proof = validate_manifest(root)
    manifest = json.loads((root / "manifest-v1.json").read_text(encoding="utf-8"))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    reports = {}
    for model in ("unet-p28", "unet-p210"):
        path = root / "models_experimental" / f"{model}-512.onnx"
        session = ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])
        strategies = {name: [] for name in STRATEGIES}
        for row in manifest["frames"]:
            if row["split"] != "DEV":
                continue
            image = cv2.imread(str(root / row["image"]))
            if image is None:
                raise ValueError(row["image"])
            truth = None
            if row["positive"]:
                truth = cv2.imread(str(root / row["mask"]), cv2.IMREAD_GRAYSCALE)
                if truth is None:
                    raise ValueError(row["mask"])
                truth = truth > 0
            for name in STRATEGIES:
                tensor, region = prepare(image, name)
                logits = session.run(None, {session.get_inputs()[0].name: tensor})[0][0, 0]
                mask = restore(logits, region, image.shape[:2]) > 0
                item = {"id": row["id"], "positive": row["positive"], "predicted_area": int(mask.sum())}
                if truth is None:
                    # A candidate negative remains subject to human review.
                    item["negative_pixel_candidate"] = bool(mask.any())
                else:
                    intersection = int((mask & truth).sum())
                    union = int((mask | truth).sum())
                    item["iou"] = intersection / union if union else 1.0
                    item["recall"] = intersection / int(truth.sum())
                strategies[name].append(item)
        reports[model] = {"onnx_sha256": sha(path), "strategies": {}}
        for name, rows in strategies.items():
            pos = [r for r in rows if r["positive"]]
            neg = [r for r in rows if not r["positive"]]
            reports[model]["strategies"][name] = {
                "positive_frames": len(pos), "negative_frames": len(neg),
                "mean_iou": float(np.mean([r["iou"] for r in pos])),
                "mean_recall": float(np.mean([r["recall"] for r in pos])),
                "negative_pixel_candidates": sum(r["negative_pixel_candidate"] for r in neg),
                "rows": rows,
            }
    report = {"scope": "public proxy v1 exploratory only; no threshold or model selection",
              "manifest_sha256": proof["manifest_sha256"], "opencv": cv2.__version__,
              "onnxruntime": ort.__version__, "models": reports}
    if output:
        Path(output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate(args.root, args.output)
    print(json.dumps({model: {name: {k: v for k, v in result.items() if k != "rows"}
                              for name, result in data["strategies"].items()}
                      for model, data in report["models"].items()}, indent=2))
