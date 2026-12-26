"""P2.15 entry point: leave-one-background-out folds and the final all-background runs.
--dry-run / --pilot are CPU-safe or timing-only; --lobo and --final need --i-have-p215-authorisation and a GPU."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from time import monotonic

if os.environ.get("P213_EXTRA_PATH"):
    sys.path.append(os.environ["P213_EXTRA_PATH"])

import torch

from scripts.v3_cv.p213_data import internal_split, public_items, synthetic_items
from scripts.v3_cv.p213_train import run_arm
from scripts.v3_cv.p215_data import P215Dataset, fold_items, load_bank


def make_data(cfg, root, held):
    root = Path(root)
    pub = public_items(root / "public" / "manifest-p215.json", root / "public", root / "public" / "exclusions-v2.json", ("TRAIN", "VAL"))
    train_pub, report = fold_items(pub, held)
    syn = synthetic_items(root / "synthetic")
    train, val = internal_split(train_pub + syn)
    bank = load_bank(root)
    assert not any(i["split"] == "DEV" for i in train + val + report)
    return {"items_train": train, "items_val_internal": val, "items_val_report": report, "package_root": root,
            "dataset_factory": lambda items, level, seed, extent: P215Dataset(items, level, seed=seed, bank=bank, positive_extent_for_synthetic=extent)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--package", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--config", type=Path, default=Path(__file__).with_name("p215_config.json"))
    ap.add_argument("--folds", nargs="*")
    ap.add_argument("--arms", nargs="*")
    ap.add_argument("--seeds", nargs="*", type=int)
    m = ap.add_mutually_exclusive_group(required=True)
    m.add_argument("--dry-run", action="store_true")
    m.add_argument("--pilot", action="store_true")
    m.add_argument("--lobo", action="store_true")
    m.add_argument("--final", action="store_true")
    m.add_argument("--sizes", action="store_true", help="P2.16 arms trained at 384 and 256")
    m.add_argument("--progressive", action="store_true", help="staged 2-3 h plan with early stopping (recommended)")
    ap.add_argument("--sync-to", type=Path, help="Google Drive folder: checkpoints/history are copied after every epoch and restored on resume")
    ap.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    ap.add_argument("--allow-cpu-hours", action="store_true", help="accept a real run on CPU (hours); never implied")
    ap.add_argument("--budget-s", type=float, help="remaining GPU seconds for this invocation (the notebook subtracts what earlier cells used)")
    ap.add_argument("--i-have-p215-authorisation", action="store_true")
    a = ap.parse_args()
    cfg = json.loads(a.config.read_text(encoding="utf-8"))
    if a.budget_s is not None:
        cfg["campaign_budget_s"] = min(cfg["campaign_budget_s"], a.budget_s)
    real = a.lobo or a.final or a.sizes or a.progressive
    if real and not a.i_have_p215_authorisation:
        sys.exit("Refused: the real P2.15 runs need the explicit P2.15 authorisation (--i-have-p215-authorisation).")
    device = torch.device("cuda" if a.device != "cpu" and torch.cuda.is_available() else "cpu")
    if a.device == "cuda" and device.type != "cuda":
        sys.exit("--device cuda requested but no CUDA device is available.")
    if real and device.type != "cuda" and not a.allow_cpu_hours:
        sys.exit("No CUDA GPU: a real run on CPU takes many hours; refused unless --allow-cpu-hours is given explicitly.")
    torch.set_num_threads(2)
    a.out.mkdir(parents=True, exist_ok=True)
    start, summary = monotonic(), {"device": str(device), "config_sha256": hashlib.sha256(a.config.read_bytes()).hexdigest(), "runs": []}
    plan = []  # (held_background, arm, seed, limits, export)
    if a.dry_run:
        limits = {"max_items": 12, "samples_per_epoch": 8, "batch_size": 2, "workers": 0, "max_epochs": 2, "per_run_budget_s": 600}
        plan = [("background05", "A2", cfg["seeds_lobo"][0], limits, False), (None, "A3", cfg["seeds_final"][0], limits, _has_onnx())]
        summary["mode"] = "dry-run"
    elif a.pilot:
        plan = [(None, "A2", cfg["seeds_final"][0], {"max_items": 50, "samples_per_epoch": 100, "max_epochs": 1}, False)]
        summary["mode"] = "pilot"
    elif a.lobo:
        sec = cfg["lobo"]
        for fold in a.folds or sec["folds"]:
            for arm in a.arms or sec["arms"]:
                for seed in a.seeds or cfg["seeds_lobo"]:
                    plan.append((fold, arm, seed, {"max_epochs": sec["max_epochs"], "per_run_budget_s": sec["per_run_budget_s"]}, False))
        summary["mode"] = "lobo"
    elif a.sizes:
        sec = cfg["sizes"]
        for arm in a.arms or sec["arms"]:
            for seed in a.seeds or sec["seeds"]:
                plan.append((None, arm, seed, {"max_epochs": sec["max_epochs"], "per_run_budget_s": sec["per_run_budget_s"]}, True))
        summary["mode"] = "sizes"
    else:
        sec = cfg["final"]
        for arm in a.arms or sec["arms"]:
            for seed in a.seeds or cfg["seeds_final"]:
                plan.append((None, arm, seed, {"max_epochs": sec["max_epochs"], "per_run_budget_s": sec["per_run_budget_s"]}, True))
        summary["mode"] = "final"
    if a.progressive:
        from scripts.v3_cv.p215_progressive import progressive
        res = progressive(cfg, a.package, a.out, device, a.sync_to, a.budget_s)
        print(json.dumps(res, indent=1))
        return
    cache = {}
    for held, arm, seed, limits, export in plan:
        if monotonic() - start >= cfg["campaign_budget_s"]:
            summary["stopped"] = "campaign_budget"
            break
        data = cache.setdefault(held, make_data(cfg, a.package, held))
        folder = a.out / (f"lobo-{held}" if held else "final")
        if a.sync_to:
            data["on_epoch"] = lambda out, root=a.out, drive=a.sync_to: sync_copy(out, drive / out.relative_to(root))
            restore = a.sync_to / (folder / f"{arm}-seed{seed}").relative_to(a.out)
            if restore.exists() and not (folder / f"{arm}-seed{seed}").exists():
                shutil.copytree(restore, folder / f"{arm}-seed{seed}")  # resume after a Colab disconnection
        r = run_arm(cfg, arm, seed, folder, data, device, limits=limits, campaign_clock=lambda: monotonic() - start, export=export)
        rep = r.get("val_report") or {}
        summary["runs"].append({"fold": held or "all", "arm": arm, "seed": seed, "epochs": r["epochs"], "stop_reason": r["stop_reason"],
                                "elapsed_s": r["elapsed_s"], "val_iou": rep.get("iou", {}).get("mean"), "val_recall": rep.get("recall", {}).get("mean"),
                                "by_background": rep.get("by_background"), "val_fp": rep.get("negative_false_positives"),
                                "onnx_parity": (r.get("onnx") or {}).get("parity_pass"), "train_items": r["n_train_items"], "report_items": len(data["items_val_report"])})
        if a.sync_to:
            sync_copy(folder / f"{arm}-seed{seed}", a.sync_to / (folder / f"{arm}-seed{seed}").relative_to(a.out))
        if a.pilot:
            summary["pilot_seconds_per_epoch"] = r["history_tail"]["elapsed_s"]
            summary["pilot_peak_gpu_memory_mb"] = torch.cuda.max_memory_allocated() / 2**20 if device.type == "cuda" else None
            import psutil
            summary["pilot_peak_rss_mb"] = psutil.Process().memory_info().rss / 2**20
    summary["elapsed_s"] = monotonic() - start
    if a.sync_to:
        a.sync_to.mkdir(parents=True, exist_ok=True)
    (a.out / f"summary-{summary['mode']}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    if a.sync_to:
        shutil.copy2(a.out / f"summary-{summary['mode']}.json", a.sync_to / f"summary-{summary['mode']}.json")
    print(json.dumps(summary, indent=1))


def sync_copy(src, dst):
    """Copy a run folder (checkpoints, history, result, onnx) to the Drive mirror; never deletes anything."""
    dst = Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for f in Path(src).iterdir():
        if f.is_file():
            shutil.copy2(f, dst / f.name)


def _has_onnx():
    try:
        import onnx  # noqa: F401
        return True
    except ImportError:
        return False


if __name__ == "__main__":
    main()
