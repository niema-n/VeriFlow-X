import numpy as np
import cv2

from scripts.v3_cv.p29_data import SCENARIOS, render, source_ids
from scripts.v3_cv.p29_hybrid import corners
from scripts.v3_cv.baseline import order_corners


def test_new_sources_and_masks_are_deterministic():
    train = set(source_ids("TRAIN", 104))
    dev = set(source_ids("DEV", 39))
    assert len(train) == 104 and len(dev) == 39 and not train & dev
    for scenario in SCENARIOS:
        first = render("p29-check", scenario, 0)
        second = render("p29-check", scenario, 0)
        assert np.array_equal(first[0], second[0])
        assert np.array_equal(first[1], second[1])
        assert first[0].shape == (480, 640, 3)
        assert first[1].shape == (480, 640)
        if scenario.startswith("negative"):
            assert first[2] is None and not first[1].any()
        else:
            assert first[2] is not None and first[1].any()


def test_hybrid_recovers_perspective_quadrilateral():
    image = np.zeros((480, 640, 3), np.uint8)
    mask = np.zeros((480, 640), np.uint8)
    truth = np.int32([[180, 80], [430, 30], [550, 405], [90, 420]])
    cv2.fillConvexPoly(mask, truth, 1)
    estimated, method = corners(image, mask)
    assert estimated is not None and method in {"mask_quadrilateral", "opencv_agreement"}
    assert np.linalg.norm(estimated - order_corners(truth.astype(np.float32)), axis=1).mean() < 5
