"""Review QC v2 on a tiny synthetic manifest (no real image, no CVAT)."""

import csv
import json
from pathlib import Path
import tempfile
import unittest

from scripts.v3_cv.p212_public_review_qc_v2 import validate

ROWS = [
    {"id": "d1", "split": "DEV", "positive": True, "image": "frames/d1.png", "width": 100, "height": 80},
    {"id": "v1", "split": "VAL", "positive": True, "image": "frames/v1.png", "width": 100, "height": 80},
    {"id": "n1", "split": "TRAIN", "positive": False, "image": "negatives/n1.jpg", "width": 100, "height": 80,
     "scenario_candidate": "negative_box"},
]
POLY = '<polygon label="document_page_extent" occluded="0" points="10,10;90,10;90,70;10,70">' \
       '<attribute name="visible_extent_correct">true</attribute></polygon>'


def xml(*images):
    body = "".join(f'<image id="{i}" name="{n}" width="100" height="80">{p}</image>' for i, (n, p) in enumerate(images))
    return f"<annotations><version>1.1</version>{body}</annotations>"


class ReviewQcTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / "manifest-v2.json").write_text(json.dumps({"frames": ROWS}), encoding="utf-8")

    def files(self, status="accepted", poly_dev=POLY, document_absent="yes"):
        (self.dir / "dev.xml").write_text(xml(("d1.png", poly_dev)), encoding="utf-8")
        (self.dir / "val.xml").write_text(xml(("v1.png", POLY)), encoding="utf-8")
        (self.dir / "train.xml").write_text(xml(("n1.jpg", "")), encoding="utf-8")
        with (self.dir / "d.csv").open("w", newline="", encoding="utf-8") as stream:
            w = csv.writer(stream)
            w.writerow(["id", "split", "kind", "review_required", "review_status", "reviewer_id", "mask_accepted",
                        "document_absent", "notes"])
            w.writerow(["d1", "DEV", "positive", "yes", status, "r1", "yes", "", ""])
            w.writerow(["v1", "VAL", "positive", "yes", "accepted", "r1", "yes", "", ""])
            w.writerow(["n1", "TRAIN", "negative_box", "yes", "accepted", "r1", "", document_absent, ""])
        return {"DEV": self.dir / "dev.xml", "VAL": self.dir / "val.xml", "TRAIN": self.dir / "train.xml"}, self.dir / "d.csv"

    def test_complete_review_passes(self):
        report = validate(*self.files(), meta=self.dir)
        self.assertTrue(report["dev_val_fully_reviewed"])
        self.assertTrue(report["negatives_fully_reviewed"])
        self.assertTrue(report["condition_tags_set"])

    def test_accepted_positive_without_polygon_refused(self):
        with self.assertRaises(ValueError):
            validate(*self.files(poly_dev=""), meta=self.dir)

    def test_negative_must_confirm_absence(self):
        with self.assertRaises(ValueError):
            validate(*self.files(document_absent=""), meta=self.dir)

    def test_missing_decision_is_not_counted_as_reviewed(self):
        report = validate(*self.files(status="unreviewed"), meta=self.dir)
        self.assertFalse(report["dev_val_fully_reviewed"])

    def test_polygon_outside_frame_refused(self):
        bad = POLY.replace("90,70", "190,70")
        with self.assertRaises(ValueError):
            validate(*self.files(poly_dev=bad), meta=self.dir)


if __name__ == "__main__":
    unittest.main()
