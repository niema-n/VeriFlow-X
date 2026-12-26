"""The human-decision gateway on a tiny synthetic manifest: it must never accept an AI or blank reviewer."""

import csv
import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from scripts.v3_cv.p212_review_apply import load_human_csv, reviewed_xml

QUAD = [[10, 10], [90, 10], [90, 70], [10, 70]]
FRAMES = [
    {"id": "d1", "split": "DEV", "positive": True, "image": "frames/d1.png", "width": 100, "height": 80,
     "annotation": {"corners_tl_tr_br_bl": QUAD}},
    {"id": "n1", "split": "TRAIN", "positive": False, "image": "negatives/n1.jpg", "width": 100, "height": 80},
]
HEAD = ["id", "split", "kind", "review_required", "review_status", "reviewer_id", "mask_accepted", "document_absent",
        "notes", "correction_accepted", "low_light", "strong_perspective", "blur", "cluttered_background", "occluded", "confirmed_at"]


class ApplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.meta = Path(self.tmp.name)
        (self.meta / "manifest-v2.json").write_text(json.dumps({"frames": FRAMES}), encoding="utf-8")
        with (self.meta / "review-template-v2.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["id", "split", "kind", "review_required", "review_status"])
            w.writerow(["d1", "DEV", "positive", "yes", "unreviewed"])
            w.writerow(["n1", "TRAIN", "negative_box", "yes", "unreviewed"])
        with (self.meta / "ai-prereview-v2.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["id", "proposed_points"])
            w.writerow(["d1", "12,12;88,12;88,68;12,68"])
            w.writerow(["n1", ""])

    def human(self, reviewer="N. Test", stamp="2026-12-22T10:00:00Z", status="accepted", correction="no", occluded="false"):
        path = self.meta / "h.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, HEAD)
            w.writeheader()
            w.writerow(dict.fromkeys(HEAD, "") | {"id": "d1", "split": "DEV", "kind": "positive", "review_required": "yes",
                                                   "review_status": status, "reviewer_id": reviewer, "mask_accepted": "yes",
                                                   "correction_accepted": correction, "occluded": occluded, "blur": "true",
                                                   "confirmed_at": stamp})
            w.writerow(dict.fromkeys(HEAD, "") | {"id": "n1", "split": "TRAIN", "kind": "negative_box", "review_required": "yes",
                                                   "review_status": "accepted", "reviewer_id": reviewer, "document_absent": "yes",
                                                   "confirmed_at": stamp})
        return path

    def test_placeholder_reviewer_refused(self):
        for who in ("", "AI", "bot"):
            with self.assertRaises(ValueError):
                load_human_csv(self.human(reviewer=who), self.meta)

    def test_missing_timestamp_refused(self):
        with self.assertRaises(ValueError):
            load_human_csv(self.human(stamp=""), self.meta)

    def test_required_image_left_unreviewed_refused(self):
        with self.assertRaises(ValueError):
            load_human_csv(self.human(status="unreviewed"), self.meta)

    def test_xml_uses_original_quad_unless_correction_accepted(self):
        rows = load_human_csv(self.human(occluded="true"), self.meta)
        xml = reviewed_xml(rows, self.meta, self.meta / "out")["DEV"]
        poly = ET.parse(xml).getroot().find("./image/polygon")
        self.assertTrue(poly.get("points").startswith("10.000,10.000"))
        self.assertEqual(poly.get("occluded"), "1")
        rows = load_human_csv(self.human(correction="yes"), self.meta)
        poly = ET.parse(reviewed_xml(rows, self.meta, self.meta / "out")["DEV"]).getroot().find("./image/polygon")
        self.assertEqual(poly.get("points"), "12,12;88,12;88,68;12,68")

    def test_rejected_positive_has_no_polygon(self):
        rows = load_human_csv(self.human(status="rejected"), self.meta)
        xml = reviewed_xml(rows, self.meta, self.meta / "out")["DEV"]
        self.assertIsNone(ET.parse(xml).getroot().find("./image/polygon"))


if __name__ == "__main__":
    unittest.main()
