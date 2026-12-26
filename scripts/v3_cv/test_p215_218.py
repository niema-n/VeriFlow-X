"""Tests for the P2.15-P2.18 batch: folds and separation, distractors, protocol freeze, integration gate, notebook."""

import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from scripts.v3_cv import p215_data as d
from scripts.v3_cv import p217_qualify as q
from scripts.v3_cv import p218_integration_gate as g

META = d.__file__ and Path(__file__).resolve().parents[2] / "data" / "p212_public_proxy_v2"


def items():
    out = []
    for split, docs in (("TRAIN", ["a", "b", "c"]), ("VAL", ["x", "y"])):
        for doc in docs:
            for bg in d.BACKGROUNDS:
                out.append({"id": f"{doc}{bg}", "split": split, "positive": True, "document": doc, "background": bg})
    out += [{"id": "n1", "split": "TRAIN", "positive": False, "document": None, "background": None},
            {"id": "n2", "split": "VAL", "positive": False, "document": None, "background": None}]
    return out


class FoldTest(unittest.TestCase):
    def test_lobo_separates_documents_and_background(self):
        for held in d.BACKGROUNDS:
            train, report = d.fold_items(items(), held)
            tp, rp = [i for i in train if i["positive"]], [i for i in report if i["positive"]]
            self.assertFalse({i["document"] for i in tp} & {i["document"] for i in rp})
            self.assertTrue(all(i["background"] != held for i in tp))
            self.assertTrue(all(i["background"] == held for i in rp))
            self.assertEqual(len(tp), 3 * 4)
            self.assertEqual(len(rp), 2)
            self.assertTrue(any(not i["positive"] for i in train) and any(not i["positive"] for i in report))

    def test_final_split_uses_all_backgrounds_and_never_mixes_documents(self):
        train, report = d.fold_items(items(), None)
        self.assertEqual({i["background"] for i in train if i["positive"]}, set(d.BACKGROUNDS))
        self.assertFalse({i["document"] for i in train if i["positive"]} & {i["document"] for i in report if i["positive"]})

    def test_no_dev_or_qual_split_in_the_p215_manifest(self):
        m = json.loads((META / "manifest-p215.json").read_text(encoding="utf-8"))["frames"]
        self.assertEqual({r["split"] for r in m}, {"TRAIN", "VAL"})
        docs = {s: {r["document"] for r in m if r["positive"] and r["split"] == s} for s in ("TRAIN", "VAL")}
        qual = {r["document"] for r in json.loads((META / "manifest-qual.json").read_text(encoding="utf-8"))["frames"]}
        self.assertEqual((len(docs["TRAIN"]), len(docs["VAL"]), len(qual)), (18, 6, 6))
        self.assertFalse(docs["TRAIN"] & docs["VAL"] or docs["TRAIN"] & qual or docs["VAL"] & qual)

    def test_qual_manifest_has_no_background05_and_is_sealed(self):
        m = json.loads((META / "manifest-qual.json").read_text(encoding="utf-8"))
        self.assertTrue(m["status"].startswith("SEALED"))
        self.assertNotIn("background05", {r["background"] for r in m["frames"]})
        self.assertFalse((META / "qual-scoring-ledger.json").exists())


class DistractorTest(unittest.TestCase):
    def test_distractors_never_cover_the_page_and_mask_is_untouched(self):
        rng = np.random.default_rng(1)
        image = np.full((300, 400, 3), 120, np.uint8)
        mask = np.zeros((300, 400), np.uint8)
        mask[100:220, 150:280] = 255
        obj = np.dstack([np.full((60, 90, 3), 10, np.uint8), np.full((60, 90), 255, np.uint8)])
        for seed in range(10):
            out = d.paste_distractors(image, mask, [obj], np.random.default_rng(seed))
            self.assertTrue(np.array_equal(out[100:220, 150:280], image[100:220, 150:280]), seed)
        self.assertEqual(int((mask > 0).sum()), 120 * 130)

    def test_empty_bank_is_a_noop(self):
        im = np.zeros((10, 10, 3), np.uint8)
        self.assertTrue(np.array_equal(d.paste_distractors(im, im[..., 0], [], np.random.default_rng(0)), im))


