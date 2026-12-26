"""P2.14 tests executed against the real evidence files (read-only)."""

import csv
import datetime
import hashlib
import json
from pathlib import Path
import unittest

from scripts.v3_cv import p214_qualify as q

META = q.META
needs = unittest.skipUnless((META / "p214-dev-evaluation.json").exists() and q.CAMPAIGN.exists(), "P2.14 evidence not present")


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


@needs
class QualificationTest(unittest.TestCase):
    def test_extracted_archive_matches_its_sha256_manifest(self):
        listed = json.loads((q.CAMPAIGN / "SHA256.json").read_text(encoding="utf-8"))
        self.assertEqual(len(listed), 41)
        self.assertTrue(all(sha(q.CAMPAIGN / n) == h for n, h in listed.items()))

    def test_eight_runs_with_self_contained_onnx(self):
        ver = json.loads((META / "p214-verification.json").read_text(encoding="utf-8"))
        self.assertEqual(len(ver["runs"]), 8)
        self.assertTrue(all(r["files_hash_ok"] and not r["onnx_external_data"] and r["onnx_input_shape"][1:] == [3, 512, 512] and r["epochs"] == 8 for r in ver["runs"]))
        self.assertTrue(ver["config_matches_package_with_two_declared_changes"])

    def test_thresholds_are_the_frozen_ones(self):
        t = q.THRESHOLDS
        self.assertEqual((t["iou"], t["dice"], t["recall"], t["contour"], t["fp_rate"], t["latency_median_s"], t["latency_p95_s"]),
                         (0.85, 0.92, 0.95, 0.90, 0.02, 0.150, 0.300))

    def test_selection_follows_the_preregistered_rule_and_is_reproducible(self):
        sel = json.loads((META / "p214-selection.json").read_text(encoding="utf-8"))
        self.assertEqual(sel["rule_sha256"], sha(META / "p214-selection-rule.json"))
        val = json.loads((META / "p214-val-evaluation.json").read_text(encoding="utf-8"))
        worst = {a: min(val["runs"][f"{a}-{s}"]["aggregate"]["mean"]["iou"] for s in q.SEEDS) for a in sel["qualifying_arms"]}
        self.assertEqual(sel["chosen_arm"], max(worst, key=worst.get))
        self.assertNotIn("T4", sel["qualifying_arms"])

    def test_freeze_precedes_the_dev_event_and_matches_the_files(self):
        freeze = json.loads((META / "p214-candidate-freeze.json").read_text(encoding="utf-8"))
        d = q.CAMPAIGN / freeze["candidate"]
        self.assertEqual(sha(d / "best_candidate.pt"), freeze["checkpoint_sha256"])
        self.assertEqual(sha(d / freeze["onnx"]), freeze["onnx_sha256"])
        ledger = json.loads((META / "dev-scoring-ledger.json").read_text(encoding="utf-8"))
        self.assertEqual(len(ledger["scoring_events"]), 1)
        event = ledger["scoring_events"][0]
        self.assertEqual(event["candidate_freeze_sha256"], sha(META / "p214-candidate-freeze.json"))
        t = lambda s: datetime.datetime.fromisoformat(s)
        self.assertLess(t(freeze["frozen_at"]), t(event["date"]))

    def test_dev_evaluation_only_touches_dev_rows_and_onnx_equals_torch(self):
        dev = json.loads((META / "p214-dev-evaluation.json").read_text(encoding="utf-8"))["public_dev"]
        for name, block in dev.items():
            self.assertTrue(all(r["split"] == "DEV" for r in block["rows"]), name)
            self.assertEqual(len(block["rows"]), 37)
        a, b = dev["candidate_onnx"]["aggregate"]["mean"]["iou"], dev["candidate_torch_pad"]["aggregate"]["mean"]["iou"]
        self.assertAlmostEqual(a, b, places=4)

    def test_dev_excluded_negatives_are_not_scored_as_dev_but_exclusions_hold(self):
        ids = {r["id"] for r in json.loads((META / "p214-val-evaluation.json").read_text(encoding="utf-8"))["references"]["p28"]["rows"]}
        self.assertNotIn("openimages_ba965d3fd74e1e61", ids)  # excluded VAL negative

    def test_performance_parity_within_tolerance(self):
        perf = json.loads((META / "p214-performance.json").read_text(encoding="utf-8"))
        self.assertTrue(perf["parity_pass"])
        self.assertLessEqual(perf["onnx_vs_torch_max_abs_logit_diff_dev_val_images"], 1e-3)

    def test_comparison_csv_covers_all_partitions(self):
        rows = list(csv.DictReader((META / "p214-comparison.csv").open(encoding="utf-8")))
        self.assertEqual({r["partition"] for r in rows}, {"VAL", "DEV_public", "DEV_synthetic_historical", "DEV_synthetic_new"})

    def test_no_script_touches_the_sealed_test(self):
        for name in ("p214_qualify.py", "p214_report.py"):
            text = (Path(__file__).with_name(name)).read_text(encoding="utf-8").lower()
            self.assertNotIn('"test"', text)
            self.assertNotIn("split == \"test\"", text)


if __name__ == "__main__":
    unittest.main()
