import json
import hashlib

import cv2
import numpy as np
import torch

from scripts.v3_cv.train_data import train_scene
from scripts.v3_cv.training import InvoiceDataset, bce_dice
from scripts.v3_cv.unet import MobileSmallUNet
from scripts.v3_cv.synthetic import partition


def test_negative_shapes_and_masks():
    for scenario in ("negative_book", "negative_box", "negative_distractor"):
        image, mask, corners = train_scene("toy-source", scenario, 0)
        assert image.shape == (480, 640, 3)
        assert not mask.any()
        assert corners is None


def test_random_initialization_and_loss():
    torch.set_num_threads(2)
    model = MobileSmallUNet()
    assert model.encoder is not None
    logits = model(torch.zeros(2, 3, 64, 64))
    target = torch.zeros_like(logits)
    loss = bce_dice(logits, target)
    assert logits.shape == (2, 1, 64, 64)
    assert torch.isfinite(loss)


def test_notebook_is_valid_json():
    from pathlib import Path
    notebook = json.loads((Path(__file__).parent / "P27_Colab_UNet_MobileSmall.ipynb").read_text(encoding="utf-8"))
    assert notebook["nbformat"] == 4
    assert all(cell["execution_count"] is None for cell in notebook["cells"] if cell["cell_type"] == "code")


def test_geometric_augmentation_keeps_mask_aligned(tmp_path, monkeypatch):
    source = next(f"train-check-{index}" for index in range(100) if partition(f"train-check-{index}") == "TRAIN")
    mask = np.zeros((64, 64), np.uint8)
    mask[15:45, 20:50] = 255
    image = np.repeat(mask[:, :, None], 3, axis=2)
    image_file, mask_file = tmp_path / "image.png", tmp_path / "mask.png"
    cv2.imwrite(str(image_file), image)
    cv2.imwrite(str(mask_file), mask)
    manifest = [dict(source_id=source, split="TRAIN", image=image_file.name, mask=mask_file.name,
                     image_sha256=hashlib.sha256(image_file.read_bytes()).hexdigest(),
                     mask_sha256=hashlib.sha256(mask_file.read_bytes()).hexdigest())]
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr("random.random", lambda: 0)
    values = iter((10, 1, 0))
    monkeypatch.setattr("random.uniform", lambda *_: next(values))
    transformed_image, transformed_mask = InvoiceDataset(tmp_path, size=64, augment=True)[0]
    predicted = transformed_image[0] > .5
    intersection = (predicted & (transformed_mask[0] > 0)).sum().item()
    union = (predicted | (transformed_mask[0] > 0)).sum().item()
    assert intersection / union > .98
