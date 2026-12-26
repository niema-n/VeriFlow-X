"""P2.16: CPU optimisation study of a FROZEN checkpoint (no training, VAL only, never DEV/TEST).

Compares input sizes 256/384/512 (pad_top_left), ONNX Runtime graph-optimisation level and thread count, and
static INT8 quantisation (QDQ, calibrated on TRAIN frames). A checkpoint trained at 512 and run at 256/384 is a
LOWER BOUND of what a model trained at that size reaches; the Colab campaign trains the 384/256 arms to settle it.
Latency = full pipeline per 1920x1080 frame (resize, pad, ONNX, restore), median/p95 over the frames."""

import argparse
import json
import math
import os
from pathlib import Path
import statistics
import sys
from time import perf_counter

if os.environ.get("P213_EXTRA_PATH"):
    sys.path.append(os.environ["P213_EXTRA_PATH"])

import cv2
import numpy as np

from scripts.v3_cv.p213_data import pad_top_left
from scripts.v3_cv.p214_qualify import CAMPAIGN, CORPUS, META, THRESHOLDS, frame_row, manifest_rows, sha

WORK = Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-P216"


class SizedOnnx:
    def __init__(self, path, size, threads=2, level="all"):
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.intra_op_num_threads, o.inter_op_num_threads = threads, 1
        o.graph_optimization_level = {"all": ort.GraphOptimizationLevel.ORT_ENABLE_ALL, "basic": ort.GraphOptimizationLevel.ORT_ENABLE_BASIC,
                                      "off": ort.GraphOptimizationLevel.ORT_DISABLE_ALL}[level]
        self.s = ort.InferenceSession(str(path), sess_options=o, providers=["CPUExecutionProvider"])
        self.name, self.size = self.s.get_inputs()[0].name, size

    def mask(self, image):
        padded, _, (x, y, w, h) = pad_top_left(image, None, self.size)
        t = np.ascontiguousarray(cv2.cvtColor(padded, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)[None], np.float32) / 255.0
        logits = self.s.run(None, {self.name: t})[0][0, 0]
        return cv2.resize((logits[y:y + h, x:x + w] > 0).astype(np.uint8), (image.shape[1], image.shape[0]), interpolation=cv2.INTER_NEAREST) > 0


def export(checkpoint, destination, size):
    from scripts.v3_cv.export_onnx import export as ex
    ex(Path(checkpoint), Path(destination), size)
    return destination


def quantize_static(src, dst, size, calibration_images):
    from onnxruntime.quantization import CalibrationDataReader, QuantFormat, QuantType, quantize_static

    class Reader(CalibrationDataReader):
        def __init__(self):
            self.it = iter(calibration_images)

        def get_next(self):
            im = next(self.it, None)
            if im is None:
                return None
            p, _, _ = pad_top_left(im, None, size)
            return {"image": np.ascontiguousarray(cv2.cvtColor(p, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)[None], np.float32) / 255.0}

    quantize_static(str(src), str(dst), Reader(), quant_format=QuantFormat.QDQ, activation_type=QuantType.QUInt8, weight_type=QuantType.QInt8,
                    per_channel=True)
    return dst


def timings(model, images, warm=3):
    for _ in range(warm):
        model.mask(images[0])
    lat = []
    for im in images:
        t0 = perf_counter()
        model.mask(im)
        lat.append(perf_counter() - t0)
    lat.sort()
    return {"median_s": statistics.median(lat), "p95_s": lat[math.ceil(.95 * len(lat)) - 1], "frames": len(lat)}


def accuracy(model, rows):
    out = []
    for r in rows:
        image = cv2.imread(str(CORPUS / r["image"]))
        m = model.mask(image)
        if r["positive"]:
            truth = cv2.imread(str(CORPUS / r["mask"]), cv2.IMREAD_GRAYSCALE) > 0
            out.append(frame_row(m, truth, r["annotation"]["corners_tl_tr_br_bl"]))
    return {"iou": float(np.mean([o["iou"] for o in out])), "dice": float(np.mean([o["dice"] for o in out])),
            "recall": float(np.mean([o["recall"] for o in out])), "contour": float(np.mean([o["contour"] for o in out])),
            "frames": len(out)}


def run(checkpoint, output):
    import psutil
    WORK.mkdir(parents=True, exist_ok=True)
    val = [r for r in manifest_rows("VAL") if r["positive"]]
    images = [cv2.imread(str(CORPUS / r["image"])) for r in val[:40]]
    train = [r for r in json.loads((META / "manifest-v2.json").read_text(encoding="utf-8"))["frames"] if r["split"] == "TRAIN" and r["positive"]][::6][:40]
    calib = [cv2.imread(str(CORPUS / r["image"])) for r in train]
    proc, results = psutil.Process(), {"checkpoint_sha256": sha(checkpoint), "scope": "VAL positives only (30 frames) for accuracy; first 40 VAL frames for latency",
                                      "thresholds": {k: THRESHOLDS[k] for k in ("latency_median_s", "latency_p95_s")}, "variants": []}
    for size in (512, 384, 256):
        onnx = export(checkpoint, WORK / f"cand-{size}.onnx", size)
        for level in ("all", "basic"):
            for threads in (1, 2, 4):
                m = SizedOnnx(onnx, size, threads, level)
                t = timings(m, images)
                acc = accuracy(m, val) if (level == "all" and threads == 2) else None
                results["variants"].append({"size": size, "precision": "fp32", "graph_opt": level, "threads": threads, **t, "accuracy_val": acc,
                                            "rss_bytes": proc.memory_info().rss, "onnx_sha256": sha(onnx)})
        try:
            q = quantize_static(onnx, WORK / f"cand-{size}-int8.onnx", size, calib)
            for threads in (1, 2, 4):
                m = SizedOnnx(q, size, threads, "all")
                results["variants"].append({"size": size, "precision": "int8_static_qdq", "graph_opt": "all", "threads": threads, **timings(m, images),
                                            "accuracy_val": accuracy(m, val) if threads == 2 else None, "rss_bytes": proc.memory_info().rss,
                                            "onnx_sha256": sha(q), "model_bytes": Path(q).stat().st_size})
        except Exception as exc:  # quantisation not technically workable: report it, do not hide it
            results["variants"].append({"size": size, "precision": "int8_static_qdq", "error": f"{type(exc).__name__}: {exc}"[:300]})
    ref = next(v for v in results["variants"] if v["size"] == 512 and v["precision"] == "fp32" and v["graph_opt"] == "all" and v["threads"] == 2)
    for v in results["variants"]:
        if "median_s" in v:
            v["speedup_vs_512_fp32_2t"] = ref["median_s"] / v["median_s"]
            v["meets_latency_thresholds"] = v["median_s"] <= THRESHOLDS["latency_median_s"] and v["p95_s"] <= THRESHOLDS["latency_p95_s"]
    Path(output).write_text(json.dumps(results, indent=1), encoding="utf-8")
    return results


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoint", type=Path, default=CAMPAIGN / "T2-seed2613" / "best_candidate.pt")
    ap.add_argument("--output", type=Path, default=META / "p216-cpu-optimisation.json")
    a = ap.parse_args()
    r = run(a.checkpoint, a.output)
    for v in r["variants"]:
        if "median_s" in v and v["threads"] in (2,):
            acc = v.get("accuracy_val")
            print(v["size"], v["precision"], v["graph_opt"], v["threads"], round(v["median_s"], 3), round(v["p95_s"], 3), acc and {k: round(x, 3) for k, x in acc.items() if k != "frames"}, v["meets_latency_thresholds"])
        elif "error" in v:
            print(v)