class ProtocolTest(unittest.TestCase):
    def test_thresholds_in_the_protocol_are_the_historical_ones(self):
        t = json.loads((META / "p217-protocol.json").read_text(encoding="utf-8"))["thresholds_unchanged"]
        self.assertEqual((t["iou"], t["dice"], t["recall"], t["contour_3px"], t["false_positive_rate"], t["latency_median_s"], t["latency_p95_s"]),
                         (0.85, 0.92, 0.95, 0.90, 0.02, 0.150, 0.300))

    def test_clopper_pearson_and_the_2pct_demonstration_size(self):
        _, ub = q.clopper_pearson(0, 150)
        self.assertLessEqual(ub, 0.02)
        _, ub = q.clopper_pearson(0, 7)
        self.assertGreater(ub, 0.3)

    def test_freeze_refuses_when_qual_was_scored_and_run_needs_freeze(self):
        with self.assertRaises(RuntimeError):
            q.run(False) if not q.FREEZE.exists() else self.skipTest("freeze exists")

    def test_decision_rule(self):
        proto = json.loads((META / "p217-protocol.json").read_text(encoding="utf-8"))
        good = {"QUAL": {"candidate": {"mean": {"iou": .9, "dice": .95, "recall": .97, "contour": .6}, "by_background": {"b": {"iou": .8}}}},
                "latency": {"median_of_medians_s": .1, "max_p95_s": .2}, "peak_rss_bytes": 10**9, "robustness": {"frames_without_error": 1.0, "stress": {"x": {"ok": True}}},
                "false_positives": {"k": 0, "n": 6, "one_sided_upper_95": .39}}
        self.assertEqual(q.decide(good, proto)["decision"], "GO_AVEC_RESERVES_EXPERIMENTAL_SHADOW_ONLY")
        bad = json.loads(json.dumps(good)); bad["QUAL"]["candidate"]["mean"]["iou"] = .2
        self.assertEqual(q.decide(bad, proto)["decision"], "NO-GO")
        self.assertEqual(q.decide({"VAL": {}}, proto)["decision"], "SMOKE")


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.m = Path(self.tmp.name)

    def write(self, name, data):
        (self.m / name).write_text(json.dumps(data), encoding="utf-8")

    def test_default_is_opencv_with_manual_confirmation(self):
        self.assertEqual(g.gate(self.m)["mode"], "opencv_manual_confirmation")

    def test_no_go_keeps_opencv_even_with_an_authorisation(self):
        self.write("p217-qualification.json", {"decision": {"decision": "NO-GO"}})
        self.write("p217-freeze.json", {"candidate_onnx_sha256": "h"})
        self.write("p218-authorisation.json", {"candidate_onnx_sha256": "h", "authorised_by": "user", "mode": "candidate_shadow"})
        self.assertEqual(g.gate(self.m)["mode"], "opencv_manual_confirmation")

    def test_shadow_needs_go_and_a_human_authorisation_naming_the_hash(self):
        self.write("p217-qualification.json", {"decision": {"decision": "GO_AVEC_RESERVES_EXPERIMENTAL_SHADOW_ONLY"}})
        self.write("p217-freeze.json", {"candidate_onnx_sha256": "h"})
        self.assertEqual(g.gate(self.m)["mode"], "opencv_manual_confirmation")
        self.write("p218-authorisation.json", {"candidate_onnx_sha256": "h", "authorised_by": "ai", "mode": "candidate_shadow"})
        self.assertEqual(g.gate(self.m)["mode"], "opencv_manual_confirmation")
        self.write("p218-authorisation.json", {"candidate_onnx_sha256": "h", "authorised_by": "the user", "mode": "candidate_shadow"})
        r = g.gate(self.m)
        self.assertEqual((r["mode"], r["visible_to_user"]), ("candidate_shadow", False))

    def test_primary_mode_needs_the_real_invoice_pilot(self):
        self.write("p217-qualification.json", {"decision": {"decision": "GO_AVEC_RESERVES_EXPERIMENTAL_SHADOW_ONLY"}})
        self.write("p217-freeze.json", {"candidate_onnx_sha256": "h"})
        self.write("p218-authorisation.json", {"candidate_onnx_sha256": "h", "authorised_by": "user", "mode": "candidate_primary"})
        self.assertEqual(g.gate(self.m)["mode"], "opencv_manual_confirmation")

    def test_smoke_never_unlocks_integration(self):
        self.write("p217-qualification.json", {"smoke": True, "decision": {"decision": "SMOKE"}})
        self.write("p217-freeze.json", {"candidate_onnx_sha256": "h"})
        self.assertEqual(g.gate(self.m)["mode"], "opencv_manual_confirmation")


if __name__ == "__main__":
    unittest.main()


