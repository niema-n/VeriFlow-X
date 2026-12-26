"""Selection and registry tests use toy metadata only, never a webcam."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.v3_cv.p212_capture import record_video, select_candidates
from scripts.v3_cv.test_p212_corpus import png


class FakeImage:
    shape = (8, 8, 3)


class FakeCV:
    @staticmethod
    def imwrite(path, image):
        png(Path(path))
        return True


class CaptureTest(unittest.TestCase):
    def test_quality_dedup_and_spacing(self):
        rows = [dict(index=0, seconds=0.0, hash=1, quality=10),
                dict(index=1, seconds=0.2, hash=1, quality=20),
                dict(index=2, seconds=1.2, hash=2**64 - 1, quality=15),
                dict(index=3, seconds=2.4, hash=0, quality=8)]
        chosen = select_candidates(rows, count=3)
        self.assertEqual([x["index"] for x in chosen], [1, 2])

    def test_records_video_hashes_without_labels(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "manifest-v1.json").write_text(json.dumps({"schema": "p212-real-v1", "frames": []}), encoding="utf-8")
            video = root / "input.mp4"
            video.write_bytes(b"toy mp4 fixture")
            auth = root / "permission_01.txt"
            auth.write_text("Owned fictional capture; train,evaluate permitted", encoding="utf-8")
            frame = dict(index=4, seconds=1.0, image=FakeImage(), sharpness=300.0,
                         brightness=80.0, quality=305.0, hash=1234)
            with patch("scripts.v3_cv.p212_capture.cv", return_value=(FakeCV(), None)), \
                 patch("scripts.v3_cv.p212_capture.extract", return_value=([frame], {"fps": 12.0})):
                result = record_video(root, video, scenario="positive_low_light", source_id="invoice_01",
                                      session_id="session_01", video_id="video_01", authorization_path=auth,
                                      provenance="synthetic toy", count=1)
            self.assertEqual(result["selected_frames"], 1)
            manifest = json.loads((root / "manifest-v1.json").read_text(encoding="utf-8"))
            self.assertTrue(manifest["frames"][0]["positive"])
            self.assertEqual(manifest["frames"][0]["pilot_stratum"], "positive_low_light")
            self.assertTrue((root / "captures/video_01.json").is_file())


if __name__ == "__main__":
    unittest.main()
