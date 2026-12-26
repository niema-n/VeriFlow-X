"""P2.13 trainer for the MobileNetV3-Small U-Net: one (arm, seed) run with early stopping, budget guards,
resume, eligibility rules from P2.10, VAL report (never DEV), ONNX 512 export and PyTorch/ONNX parity.
Nothing here is executed by importing it; the real campaign is launched only by p213_run."""

import hashlib
import json
import math
from pathlib import Path
import random
from time import monotonic

import cv2
import numpy as np
import torch
from torch.utils.data import DataLoader, WeightedRandomSampler

from scripts.v3_cv.p213_data import P213Dataset, SIZE, internal_split, pad_top_left, public_items, synthetic_items
from scripts.v3_cv.unet import MobileSmallUNet

THRESHOLDS_P25 = {"iou": 0.85, "dice": 0.92, "recall": 0.95, "contour": 0.90, "fp_rate": 0.02}  # frozen, reporting only


def bce_dice(logits, targets):
    bce = torch.nn.functional.binary_cross_entropy_with_logits(logits, targets)
    p = logits.sigmoid()
    inter = (p * targets).sum((2, 3))
    dice = (2 * inter + 1) / (p.sum((2, 3)) + targets.sum((2, 3)) + 1)
    return bce + (1 - dice).mean()


def sampling_weights(items, cfg_arm, cfg):
    """Public and synthetic pools get equal total mass (replay ratio 1:1); inside a pool, negatives and low-light
    synthetic frames are up-weighted exactly as in P2.10 (negative 1.5 by default, low_light 2.0)."""
    w = []
    for i in items:
        base = cfg_arm["negative_weight"] if not i["positive"] else (2.0 if i["family"].startswith("low_light") else 1.0)
        w.append(base)
    w = np.array(w, np.float64)
    for domain, ratio in (("public", 1.0), ("synthetic", cfg["replay_ratio"])):
        idx = [k for k, i in enumerate(items) if i["domain"] == domain]
        if idx:
            w[idx] = w[idx] / w[idx].sum() * (1.0 if domain == "public" else ratio)
    return torch.tensor(w, dtype=torch.double)


def batch_metrics(logits, masks):
    pred, truth = logits > 0, masks > .5
    inter = (pred & truth).sum((1, 2, 3)).float()
    union = (pred | truth).sum((1, 2, 3)).float()
    t, p = truth.sum((1, 2, 3)).float(), pred.sum((1, 2, 3)).float()
    pos = t > 0
    return {"iou": (inter[pos] / union[pos].clamp_min(1)).tolist(), "dice": (2 * inter[pos] / (t[pos] + p[pos]).clamp_min(1)).tolist(),
            "recall": (inter[pos] / t[pos]).tolist(), "fp": (p[~pos] > 0).float().tolist(),
            "fp_p25": (p[~pos] >= 0.08 * logits.shape[-1] * logits.shape[-2]).float().tolist()}


@torch.inference_mode()
def evaluate(model, items, cfg, device, batch_size):
    out = {}
    for domain in ("public", "synthetic"):
        subset = [i for i in items if i["domain"] == domain]
        if not subset:
            continue
        loader = DataLoader(P213Dataset(subset, "none", train=False, positive_extent_for_synthetic=cfg["synthetic_extent"], size=cfg.get("size", SIZE)), batch_size=batch_size)
        acc = {"iou": [], "dice": [], "recall": [], "fp": [], "fp_p25": []}
        model.eval()
        for images, masks in loader:
            for k, v in batch_metrics(model(images.to(device)).float(), masks.to(device)).items():
                acc[k].extend(v)
        out[domain] = {k: (float(np.mean(v)) if v else None) for k, v in acc.items()} | {"n_pos": len(acc["iou"]), "n_neg": len(acc["fp"])}
    return out