class LocalRunTest(unittest.TestCase):
    def test_real_runs_are_refused_without_gpu_or_explicit_cpu_flag(self):
        import subprocess, sys
        r = subprocess.run([sys.executable, "-m", "scripts.v3_cv.p215_run", "--package", ".", "--out", "x", "--lobo", "--device", "cuda"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("authorisation", r.stderr + r.stdout)  # refused before anything is read

    def test_false_positive_rule_is_the_p25_area_rule(self):
        import torch
        from scripts.v3_cv.p213_train import batch_metrics
        logits = torch.full((2, 1, 100, 100), -5.0)
        logits[0, 0, :5, :5] = 5.0        # 0.25% of the frame: not a detection
        logits[1, 0, :40, :40] = 5.0      # 16%: a detection
        m = batch_metrics(logits, torch.zeros(2, 1, 100, 100))
        self.assertEqual(m["fp_p25"], [0.0, 1.0])
        self.assertEqual(m["fp"], [1.0, 1.0])


class ProgressiveTest(unittest.TestCase):
    """The stage logic with the heavy parts replaced by canned results."""

    def setUp(self):
        from scripts.v3_cv import p215_progressive as p
        self.p = p
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        self.cfg = json.loads((Path(p.__file__).with_name("p215_config.json")).read_text(encoding="utf-8"))
        self.calls = []
        p.make_data = lambda cfg, pkg, held: {"held": held}
        self.table = {}

    def fake(self, iou_by_key, elapsed=600):
        def run_arm(cfg, arm, seed, folder, data, device, limits=None, campaign_clock=None, export=True):
            held = data["held"]
            self.calls.append((held, arm, seed, limits["max_epochs"]))
            d = Path(folder) / f"{arm}-seed{seed}"
            d.mkdir(parents=True, exist_ok=True)
            r = {"epochs": limits["max_epochs"], "stop_reason": "max_epochs", "elapsed_s": elapsed, "size": 512,
                 "val_report": {"iou": {"mean": iou_by_key(held, arm)}, "recall": {"mean": .9}, "negative_false_positives": {"positives": 0}}}
            (d / "result.json").write_text(json.dumps(r), encoding="utf-8")
            return r
        self.p.run_arm = run_arm

    def test_stage1_stops_the_campaign_when_not_promising(self):
        self.fake(lambda held, arm: 0.30)
        res = self.p.progressive(self.cfg, ".", self.out, None)
        self.assertIn("not promising", res["final_state"])
        self.assertEqual(len(self.calls), 2)  # only the two bg05 runs

    def test_full_plan_keeps_five_folds_and_picks_the_family(self):
        self.fake(lambda held, arm: 0.70 if arm == "A2" else 0.60, elapsed=300)
        res = self.p.progressive(self.cfg, ".", self.out, None)
        self.assertEqual(res["stages"]["stage1"]["family"], "A2")
        self.assertEqual({c[0] for c in self.calls if c[0]}, set(self.cfg["lobo"]["folds"]))
        self.assertEqual(len(res["stages"]["stage2"]["runs"]), 5)
        self.assertEqual([c for c in self.calls if c[0] is None][:3], [(None, "A2", 2615, 10), (None, "A2", 2616, 10), (None, "A3", 2615, 6)])
        self.assertEqual(res["final_state"], "completed")

    def test_worst_fold_below_gate_stops_before_the_final_runs(self):
        self.fake(lambda held, arm: 0.30 if held == "background01" else 0.70)
        res = self.p.progressive(self.cfg, ".", self.out, None)
        self.assertIn("stage2", res["final_state"])
        self.assertFalse([c for c in self.calls if c[0] is None])

    def test_total_budget_is_a_hard_cap_and_finished_runs_are_cached_for_resume(self):
        self.fake(lambda held, arm: 0.70, elapsed=4000)
        with self.assertRaises(TimeoutError):
            self.p.progressive(self.cfg, ".", self.out, None, budget_s=9000)
        self.assertLessEqual(self.p.used_seconds(self.out), 12000)
        self.assertTrue((self.out / "lobo-background05").exists())

    def test_early_abort_rule(self):
        from scripts.v3_cv.p213_train import decide_stop
        cfg = {**self.cfg, "max_epochs": 10, "per_run_budget_s": 900}
        h = [{"loss": .5, "val_score": s, "train_iou": .5} for s in (0.0, 0.1, 0.2)]
        self.assertEqual(decide_stop(h, cfg, 1), "early_abort_not_promising")
        h = [{"loss": .5, "val_score": s, "train_iou": .5} for s in (0.6, 0.8, 0.9)]
        self.assertIsNone(decide_stop(h, cfg, 1))
