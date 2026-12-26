"""Local hardware probe for the P2.15-P2.18 campaign: backends, training-step time, data-loader throughput,
inference latency and memory. Short (minutes), no checkpoint written, no training run."""

import json
import os
from pathlib import Path
import platform
import sys
from time import perf_counter

import numpy as np
import psutil
import torch

from scripts.v3_cv.p213_train import bce_dice, sampling_weights
from scripts.v3_cv.p215_run import make_data
from scripts.v3_cv.unet import MobileSmallUNet


def probe(package, output):
    cfg = json.loads((Path(__file__).with_name("p215_config.json")).read_text(encoding="utf-8"))
    proc = psutil.Process()
    hw = {"platform": platform.platform(), "python": sys.version.split()[0], "torch": torch.__version__, "torch_cuda_build": torch.version.cuda,
          "cuda_available": torch.cuda.is_available(), "cpu_logical": os.cpu_count(), "cpu_physical": psutil.cpu_count(logical=False),
          "ram_total_gb": round(psutil.virtual_memory().total / 2**30, 1), "ram_available_gb": round(psutil.virtual_memory().available / 2**30, 1)}
    try:
        import onnxruntime as ort
        hw["onnxruntime"], hw["ort_providers"] = ort.__version__, ort.get_available_providers()
    except ImportError:
        pass
    data = make_data(cfg, package, None)
    items = [i for i in data["items_train"] if i["domain"] == "public"][:64] + [i for i in data["items_train"] if i["domain"] == "synthetic"][:64]
    out = {"hardware": hw, "train_step": {}, "loader": {}}
    for level in ("base", "full_clutter"):
        ds = data["dataset_factory"](items, level, 1, True)
        t0 = perf_counter()
        for k in range(32):
            ds[k]
        out["loader"][level] = {"seconds_per_sample_single_process": (perf_counter() - t0) / 32}
    torch.set_num_threads(os.cpu_count() or 4)
    ds = data["dataset_factory"](items, "full_clutter", 1, True)
    for size in (512, 384, 256):
        for batch in (4, 8):
            ds.size = size
            xs = [ds[k] for k in range(batch)]
            images, masks = torch.stack([x for x, _ in xs]), torch.stack([m for _, m in xs])
            model = MobileSmallUNet()
            opt = torch.optim.AdamW(model.parameters(), lr=1e-4)
            times = []
            for step in range(4):
                t0 = perf_counter()
                opt.zero_grad()
                loss = bce_dice(model(images), masks)
                loss.backward()
                opt.step()
                times.append(perf_counter() - t0)
            out["train_step"][f"{size}px_batch{batch}"] = {"seconds_per_step_median_excluding_first": float(np.median(times[1:])),
                                                             "seconds_per_sample": float(np.median(times[1:]) / batch), "rss_gb": proc.memory_info().rss / 2**30}
    model = MobileSmallUNet().eval()
    x = torch.zeros(1, 3, 512, 512)
    with torch.inference_mode():
        for _ in range(2):
            model(x)
        t0 = perf_counter()
        for _ in range(5):
            model(x)
    out["torch_cpu_inference_512_s"] = (perf_counter() - t0) / 5
    out["peak_rss_gb"] = proc.memory_info().rss / 2**30
    Path(output).write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(probe(Path(sys.argv[1]), Path(sys.argv[2])), indent=1))