def decide_stop(history, cfg, elapsed_run, elapsed_campaign=0.0, campaign_budget=None):
    """Pure function (unit-tested). Returns a stop reason or None."""
    last = history[-1]
    if not all(math.isfinite(last[k]) for k in ("loss", "val_score")):
        return "non_finite_loss"
    if campaign_budget is not None and elapsed_campaign >= campaign_budget:
        return "campaign_budget"
    if elapsed_run >= cfg["per_run_budget_s"]:
        return "run_budget"
    ea = cfg.get("early_abort")
    if ea and len(history) == ea["after_epoch"] and last["val_score"] < ea["min_val_score"]:
        return "early_abort_not_promising"  # P2.14 healthy runs were >= 0.88 at epoch 3; collapsed ones were 0.0
    if len(history) >= cfg["max_epochs"]:
        return "max_epochs"
    best = max(h["val_score"] for h in history)
    stale = len(history) - 1 - max(i for i, h in enumerate(history) if h["val_score"] == best)
    if len(history) >= cfg["min_epochs"] and stale >= cfg["patience"]:
        return "patience"
    ov = cfg["overfit"]
    if len(history) >= cfg["min_epochs"] and last["train_iou"] >= ov["train_iou"] and stale >= ov["stale"]:
        return "overfit_train_iou"
    return None


def eligible(val, cfg):
    pos = [val[d] for d in val if val[d]["n_pos"]]
    neg = [val[d] for d in val if val[d]["n_neg"]]
    recall = float(np.mean([p["recall"] for p in pos]))
    fp = float(np.mean([n["fp_p25"] for n in neg])) if neg else 0.0  # P2.5 definition (area >= 8%), not "any pixel"
    return recall >= cfg["eligible"]["recall"] and fp <= cfg["eligible"]["fp"]


def val_report(model, items, device, size=SIZE):
    """VAL (official quadrilaterals, 36 images) restored to the original resolution; per-document bootstrap on IoU.
    Reporting only: never used to select an epoch."""
    rows, bg_rows = {}, {}
    model.eval()
    with torch.inference_mode():
        for it in items:
            image = cv2.imread(str(it["image"]))
            padded, _, (x, y, w, h) = pad_top_left(image, None, size)
            tensor = torch.from_numpy(cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)).permute(2, 0, 1)[None].float().div(255).to(device)
            logits = model(tensor)[0, 0].float().cpu().numpy()
            pred = cv2.resize((logits[y:y + h, x:x + w] > 0).astype(np.uint8), (image.shape[1], image.shape[0]), interpolation=cv2.INTER_NEAREST) > 0
            if it["positive"]:
                truth = cv2.imread(str(it["mask"]), cv2.IMREAD_GRAYSCALE) > 0
                inter = int((pred & truth).sum())
                frame = {"iou": inter / max(int((pred | truth).sum()), 1), "recall": inter / int(truth.sum()),
                         "precision": inter / max(int(pred.sum()), 1), "dice": 2 * inter / max(int(pred.sum() + truth.sum()), 1)}
                rows.setdefault(it["document"], []).append(frame)
                bg_rows.setdefault(it.get("background"), []).append(frame)
            else:
                rows.setdefault("__negatives__", []).append({"fp": float(pred.any())})
    docs = {d: v for d, v in rows.items() if d != "__negatives__"}
    rng = np.random.default_rng(20261222)
    out = {"documents": len(docs), "frames": sum(len(v) for v in docs.values())}
    for k in ("iou", "dice", "recall", "precision"):
        per_doc = np.array([np.mean([f[k] for f in v]) for v in docs.values()])
        draws = rng.integers(0, len(per_doc), (2000, len(per_doc)))
        means = per_doc[draws].mean(axis=1)
        out[k] = {"mean": float(per_doc.mean()), "ci95": [float(np.quantile(means, .025)), float(np.quantile(means, .975))]}
    out["by_background"] = {str(bg): {m: float(np.mean([f[m] for f in fr])) for m in ("iou", "recall", "precision")} | {"frames": len(fr)}
                            for bg, fr in bg_rows.items() if bg}
    neg = rows.get("__negatives__", [])
    out["negative_false_positives"] = {"n": len(neg), "positives": int(sum(f["fp"] for f in neg)), "note": "6 negatives cannot test the 2% criterion"}
    out["p25_thresholds_unchanged"] = THRESHOLDS_P25
    return out


