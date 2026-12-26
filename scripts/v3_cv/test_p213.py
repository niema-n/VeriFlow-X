"""Targeted P2.13 tests: split safety, geometry, augmentation alignment, stopping rules, sampler, CLI guard, package."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import cv2
import numpy as np

from scripts.v3_cv import p213_data as d
from scripts.v3_cv import p213_train as t

CFG = json.loads((Path(__file__).with_name("p213_config.json")).read_text(encoding="utf-8"))
PACKAGE = Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-P213" / "package"


def write_pair(root, name, positive=True, size=(96, 128)):
    image = np.full((*size, 3), 90, np.uint8)
    mask = np.zeros(size, np.uint8)
    if positive:
        mask[20:70, 30:100] = 255
        image[mask > 0] = 230
    cv2.imwrite(str(root / f"{name}.png"), image)
    cv2.imwrite(str(root / f"{name}_m.png"), mask)
    return d.sha(root / f"{name}.png"), d.sha(root / f"{name}_m.png")


class LoaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        rows = []
        for i, (split, positive) in enumerate([("TRAIN", True), ("TRAIN", False), ("VAL", True), ("DEV", True), ("TRAIN", True)]):
            ih, mh = write_pair(self.root, f"f{i}", positive)
            rows.append({"id": f"id{i}", "split": split, "positive": positive, "image": f"f{i}.png", "mask": f"f{i}_m.png",
                         "image_sha256": ih, "mask_sha256": mh, "source_id": f"s{i}", "provenance_group": f"g{i}",
                         "scenario_candidate": "negative_box", "background": "b"})
        (self.root / "m.json").write_text(json.dumps({"frames": rows}), encoding="utf-8")
        (self.root / "ex.json").write_text(json.dumps({"excluded": [{"id": "id4"}]}), encoding="utf-8")

    def test_train_only_and_exclusions(self):
        items = d.public_items(self.root / "m.json", self.root, self.root / "ex.json", ("TRAIN",))
        self.assertEqual([i["id"] for i in items], ["id0", "id1"])  # id4 excluded, VAL/DEV absent

    def test_dev_and_test_are_refused(self):
        for bad in (("DEV",), ("TRAIN", "DEV"), ("TEST",)):
            with self.assertRaises(PermissionError):
                d.public_items(self.root / "m.json", self.root, None, bad)

    def test_val_never_leaks_into_train_request(self):
        splits = {i["split"] for i in d.public_items(self.root / "m.json", self.root, None, ("TRAIN",))}
        self.assertEqual(splits, {"TRAIN"})

    def test_hash_mismatch_refused(self):
        (self.root / "f0.png").write_bytes((self.root / "f0.png").read_bytes() + b"x")
        with self.assertRaises(ValueError):
            d.public_items(self.root / "m.json", self.root, None, ("TRAIN",))

    def test_negative_gets_zero_mask(self):
        items = d.public_items(self.root / "m.json", self.root, self.root / "ex.json", ("TRAIN",))
        neg = next(i for i in items if not i["positive"])
        _, mask = d.P213Dataset([neg], "none", train=False)[0]
        self.assertEqual(float(mask.sum()), 0.0)


class GeometryTest(unittest.TestCase):
    def test_pad_top_left_matches_the_p212_deployment_preprocessing(self):
        from scripts.v3_cv.p212_preprocess_diagnostic import prepare
        image = np.random.default_rng(1).integers(0, 255, (270, 480, 3), dtype=np.uint8)
        tensor, region = prepare(image, "pad_top_left")
        padded, _, mine = d.pad_top_left(image)
        rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)[None].astype(np.float32) / 255
        self.assertTrue(np.array_equal(rgb, tensor))
        self.assertEqual(region, mine)

    def test_affine_keeps_mask_and_image_aligned_and_scales_the_page(self):
        for seed in range(8):
            rng = np.random.default_rng(seed)
            image = np.full((120, 160, 3), 70, np.uint8)
            mask = np.zeros((120, 160), np.uint8)
            mask[30:90, 40:120] = 255
            image[mask > 0] = 235
            scale = float(rng.uniform(.45, 1.7))
            out_img, out_mask = d.affine(image, mask, rng, float(rng.uniform(-12, 12)), scale, (0.0, 0.0))
            page = cv2.cvtColor(out_img, cv2.COLOR_BGR2GRAY) > 150
            self.assertGreater((page & (out_mask > 0)).sum() / max(page.sum(), 1), 0.9, f"seed {seed}")
            self.assertGreater((page & (out_mask > 0)).sum() / max((out_mask > 0).sum(), 1), 0.9, f"seed {seed}")
            self.assertAlmostEqual((out_mask > 0).sum() / (mask > 0).sum(), scale ** 2, delta=0.25 * scale ** 2)

    def test_background_blend_lowers_page_contrast_and_keeps_the_page(self):
        rng = np.random.default_rng(4)
        image = np.full((120, 160, 3), 70, np.uint8)
        mask = np.zeros((120, 160), np.uint8)
        mask[30:90, 40:120] = 255
        image[mask > 0] = 235
        out = d.blend_background(image, mask, rng)
        gap = lambda im: abs(float(im[mask > 0].mean()) - float(im[:20].mean()))
        self.assertLess(gap(out), 0.55 * gap(image))
        self.assertTrue(np.array_equal(out[45:75, 55:105], image[45:75, 55:105]))

    def test_occluders_do_not_change_the_mask_semantics(self):
        rng = np.random.default_rng(3)
        image = np.full((200, 300, 3), 200, np.uint8)
        mask = np.zeros((200, 300), np.uint8)
        mask[40:160, 60:240] = 255
        out = d.paste_occluders(image, mask, rng)
        self.assertFalse(np.array_equal(out, image))
        self.assertEqual(int((mask > 0).sum()), 120 * 180)

    def test_synthetic_extent_semantics_fills_occluded_part(self):
        mask = np.zeros((100, 100), np.uint8)
        mask[10:90, 10:90] = 255
        mask[40:60, 40:60] = 0  # occluder hole
        hull = d.synthetic_extent_mask(mask)
        self.assertEqual(int(hull[50, 50]), 255)


class TrainingLogicTest(unittest.TestCase):
    def history(self, scores, loss=0.5, train_iou=0.5):
        return [{"loss": loss, "val_score": s, "train_iou": train_iou} for s in scores]

    def test_patience_after_min_epochs(self):
        cfg = {**CFG, "per_run_budget_s": 900}
        self.assertIsNone(t.decide_stop(self.history([.5, .6, .7, .65, .64]), cfg, 10))
        self.assertEqual(t.decide_stop(self.history([.5, .6, .7, .65, .64, .63, .62]), cfg, 10), "patience")

    def test_non_finite_loss_stops_immediately(self):
        self.assertEqual(t.decide_stop(self.history([.5], loss=float("nan")), CFG, 1), "non_finite_loss")

    def test_budgets(self):
        self.assertEqual(t.decide_stop(self.history([.5]), CFG, 901), "run_budget")
        self.assertEqual(t.decide_stop(self.history([.5]), CFG, 1, 18001, CFG["campaign_budget_s"]), "campaign_budget")

    def test_max_epochs(self):
        self.assertEqual(t.decide_stop(self.history([i / 100 for i in range(16)]), CFG, 1), "max_epochs")

    def test_overfit_rule(self):
        h = self.history([.5, .6, .7, .69, .68, .67, .66], train_iou=.995)
        self.assertIn(t.decide_stop(h, CFG, 1), ("patience", "overfit_train_iou"))

    def test_sampler_gives_equal_mass_to_public_and_synthetic(self):
        items = ([{"domain": "public", "positive": True, "family": "positive"}] * 10 + [{"domain": "public", "positive": False, "family": "box"}] * 4 +
                 [{"domain": "synthetic", "positive": True, "family": "low_light_warm"}] * 30 + [{"domain": "synthetic", "positive": False, "family": "negative_box"}] * 9)
        w = t.sampling_weights(items, CFG["arms"]["T3"], CFG).numpy()
        pub = w[[i["domain"] == "public" for i in items]].sum()
        syn = w[[i["domain"] == "synthetic" for i in items]].sum()
        self.assertAlmostEqual(pub, syn)
        neg = w[10:14].sum() / pub
        self.assertAlmostEqual(neg, 4 * 3.0 / (10 + 4 * 3.0))  # negative weight 3.0 in T3


class GuardTest(unittest.TestCase):
    def test_real_campaign_refuses_without_authorisation(self):
        r = subprocess.run([sys.executable, "-m", "scripts.v3_cv.p213_run", "--package", ".", "--out", "x"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("P2.14 authorisation", r.stderr + r.stdout)

    def test_config_arms_match_the_strategy(self):
        self.assertEqual(set(CFG["arms"]), {"T1", "T2", "T3", "T4"})
        self.assertEqual(CFG["arms"]["T4"]["init"], "random")
        self.assertEqual(CFG["arms"]["T3"]["negative_weight"], 3.0)
        self.assertEqual(CFG["geometry"], "pad_top_left")
        self.assertLessEqual(CFG["campaign_budget_s"], 18000)


@unittest.skipUnless((PACKAGE / "SHA256.json").exists(), "package not built")
class PackageTest(unittest.TestCase):
    def test_no_dev_content_and_hashes_hold(self):
        manifest = json.loads((PACKAGE / "public/manifest-p213.json").read_text(encoding="utf-8"))
        self.assertEqual({r["split"] for r in manifest["frames"]}, {"TRAIN", "VAL"})
        self.assertFalse(any("background05" in str(p) for p in (PACKAGE / "public").rglob("*")))
        files = json.loads((PACKAGE / "SHA256.json").read_text(encoding="utf-8"))
        for name in list(files)[:: max(len(files) // 60, 1)]:
            self.assertEqual(d.sha(PACKAGE / name), files[name], name)

    def test_excluded_negatives_are_not_shipped(self):
        ids = {r["id"] for r in json.loads((PACKAGE / "public/manifest-p213.json").read_text(encoding="utf-8"))["frames"]}
        self.assertNotIn("openimages_55d391da105421e9", ids)
        self.assertNotIn("openimages_ba965d3fd74e1e61", ids)


if __name__ == "__main__":
    unittest.main()
