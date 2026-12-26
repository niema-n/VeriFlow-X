"""TRAIN-only dataset, synchronized augmentation, loss and checkpointed trainer."""

import argparse
import hashlib
import json
from pathlib import Path
import random
from time import monotonic

import cv2
import numpy as np
import torch
import torchvision
from torch import nn
from torch.utils.data import DataLoader, Dataset

from scripts.v3_cv.synthetic import partition
from scripts.v3_cv.unet import MobileSmallUNet


class InvoiceDataset(Dataset):
    def __init__(self, root, *, size=256, augment=False):
        self.root = Path(root)
        self.items = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        self.size = size
        self.augment = augment
        if not self.items or any(item["split"] != "TRAIN" or partition(item["source_id"]) != "TRAIN"
                                 for item in self.items):
            raise ValueError("Seul un manifeste TRAIN est accepté")
        for item in self.items:
            for field in ("image", "mask"):
                path = self.root / item[field]
                if path.name != item[field] or hashlib.sha256(path.read_bytes()).hexdigest() != item[field + "_sha256"]:
                    raise ValueError("Empreinte de donnée invalide")

    def __len__(self):
        return len(self.items)

    def __getitem__(self, index):
        item = self.items[index]
        image = cv2.imread(str(self.root / item["image"]), cv2.IMREAD_COLOR)
        mask = cv2.imread(str(self.root / item["mask"]), cv2.IMREAD_GRAYSCALE)
        if image is None or mask is None or image.shape[:2] != mask.shape:
            raise ValueError("Paire image/masque invalide")
        image = cv2.resize(image, (self.size, self.size), interpolation=cv2.INTER_AREA)
        mask = cv2.resize(mask, (self.size, self.size), interpolation=cv2.INTER_NEAREST)
        if self.augment:
            if random.random() < .5:
                image, mask = cv2.flip(image, 1), cv2.flip(mask, 1)
            angle = random.uniform(-12, 12)
            matrix = cv2.getRotationMatrix2D((self.size / 2, self.size / 2), angle, 1)
            image = cv2.warpAffine(image, matrix, (self.size, self.size), flags=cv2.INTER_LINEAR)
            mask = cv2.warpAffine(mask, matrix, (self.size, self.size), flags=cv2.INTER_NEAREST)
            image = np.clip(image.astype(np.float32) * random.uniform(.8, 1.2)
                            + random.uniform(-15, 15), 0, 255).astype(np.uint8)
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        return (torch.from_numpy(rgb.copy()).permute(2, 0, 1).float() / 255,
                torch.from_numpy((mask > 127).copy()).unsqueeze(0).float())


def bce_dice(logits, targets):
    bce = nn.functional.binary_cross_entropy_with_logits(logits, targets)
    probabilities = logits.sigmoid()
    intersection = (probabilities * targets).sum((2, 3))
    dice = (2 * intersection + 1) / (probabilities.sum((2, 3)) + targets.sum((2, 3)) + 1)
    return bce + (1 - dice).mean()


def train(root, output, *, epochs=40, batch_size=8, size=256, patience=6, seed=2607,
          max_seconds=None, require_gpu=False, learning_rate=3e-4, min_epochs=1):
    torch.manual_seed(seed)
    np.random.seed(seed)
    random.seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if require_gpu and device.type != "cuda":
        raise RuntimeError("GPU CUDA requis pour le pilote Colab")
    dataset = InvoiceDataset(root, size=size, augment=True)
    # Holdout is by source, never by adjacent frame.
    sources = sorted({item["source_id"] for item in dataset.items})
    train_sources = set(sources[::5])
    train_indices = [i for i, item in enumerate(dataset.items) if item["source_id"] not in train_sources]
    validation_indices = [i for i, item in enumerate(dataset.items) if item["source_id"] in train_sources]
    plain = InvoiceDataset(root, size=size)
    train_loader = DataLoader(torch.utils.data.Subset(dataset, train_indices), batch_size=batch_size, shuffle=True)
    validation_loader = DataLoader(torch.utils.data.Subset(plain, validation_indices), batch_size=batch_size)
    model = MobileSmallUNet().to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    run_info = dict(seed=seed, epochs=epochs, min_epochs=min_epochs,
                    batch_size=batch_size, size=size, patience=patience,
                    learning_rate=learning_rate,
                    max_seconds=max_seconds, device=str(device),
                    torch=torch.__version__, torchvision=torchvision.__version__,
                    train_manifest_sha256=hashlib.sha256((Path(root) / "manifest.json").read_bytes()).hexdigest(),
                    validation_sources=sorted(train_sources))
    (output / "run.json").write_text(json.dumps(run_info, indent=2), encoding="utf-8")
    best = -1.0
    stale = 0
    history = []
    started = monotonic()
    for epoch in range(epochs):
        if max_seconds is not None and monotonic() - started >= max_seconds:
            break
        model.train()
        losses = []
        for images, masks in train_loader:
            optimizer.zero_grad(set_to_none=True)
            logits = model(images.to(device))
            loss = bce_dice(logits, masks.to(device))
            loss.backward()
            optimizer.step()
            losses.append(loss.item())
        model.eval()
        ious = []
        dices = []
        recalls = []
        negatives = []
        with torch.inference_mode():
            for images, masks in validation_loader:
                predicted = model(images.to(device)).sigmoid() > .5
                masks = masks.to(device) > .5
                intersection = (predicted & masks).sum((1, 2, 3)).float()
                union = (predicted | masks).sum((1, 2, 3)).float()
                expected = masks.sum((1, 2, 3)).float()
                found = predicted.sum((1, 2, 3)).float()
                positive = expected > 0
                ious.extend((intersection[positive] / union[positive].clamp_min(1)).cpu().tolist())
                dices.extend((2 * intersection[positive] / (found[positive] + expected[positive])
                              .clamp_min(1)).cpu().tolist())
                recalls.extend((intersection[positive] / expected[positive]).cpu().tolist())
                negatives.extend((found[~positive] > 0).float().cpu().tolist())
        score = float(np.mean(ious))
        history.append(dict(epoch=epoch + 1, loss=float(np.mean(losses)), validation_iou=score,
                            validation_dice=float(np.mean(dices)), validation_recall=float(np.mean(recalls)),
                            validation_false_positive_rate=float(np.mean(negatives)),
                            elapsed_s=monotonic() - started))
        (output / "history.json").write_text(json.dumps(history, indent=2), encoding="utf-8")
        torch.save(dict(model=model.state_dict(), optimizer=optimizer.state_dict(), epoch=epoch + 1,
                        seed=seed, validation_iou=score), output / "last.pt")
        if score > best:
            best, stale = score, 0
            torch.save(model.state_dict(), output / "best.pt")
        else:
            stale += 1
            if stale >= patience and epoch + 1 >= min_epochs:
                break
    return history


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("train_root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--size", type=int, default=256)
    args = parser.parse_args()
    print(json.dumps(train(args.train_root, args.output, epochs=args.epochs,
                           batch_size=args.batch_size, size=args.size), indent=2))