def build_model(arm, cfg, root):
    model = MobileSmallUNet()
    extra = cfg.get("init_checkpoints", {})
    if arm["init"] in extra:  # P2.15 warm starts, e.g. the frozen P2.14 candidate
        model.load_state_dict(torch.load(Path(root) / extra[arm["init"]], map_location="cpu", weights_only=True))
    elif arm["init"] == "p210":
        state = torch.load(Path(root) / cfg["init_checkpoint"], map_location="cpu", weights_only=True)
        model.load_state_dict(state)
    elif arm["init"] != "random":
        raise ValueError(arm["init"])
    return model


def export_and_check(checkpoint, destination, val_items, tolerance=1e-3, n=8, size=SIZE):
    """ONNX 512x512 (opset 18, batch axis dynamic) and PyTorch/ONNX parity on identical pad_top_left tensors."""
    import onnxruntime as ort
    from scripts.v3_cv.export_onnx import export
    export(Path(checkpoint), Path(destination), size)
    model = MobileSmallUNet().eval()
    model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
    session = ort.InferenceSession(str(destination), providers=["CPUExecutionProvider"])
    worst = 0.0
    for it in val_items[:n]:
        tensor = torch.from_numpy(cv2.cvtColor(pad_top_left(cv2.imread(str(it["image"])), None, size)[0], cv2.COLOR_BGR2RGB)).permute(2, 0, 1)[None].float().div(255)
        with torch.inference_mode():
            a = model(tensor).numpy()
        b = session.run(None, {session.get_inputs()[0].name: tensor.numpy()})[0]
        worst = max(worst, float(np.abs(a - b).max()))
    return {"onnx": str(destination), "onnx_sha256": hashlib.sha256(Path(destination).read_bytes()).hexdigest(),
            "images": min(n, len(val_items)), "max_abs_logit_diff": worst, "parity_pass": worst <= tolerance}


