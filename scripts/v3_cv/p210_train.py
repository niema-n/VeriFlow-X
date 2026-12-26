"""Two bounded random-init campaigns on the merged TRAIN, selected without DEV."""

import hashlib
import json
from pathlib import Path
import random
from time import monotonic

import numpy as np
import torch
from torch.utils.data import DataLoader, Subset, WeightedRandomSampler

from scripts.v3_cv.training import InvoiceDataset, bce_dice
from scripts.v3_cv.unet import MobileSmallUNet


def split_indices(items):
    sources = sorted({row["source_id"] for row in items})
    validation_sources = set(sources[::5])
    train = [i for i, row in enumerate(items) if row["source_id"] not in validation_sources]
    validation = [i for i, row in enumerate(items) if row["source_id"] in validation_sources]
    return train, validation, sorted(validation_sources)


def weights(items, indices, config):
    rules = config["sampler_weights"]
    return torch.tensor([rules["low_light"] if items[i]["scenario"].startswith("low_light")
                         else rules["negative"] if items[i]["scenario"].startswith("negative")
                         else rules["other"] for i in indices], dtype=torch.double)


def campaign(train_root, output, config):
    train_root, output = Path(train_root), Path(output)
    if output.exists():
        raise FileExistsError(output)
    if config["seeds"] != [2610, 2611] or config["max_epochs_per_seed"] > 16 or config["gpu_budget_seconds"] > 5400:
        raise ValueError("Budget P2.10 différent du protocole")
    if not torch.cuda.is_available():
        raise RuntimeError("GPU CUDA requis")
    output.mkdir(parents=True)
    augmented = InvoiceDataset(train_root, size=config["train_size"], augment=True)
    plain = InvoiceDataset(train_root, size=config["train_size"])
    train_indices, validation_indices, validation_sources = split_indices(augmented.items)
    if len(augmented) != 1360 or len({row["source_id"] for row in augmented.items}) != 170:
        raise ValueError("TRAIN fusionné incomplet")
    weight_values = weights(augmented.items, train_indices, config)
    manifest_sha = hashlib.sha256((train_root / "manifest.json").read_bytes()).hexdigest()
    (output / "split.json").write_text(json.dumps(dict(train_frames=len(train_indices),
        validation_frames=len(validation_indices), validation_sources=validation_sources,
        train_manifest_sha256=manifest_sha, sampler_weights=config["sampler_weights"]), indent=2), encoding="utf-8")
    started = monotonic()
    summaries = []
    for seed in config["seeds"]:
        torch.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)
        np.random.seed(seed)
        random.seed(seed)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False
        seed_root = output / f"seed-{seed}"
        seed_root.mkdir()
        generator = torch.Generator().manual_seed(seed)
        sampler = WeightedRandomSampler(weight_values, num_samples=len(train_indices),
                                        replacement=True, generator=generator)
        train_loader = DataLoader(Subset(augmented, train_indices), batch_size=config["batch_size"], sampler=sampler)
        validation_loader = DataLoader(Subset(plain, validation_indices), batch_size=config["batch_size"])
        model = MobileSmallUNet().cuda()
        optimizer = torch.optim.AdamW(model.parameters(), lr=config["learning_rate"])
        history = []
        best_iou = -1.0
        eligible_iou = -1.0
        stale = 0
        for epoch in range(config["max_epochs_per_seed"]):
            if monotonic() - started >= config["gpu_budget_seconds"]:
                break
            model.train()
            losses = []
            for images, masks in train_loader:
                optimizer.zero_grad(set_to_none=True)
                logits = model(images.cuda())
                loss = bce_dice(logits, masks.cuda())
                loss.backward()
                optimizer.step()
                losses.append(float(loss.item()))
            model.eval()
            ious, dices, recalls, negatives = [], [], [], []
            with torch.inference_mode():
                for images, masks in validation_loader:
                    predicted = model(images.cuda()).sigmoid() > .5
                    expected = masks.cuda() > .5
                    intersection = (predicted & expected).sum((1, 2, 3)).float()
                    union = (predicted | expected).sum((1, 2, 3)).float()
                    truth_pixels = expected.sum((1, 2, 3)).float()
                    pred_pixels = predicted.sum((1, 2, 3)).float()
                    positive = truth_pixels > 0
                    ious.extend((intersection[positive] / union[positive].clamp_min(1)).cpu().tolist())
                    dices.extend((2 * intersection[positive] /
                                  (truth_pixels[positive] + pred_pixels[positive]).clamp_min(1)).cpu().tolist())
                    recalls.extend((intersection[positive] / truth_pixels[positive]).cpu().tolist())
                    negatives.extend((pred_pixels[~positive] > 0).float().cpu().tolist())
            row = dict(epoch=epoch + 1, loss=float(np.mean(losses)), validation_iou=float(np.mean(ious)),
                       validation_dice=float(np.mean(dices)), validation_recall=float(np.mean(recalls)),
                       validation_false_positive_rate=float(np.mean(negatives)),
                       elapsed_s=monotonic() - started)
            history.append(row)
            torch.save(dict(model=model.state_dict(), optimizer=optimizer.state_dict(), seed=seed,
                            epoch=epoch + 1), seed_root / "last.pt")
            eligible = (row["validation_recall"] >= config["checkpoint_min_recall"] and
                        row["validation_false_positive_rate"] <= config["checkpoint_max_false_positive_rate"])
            row["eligible"] = eligible
            if row["validation_iou"] > best_iou:
                best_iou, stale = row["validation_iou"], 0
                torch.save(model.state_dict(), seed_root / "best_candidate.pt")
            else:
                stale += 1
            if eligible and row["validation_iou"] > eligible_iou:
                eligible_iou = row["validation_iou"]
                torch.save(model.state_dict(), seed_root / "best_eligible.pt")
            (seed_root / "history.json").write_text(json.dumps(history, indent=2), encoding="utf-8")
            if epoch + 1 >= config["min_epochs_per_seed"] and stale >= config["patience"]:
                break
        summaries.append(dict(seed=seed, epochs=len(history), best_iou=best_iou,
                              eligible_iou=eligible_iou if eligible_iou >= 0 else None))
        if monotonic() - started >= config["gpu_budget_seconds"]:
            break
    if len(summaries) != len(config["seeds"]) or any(row["epochs"] < config["min_epochs_per_seed"] for row in summaries):
        raise RuntimeError("Budget GPU insuffisant pour les deux campagnes minimales")
    eligible = [row for row in summaries if row["eligible_iou"] is not None]
    selected = max(eligible, key=lambda row: row["eligible_iou"]) if eligible else max(summaries, key=lambda row: row["best_iou"])
    checkpoint = output / f"seed-{selected['seed']}" / ("best_eligible.pt" if eligible else "best_candidate.pt")
    decision = dict(summaries=summaries, selected_seed=selected["seed"],
                    train_gate_passed=bool(eligible), selected_checkpoint=str(checkpoint.relative_to(output)),
                    train_manifest_sha256=manifest_sha, elapsed_s=monotonic() - started)
    (output / "selection.json").write_text(json.dumps(decision, indent=2), encoding="utf-8")
    return checkpoint, decision
