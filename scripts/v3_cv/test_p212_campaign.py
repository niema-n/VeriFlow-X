import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from scripts.v3_cv import p212_webcam_campaign as c


def fake_session(root, session, positive, document, n, scenario="plat"):
    folder = Path(root) / session
    folder.mkdir(parents=True)
    saved = []
    for i in range(n):
        img = np.full((1100, 780, 3), 255, np.uint8)  # ratio 1.41 ≈ A4
        name = f"{session}{i:02d}aaaaaa"
        cv2.imwrite(str(folder / f"{name}.png"), img)
        (folder / f"{name}.json").write_text(json.dumps({"id": name, "image": f"{name}.png", "manual": False, "estimated_dpi": 130.0, "perspective_corrected": True,
                                                         "sharpness": 100.0, "brightness": 150.0}), encoding="utf-8")
        saved.append(f"{name}.png")
    (folder / "run.json").write_text(json.dumps({"session": session, "scenario": scenario, "document": document, "positive": positive, "camera": 0, "saved": saved,
                                                 "rejections": {}, "decoded_frames": 10, "negotiated_resolution": {"match": True}}), encoding="utf-8")


class CampaignTests(unittest.TestCase):
    def test_protocol_has_positives_negatives_and_manual_and_known_documents(self):
        rows = c.protocol_rows()
        self.assertGreaterEqual(sum(r["positive"] for r in rows), 8)
        self.assertGreaterEqual(sum(not r["positive"] for r in rows), 4)
        self.assertTrue(any(r["manual_only"] for r in rows))
        self.assertTrue({r["document"] for r in rows if r["positive"]} <= set(c.DOCS))
        self.assertEqual(len({r["session"] for r in rows}), len(rows))
        self.assertTrue(any("distracteurs" in r["scenario"] for r in rows))

    def test_field_verdicts_separate_abstention_from_wrong_values(self):
        self.assertEqual(c.same("total", None, 45.6), "abstained")
        self.assertEqual(c.same("total", 45.6, 45.6), "correct")
        self.assertEqual(c.same("total", 48.0, 45.6), "wrong")
        self.assertEqual(c.same("invoice_number", "f2026p0001", "F2026P0001"), "correct")
        self.assertEqual(c.same("invoice_number", "F2026P0009", "F2026P0001"), "wrong")

    def test_analysis_counts_false_captures_wrong_values_and_never_approves(self):
        truth = {"facture-nominale": {f: ("x" if f not in ("subtotal", "tax", "total") else 1.0) for f in c.FIELDS}}

        def extractor(path):  # deterministic stand-in for OCR: one right field, one wrong, the rest withheld
            return {"invoice_number": "x", "total": 2.0}, "pending"
        with tempfile.TemporaryDirectory() as tmp:
            fake_session(tmp, "S01", True, "facture-nominale", 2)
            fake_session(tmp, "S09", False, None, 1)
            fake_session(tmp, "S10", False, None, 0)
            result = c.analyse(tmp, truth, extractor)
            s = result["summary"]
            self.assertEqual(s["negative_sessions_with_false_capture"], ["S09"])
            self.assertAlmostEqual(s["false_capture_session_rate"], 0.5)
            self.assertEqual(s["wrong_values_total"], 2)  # total wrong on both captures
            self.assertEqual(s["field_accuracy_best_capture_per_session"]["invoice_number"], 1.0)
            self.assertEqual(s["field_abstention_best_capture"]["vendor_name"], 1.0)
            self.assertTrue(s["all_captures_pending_human_review"])
            self.assertFalse(s["financial_approval_any"])
            self.assertLess(result["captures"][0]["aspect_error_vs_A4"], .02)
            self.assertEqual(c.write_report(result, tmp, Path(tmp) / "report"), 3)
            self.assertTrue((Path(tmp) / "report" / "contact-sheet.jpg").exists())

    def test_rerunning_a_session_refuses_to_overwrite_existing_captures(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = c.ROOT
            c.ROOT = Path(tmp)
            try:
                (Path(tmp) / "captures" / "S01").mkdir(parents=True)
                (Path(tmp) / "captures" / "S01" / "x.png").write_bytes(b"x")
                with self.assertRaises(FileExistsError):
                    c.run_session("S01", 0)
            finally:
                c.ROOT = old


if __name__ == "__main__":
    unittest.main()
