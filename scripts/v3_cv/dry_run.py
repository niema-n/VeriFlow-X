"""One CPU optimization step on toy TRAIN examples, without a training campaign."""

import json
from pathlib import Path
import tempfile

import torch

from scripts.v3_cv.train_data import train_scene
from scripts.v3_cv.training import bce_dice
from scripts.v3_cv.unet import MobileSmallUNet


def run():
    torch.manual_seed(2607)
    torch.set_num_threads(2)
    inputs = []
    targets = []
    for source, scenario in (("toy-a", "reference"), ("toy-b", "negative_book")):
        image, mask, _ = train_scene(source, scenario, 0)
        import cv2
        image = cv2.resize(image, (64, 64), interpolation=cv2.INTER_AREA)
        mask = cv2.resize(mask, (64, 64), interpolation=cv2.INTER_NEAREST)
        inputs.append(torch.from_numpy(cv2.cvtColor(image, cv2.COLOR_BGR2RGB).copy()).permute(2, 0, 1).float() / 255)
        targets.append(torch.from_numpy(mask.copy()).unsqueeze(0).float())
    model = MobileSmallUNet()
    model.train()
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-4)
    logits = model(torch.stack(inputs))
    loss = bce_dice(logits, torch.stack(targets))
    optimizer.zero_grad(set_to_none=True)
    loss.backward()
    optimizer.step()
    return dict(batch=2, size=64, logits=list(logits.shape), loss=float(loss.item()),
                finite_gradients=all(parameter.grad is None or bool(torch.isfinite(parameter.grad).all())
                                     for parameter in model.parameters()))


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