def run_arm(cfg, arm_name, seed, out_root, data, device, *, limits=None, campaign_clock=None, export=True):
    """data = dict(items_train, items_val_internal, items_val_report, package_root)."""
    arm = cfg["arms"][arm_name]
    cfg = {**cfg, "size": arm.get("size", cfg.get("size", SIZE))}  # P2.16: an arm may train and export at 384 or 256
    out = Path(out_root) / f"{arm_name}-seed{seed}"
    if (out / "result.json").exists():
        return json.loads((out / "result.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(seed); np.random.seed(seed); random.seed(seed)
    if device.type == "cuda":
        torch.backends.cudnn.deterministic, torch.backends.cudnn.benchmark = True, False
    limits = limits or {}
    train_items, val_items = data["items_train"], data["items_val_internal"]
    if limits.get("max_items"):
        pub = [i for i in train_items if i["domain"] == "public"][:limits["max_items"]]
        syn = [i for i in train_items if i["domain"] == "synthetic"][:limits["max_items"]]
        train_items = pub + syn
        val_items = [i for i in val_items if i["domain"] == "public"][:limits["max_items"] // 2] + [i for i in val_items if i["domain"] == "synthetic"][:limits["max_items"] // 2]
    factory = data.get("dataset_factory")
    dataset = (factory(train_items, arm["aug"], seed, cfg["synthetic_extent"]) if factory
               else P213Dataset(train_items, arm["aug"], seed=seed, positive_extent_for_synthetic=cfg["synthetic_extent"]))
    dataset.size = cfg["size"]
    n_pub = sum(i["domain"] == "public" for i in train_items)
    sampler = WeightedRandomSampler(sampling_weights(train_items, arm, cfg), num_samples=limits.get("samples_per_epoch", 2 * n_pub), replacement=True,
                                    generator=torch.Generator().manual_seed(seed))
    batch = limits.get("batch_size", cfg["batch_size"])
    loader = DataLoader(dataset, batch_size=batch, sampler=sampler, num_workers=limits.get("workers", cfg["workers"]),
                        persistent_workers=limits.get("workers", cfg["workers"]) > 0)
    model = build_model(arm, cfg, data["package_root"]).to(device)
    lr = cfg["lr_scratch"] if arm["init"] == "random" else cfg["lr_finetune"]
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr)
    amp = device.type == "cuda" and cfg["amp"]
    scaler = torch.amp.GradScaler("cuda", enabled=amp)
    history, start_epoch, best, stale_best = [], 0, -1.0, None
    if (out / "last.pt").exists():  # resume after a Colab disconnect
        state = torch.load(out / "last.pt", map_location=device, weights_only=False)
        model.load_state_dict(state["model"]); optimizer.load_state_dict(state["optimizer"])
        history, start_epoch = state["history"], state["epoch"]
        best = max([h["val_score"] for h in history], default=-1.0)
    t0, reason = monotonic(), None
    for epoch in range(start_epoch, limits.get("max_epochs", cfg["max_epochs"])):
        dataset.set_epoch(epoch)
        model.train()
        losses, tr_iou = [], []
        for images, masks in loader:
            images, masks = images.to(device), masks.to(device)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device.type, enabled=amp):
                logits = model(images)
            loss = bce_dice(logits.float(), masks)
            scaler.scale(loss).backward(); scaler.step(optimizer); scaler.update()
            losses.append(float(loss.item()))
            tr_iou.extend(batch_metrics(logits.detach().float(), masks)["iou"])
        val = evaluate(model, val_items, cfg, device, batch)
        score = float(np.mean([val[d]["iou"] for d in val if val[d]["iou"] is not None]))
        row = {"epoch": epoch + 1, "loss": float(np.mean(losses)), "train_iou": float(np.mean(tr_iou)) if tr_iou else 0.0, "val_score": score,
               "val": val, "eligible": eligible(val, cfg), "elapsed_s": monotonic() - t0}
        history.append(row)
        torch.save({"model": model.state_dict(), "optimizer": optimizer.state_dict(), "epoch": epoch + 1, "history": history}, out / "last.pt")
        if score > best:
            best = score
            torch.save(model.state_dict(), out / "best_candidate.pt")
        if row["eligible"] and score >= max([h["val_score"] for h in history if h["eligible"]], default=-1):
            torch.save(model.state_dict(), out / "best_eligible.pt")
        (out / "history.json").write_text(json.dumps(history, indent=1), encoding="utf-8")
        if data.get("on_epoch"):
            data["on_epoch"](out)  # e.g. copy checkpoints and history to Google Drive after every epoch
        clock = campaign_clock() if campaign_clock else 0.0
        reason = decide_stop(history, {**cfg, "early_abort": limits.get("early_abort", cfg.get("early_abort")), "per_run_budget_s": limits.get("per_run_budget_s", cfg["per_run_budget_s"]),
                                       "max_epochs": limits.get("max_epochs", cfg["max_epochs"]),
                                       "min_epochs": min(cfg["min_epochs"], limits.get("max_epochs", cfg["max_epochs"]))},
                             monotonic() - t0, clock, cfg["campaign_budget_s"])
        if reason:
            break
    chosen = "best_eligible.pt" if (out / "best_eligible.pt").exists() else "best_candidate.pt"
    model.load_state_dict(torch.load(out / chosen, map_location=device, weights_only=True))
    result = {"arm": arm_name, "seed": seed, "arm_config": arm, "epochs": len(history), "stop_reason": reason or "completed",
              "selected_checkpoint": chosen, "selection": "0.5 public-val IoU + 0.5 synthetic-val IoU, internal split by source",
              "best_val_score": best, "elapsed_s": monotonic() - t0, "device": str(device), "amp": amp,
              "torch": torch.__version__, "size": cfg["size"], "lr": lr, "n_train_items": len(train_items), "n_internal_val_items": len(val_items),
              "history_tail": history[-1]}
    if data.get("items_val_report"):
        result["val_report"] = val_report(model, data["items_val_report"], device, cfg["size"])
    if export:
        result["onnx"] = export_and_check(out / chosen, out / f"{arm_name}-seed{seed}-{cfg['size']}.onnx", data["items_val_report"] or val_items, size=cfg["size"])
    (out / "result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def load_data(cfg, package_root):
    """Everything comes from the package: TRAIN rows (exclusions applied) + synthetic TRAIN + VAL report set."""
    root = Path(package_root)
    pub_train = public_items(root / "public" / "manifest-p213.json", root / "public", root / "public" / "exclusions-v2.json", ("TRAIN",))
    pub_val = public_items(root / "public" / "manifest-p213.json", root / "public", root / "public" / "exclusions-v2.json", ("VAL",))
    syn = synthetic_items(root / "synthetic")
    train, val = internal_split(pub_train + syn)
    return {"items_train": train, "items_val_internal": val, "items_val_report": pub_val, "package_root": root}
