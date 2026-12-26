"""Gate logic tests on synthetic evidence only."""

import json
from pathlib import Path
import tempfile
import unittest

from scripts.v3_cv import p212_public_gate as gate

PROTOCOL = json.loads((gate.META / "alt-protocol-v1.json").read_text(encoding="utf-8"))


def write(directory, name, data):
    (directory / name).write_text(json.dumps(data), encoding="utf-8")


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def decision(self):
        return gate.evaluate(self.dir, PROTOCOL)

    def test_no_evidence_is_pending_never_go(self):
        report = self.decision()
        self.assertEqual(report["decision"], "PENDING")
        self.assertIn("C1_dev_val_review", report["pending"])

    def test_bad_archive_is_no_go(self):
        write(self.dir, "download-evidence.json", {"verified_bytes": 5, "md5_measured": "x"})
        report = self.decision()
        self.assertEqual(report["decision"], "NO-GO")
        self.assertIn("A1_archive", report["failed"])

    def test_parity_failure_is_no_go(self):
        write(self.dir, "parity-v2.json", {"parity_pass": False, "models": {"m": {"max_abs_logit_diff": 0.5}}})
        self.assertIn("D1_parity", self.decision()["failed"])

    def test_dev_scored_before_freeze_is_no_go(self):
        write(self.dir, "baseline-val-v2.json", {"headroom_confirmed": True, "persists_under_best_preprocessing": True,
                                                  "dev_scored": True})
        self.assertIn("E3_dev_untouched", self.decision()["failed"])

    def test_go_requires_every_check(self):
        write(self.dir, "geometry-decision.json", {"frozen": True})
        report = self.decision()
        self.assertNotEqual(report["decision"], "GO")


if __name__ == "__main__":
    unittest.main()
