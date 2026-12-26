import json
import os
from pathlib import Path
import shutil
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from scripts.v3_cv.p210_compare import compare, reference


def inputs():
    names = ("P210_FIX_OLD_DEV", "P210_FIX_NEW_DEV", "P210_FIX_MASKS", "P210_FIX_P28")
    if any(not os.environ.get(name) for name in names):
        pytest.skip("Corpus P2.10 local requis")
    return [Path(os.environ[name]) for name in names]


def test_reference_masks_keep_frozen_raw_sha_and_reject_tampering(tmp_path):
    old, new, masks, _ = inputs()
    frame = SimpleNamespace(index=0, image=np.zeros((480, 640, 3), np.uint8))
    for root, directory in ((old, "dev_historical"), (new, "dev_new")):
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        item = manifest[0]
        name = f"{item['source_id']}-00.png"
        target = tmp_path / directory / "masks"
        target.mkdir(parents=True)
        shutil.copy2(masks / directory / "masks" / name, target / name)
        mask, corners = reference(target.parent, item, frame)
        assert mask.shape == (480, 640)
        assert (corners is None) == (item["frames"][0]["corners"] is None)
        altered = mask.copy()
        altered[0, 0] = 1 - altered[0, 0]
        cv2.imwrite(str(target / name), altered)
        with pytest.raises(ValueError, match="Masque DEV différent"):
            reference(target.parent, item, frame)


def test_paired_comparison_resumes_without_training(tmp_path):
    old, _, masks, checkpoint = inputs()
    manifest = json.loads((old / "manifest.json").read_text(encoding="utf-8"))
    selected = [next(row for row in manifest if row["scenario"] == "reference"),
                next(row for row in manifest if row["scenario"] == "negative_plain")]
    dev = tmp_path / "dev"
    (dev / "masks").mkdir(parents=True)
    (dev / "manifest.json").write_text(json.dumps(selected), encoding="utf-8")
    for item in selected:
        shutil.copy2(old / item["video"], dev / item["video"])
        for label in item["frames"]:
            name = f"{item['source_id']}-{label['index']:02}.png"
            shutil.copy2(masks / "dev_historical/masks" / name, dev / "masks" / name)
    report = compare(dev, "historical", checkpoint, checkpoint, tmp_path / "report.json")
    assert report["methods"]["opencv"]["frames"] == 16
    assert report["methods"]["unet_p28"]["iou"] == report["methods"]["unet_p210"]["iou"]
