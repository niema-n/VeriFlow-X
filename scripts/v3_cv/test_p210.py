import json
import os
from pathlib import Path
import shutil

from scripts.v3_cv.p210_compare import compare
from scripts.v3_cv.p210_train import split_indices, weights


def test_source_split_and_weighting():
    items = [dict(source_id=f"source-{source:02}", scenario=scenario)
             for source, scenario in enumerate(("reference", "low_light_noise", "negative_screen",
                                                "reference", "negative_book") * 4) for _ in range(2)]
    train, validation, sources = split_indices(items)
    assert set(items[i]["source_id"] for i in train).isdisjoint(sources)
    assert set(items[i]["source_id"] for i in validation) == set(sources)
    weight = weights(items, train, dict(sampler_weights=dict(low_light=2., negative=1.5, other=1.)))
    assert set(weight.tolist()) == {1., 1.5, 2.}


def test_paired_comparison_on_historical_subset(tmp_path):
    dev = os.environ.get("P210_SMOKE_DEV")
    checkpoint = os.environ.get("P210_SMOKE_CKPT")
    masks = os.environ.get("P210_FIX_MASKS")
    if not dev or not checkpoint or not masks:
        return
    source = Path(dev)
    copied = tmp_path / "dev"
    (copied / "masks").mkdir(parents=True)
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    (copied / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for item in manifest:
        shutil.copy2(source / item["video"], copied / item["video"])
        for label in item["frames"]:
            name = f"{item['source_id']}-{label['index']:02}.png"
            shutil.copy2(Path(masks) / "dev_historical/masks" / name, copied / "masks" / name)
    report = compare(copied, "historical", Path(checkpoint), Path(checkpoint),
                     tmp_path / "comparison.json")
    assert report["methods"]["opencv"]["frames"] == 16
    assert report["methods"]["unet_p28"]["iou"] == report["methods"]["unet_p210"]["iou"]
    assert report["methods"]["hybrid_p210"]["frames"] == 16
    assert json.loads((tmp_path / "comparison.json").read_text())["corpus"] == "historical"
