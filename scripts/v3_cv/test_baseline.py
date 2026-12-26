import cv2
import numpy as np
import pytest

from scripts.v3_cv.baseline import CaptureSelector, detect, rectify
from scripts.v3_cv.synthetic import generate, partition, scene
from scripts.v3_cv.video import Frame


def test_detect_and_rectify():
    image, truth, _ = scene("example", 0)
    found = detect(image)
    assert found is not None
    intersection = np.count_nonzero((found.mask > 0) & (truth > 0))
    union = np.count_nonzero((found.mask > 0) | (truth > 0))
    assert intersection / union > .9
    corrected = rectify(image, found.corners)
    assert corrected.shape[0] > 300 and corrected.shape[1] > 250


def test_tracker_deduplicates_and_selects_clear_frame():
    selector = CaptureSelector()
    for index in range(3):
        image, _, _ = scene("same", index)
        frame = Frame(index, index / 12, image, [100, 800, 300][index], 150, .9)
        selector.update(frame, detect(image))
    captures = selector.selections()
    assert len(captures) == 1
    assert captures[0].index == 1


def test_source_group_partition(tmp_path):
    source = next(f"doc-{i}" for i in range(100) if partition(f"doc-{i}") == "DEV")
    manifest = generate(tmp_path, [source], frames=2)
    assert manifest[0]["split"] == "DEV"
    assert len(manifest[0]["frames"]) == 2
    with pytest.raises(ValueError):
        generate(tmp_path / "invalid", [source], split="TRAIN")
