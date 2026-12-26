"""Export a trained binary segmenter and benchmark the same graph on CPU."""

import argparse
import json
from pathlib import Path
import statistics
from time import perf_counter

import numpy as np
import psutil
import torch

from scripts.v3_cv.unet import MobileSmallUNet


def export(checkpoint: Path, destination: Path, size=256):
    model = MobileSmallUNet().eval()
    model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
    example = torch.zeros(1, 3, size, size)
    torch.onnx.export(model, example, destination, input_names=["image"], output_names=["logits"],
                      opset_version=18, dynamic_axes={"image": {0: "batch"}, "logits": {0: "batch"}})
    import onnx

    graph = onnx.load(destination, load_external_data=True)
    onnx.checker.check_model(graph)
    # The model is small enough to keep all weights in one portable ONNX file.
    onnx.save_model(graph, destination, save_as_external_data=False)
    sidecar = destination.with_name(destination.name + ".data")
    if sidecar.exists():
        sidecar.unlink()
    onnx.checker.check_model(onnx.load(destination))


def benchmark(path: Path, size=256, repetitions=50):
    import onnxruntime as ort

    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    process = psutil.Process()
    peak = process.memory_info().rss
    sample = np.zeros((1, 3, size, size), np.float32)
    for _ in range(5):
        session.run(None, {"image": sample})
    latencies = []
    for _ in range(repetitions):
        started = perf_counter()
        session.run(None, {"image": sample})
        latencies.append(perf_counter() - started)
        peak = max(peak, process.memory_info().rss)
    ordered = sorted(latencies)
    return dict(repetitions=repetitions, median_s=statistics.median(ordered),
                p95_s=ordered[int(.95 * len(ordered)) - 1], peak_rss_bytes=peak)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--size", type=int, default=256)
    args = parser.parse_args()
    export(args.checkpoint, args.destination, args.size)
    print(json.dumps(benchmark(args.destination, args.size), indent=2))
