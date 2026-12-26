"""Entry point of the P2.13 campaign. `--dry-run` and `--pilot` are CPU-safe and never train for real.
The real campaign refuses to start without --i-have-p214-authorisation and a CUDA device."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from time import monotonic

if os.environ.get("P213_EXTRA_PATH"):  # optional packages (onnx) installed outside the interpreter
    sys.path.append(os.environ["P213_EXTRA_PATH"])

import torch

from scripts.v3_cv.p213_train import load_data, run_arm


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--package", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--config", type=Path, default=Path(__file__).with_name("p213_config.json"))
    ap.add_argument("--arms", nargs="*", default=["T1", "T2", "T3", "T4"])
    ap.add_argument("--seeds", nargs="*", type=int)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="CPU, tiny subset, 2 epochs, export + parity if onnx is installed")
    mode.add_argument("--pilot", action="store_true", help="GPU timing only: 1 epoch on 100 pairs, no export")
    ap.add_argument("--i-have-p214-authorisation", action="store_true")
    a = ap.parse_args()
    cfg = json.loads(a.config.read_text(encoding="utf-8"))
    seeds = a.seeds or cfg["seeds"]
    real = not (a.dry_run or a.pilot)
    if real and not a.i_have_p214_authorisation:
        sys.exit("Refused: the real training campaign needs the explicit P2.14 authorisation (--i-have-p214-authorisation).")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if (real or a.pilot) and device.type != "cuda":
        sys.exit("CUDA GPU required for the pilot and the campaign.")
    torch.set_num_threads(2)
    data = load_data(cfg, a.package)
    limits = None
    if a.dry_run:
        limits = {"max_items": 12, "samples_per_epoch": 8, "batch_size": 2, "workers": 0, "max_epochs": 2, "per_run_budget_s": 600}
        arms, seeds = [a.arms[0], "T2"] if len(a.arms) > 1 else a.arms, seeds[:1]
        arms = list(dict.fromkeys(arms))
    elif a.pilot:
        limits = {"max_items": 50, "samples_per_epoch": 100, "max_epochs": 1}
        arms, seeds = ["T2"], seeds[:1]
    else:
        arms = a.arms
    a.out.mkdir(parents=True, exist_ok=True)
    start = monotonic()
    summary = {"mode": "dry-run" if a.dry_run else "pilot" if a.pilot else "campaign", "device": str(device),
               "config_sha256": hashlib.sha256(a.config.read_bytes()).hexdigest(), "runs": []}
    for arm in arms:
        for seed in seeds:
            if monotonic() - start >= cfg["campaign_budget_s"]:
                summary["stopped"] = "campaign_budget"
                break
            r = run_arm(cfg, arm, seed, a.out, data, device, limits=limits, campaign_clock=lambda: monotonic() - start,
                        export=not a.pilot and (not a.dry_run or _has_onnx()))
            summary["runs"].append({k: r.get(k) for k in ("arm", "seed", "epochs", "stop_reason", "elapsed_s", "best_val_score", "selected_checkpoint")}
                                   | {"val_iou": (r.get("val_report") or {}).get("iou", {}).get("mean"),
                                      "val_recall": (r.get("val_report") or {}).get("recall", {}).get("mean"),
                                      "onnx_parity": (r.get("onnx") or {}).get("parity_pass")})
            if a.pilot:
                summary["pilot_seconds_per_epoch"] = r["history_tail"]["elapsed_s"]
                summary["pilot_peak_gpu_memory_mb"] = torch.cuda.max_memory_allocated() / 2**20
    summary["campaign_elapsed_s"] = monotonic() - start
    (a.out / "campaign-summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


def _has_onnx():
    try:
        import onnx  # noqa: F401
        return True
    except ImportError:
        return False


if __name__ == "__main__":
    main()
