import hashlib

import numpy as np
import pytest

from scripts.v3_cv.p25 import FRAMES_PER_VIDEO, SCENARIOS, make_corpus, render, source_ids
from scripts.v3_cv.synthetic import partition


def test_dev_groups_and_reproducible_labels():
    names = source_ids()
    assert len(names) == len(SCENARIOS) * 3 == len(set(names))
    assert all(partition(name) == "DEV" for name in names)
    first = render(names[0], "occlusion", 0)
    second = render(names[0], "occlusion", 0)
    assert all(np.array_equal(left, right) for left, right in zip(first, second))


def test_negative_scenes_have_empty_masks_and_distractor():
    plain, empty, corners = render("dev-example", "negative_plain", 0)
    distractor, second, other_corners = render("dev-example", "negative_distractor", 0)
    assert not empty.any() and not second.any()
    assert corners is None and other_corners is None
    assert not np.array_equal(plain, distractor)


def test_manifest_has_distinct_sources_and_mask_hashes(tmp_path):
    manifest = make_corpus(tmp_path / "dev")
    assert len(manifest) == len(SCENARIOS) * 3
    assert all(item["split"] == "DEV" and len(item["frames"]) == FRAMES_PER_VIDEO for item in manifest)
    for item in manifest:
        _, mask, _ = render(item["source_id"], item["scenario"], 0)
        assert hashlib.sha256(mask.tobytes()).hexdigest() == item["frames"][0]["mask_sha256"]
    with pytest.raises(FileExistsError):
        make_corpus(tmp_path / "dev")
