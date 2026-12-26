import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.v3_cv.live_capture import Selector, digest, process_frame, publish_ready, run, submit_local
from scripts.v3_cv.test_p212_corpus import png


class LiveCaptureTest(unittest.TestCase):
    def test_manual_only_requires_preview_before_opening_camera(self):
        with self.assertRaisesRegex(ValueError, "preview"):
            run("webcam", "unused", manual_only=True)

    def test_manual_fallback_keeps_full_frame_even_if_detector_finds_corners(self):
        import numpy as np
        from types import SimpleNamespace
        image = np.full((24, 32, 3), 100, dtype=np.uint8)
        corners = np.array([[0, 0], [31, 0], [31, 23], [0, 23]], dtype=np.float32)
        with patch("scripts.v3_cv.baseline.detect", return_value=SimpleNamespace(corners=corners)), \
             patch("scripts.v3_cv.baseline.rectify", side_effect=AssertionError("manual crop")):
            result, reason = process_frame(image, seconds=0, selector=Selector(), manual=True)
        self.assertEqual(reason, "accepted")
        self.assertFalse(result["perspective_corrected"])
        self.assertTrue(np.array_equal(result["image"], image))

    def test_frequency_quality_and_duplicate(self):
        selector = Selector(min_sharpness=50, min_interval=1.0, min_hamming=8)
        self.assertEqual(selector.accept(seconds=0, sharpness=10, brightness=100, perceptual_hash=0), (False, "quality"))
        self.assertEqual(selector.accept(seconds=0, sharpness=100, brightness=100, perceptual_hash=0), (True, "accepted"))
        self.assertEqual(selector.accept(seconds=.5, sharpness=100, brightness=100, perceptual_hash=2**64-1), (False, "duplicate"))
        self.assertEqual(selector.accept(seconds=2, sharpness=100, brightness=100, perceptual_hash=2**64-1), (True, "accepted"))

    def test_ready_publication_is_idempotent_and_checks_sha(self):
        with tempfile.TemporaryDirectory(prefix="p2publish-test-") as temp:
            root = Path(temp)
            inbox = root / "inbox"
            inbox.mkdir()
            image = root / "capture.png"
            png(image)
            metadata = image.with_suffix(".json")
            metadata.write_text(json.dumps({"image_sha256": digest(image)}), encoding="utf-8")
            first = publish_ready(image, inbox)
            second = publish_ready(image, inbox)
            self.assertFalse(first["replayed"])
            self.assertTrue(second["replayed"])
            self.assertEqual(digest(first["path"]), digest(image))
            metadata.write_text(json.dumps({"image_sha256": "0" * 64}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA"):
                publish_ready(image, inbox)

    def test_local_batch_submission_restricts_host_and_uses_stable_key(self):
        class Response:
            status = 202
            def read(self, limit):
                return b'{"id":"batch-1","status":"queued","replayed":false}'
        class Connection:
            def __init__(self, host, port, timeout):
                self.host, self.port = host, port
            def request(self, method, path, body, headers):
                self.headers = headers
                self.body = body
            def getresponse(self):
                return Response()
            def close(self):
                pass
        with tempfile.TemporaryDirectory(prefix="p2submit-test-") as temp:
            image = Path(temp) / "capture.png"
            png(image)
            image.with_suffix(".json").write_text(json.dumps({"image_sha256": digest(image)}), encoding="utf-8")
            with patch("scripts.v3_cv.live_capture.http.client.HTTPConnection", Connection):
                result = submit_local(image, "http://127.0.0.1:18080", "Synthetic")
            self.assertEqual(result["batch_id"], "batch-1")
            with self.assertRaisesRegex(ValueError, "boucle locale"):
                submit_local(image, "https://example.com", "Synthetic")


if __name__ == "__main__":
    unittest.main()


class VideoEndToEndTests(unittest.TestCase):
    """Chaîne MP4 synthétique -> sélection -> perspective -> revue obligatoire (sans OCR : voir p2_video_e2e.py --ocr)."""

    def test_synthetic_mp4_rejects_blur_dark_empty_and_duplicates_and_requires_review(self):
        import tempfile
        from pathlib import Path
        from scripts.v3_cv import p2_video_e2e

        try:
            p2_video_e2e.render_invoice()
        except Exception as exc:  # corpus V2 local absent : le test n'a pas de source
            self.skipTest(f"facture synthétique V2 indisponible : {type(exc).__name__}")
        with tempfile.TemporaryDirectory() as tmp:
            report = p2_video_e2e.main(Path(tmp), with_ocr=False)
        self.assertEqual(report["decoded_frames"], report["synthetic_video"]["frames_written"])
        self.assertGreaterEqual(report["saved"], 1)
        self.assertEqual(set(report["rejections"]), {"duplicate", "quality", "no_document"})
        for capture in report["captures"]:
            self.assertTrue(capture["review_required"])
            self.assertFalse(capture["financial_approval"])
            self.assertTrue(capture["perspective_corrected"])


class ResolutionPolicyTests(unittest.TestCase):
    """Politique mesurée en P3 : refus < 90 DPI, agrandissement x1,5 entre 90 et 120 DPI, rien au-delà, manuel intact."""

    @staticmethod
    def frame(height):
        import cv2
        import numpy as np
        from scripts.v3_cv import p3_capture_resolution as p3

        page = np.full((1754, 1240, 3), 255, np.uint8)
        cv2.putText(page, "FACTURE F-1", (100, 200), cv2.FONT_HERSHEY_SIMPLEX, 3, (0, 0, 0), 6)
        return p3.scene(page, (round(height * 16 / 9), height))

    def capture(self, height, **kwargs):
        from scripts.v3_cv.live_capture import Selector, process_frame
        selector = Selector()
        return process_frame(self.frame(height), seconds=0, selector=selector, **kwargs), selector

    def test_below_90_dpi_is_refused_and_does_not_poison_deduplication(self):
        (result, reason), selector = self.capture(480)
        self.assertIsNone(result); self.assertEqual(reason, "resolution"); self.assertEqual(selector.accepted, [])

    def test_mid_resolution_is_upscaled_once_with_metadata(self):
        (result, reason), _ = self.capture(1080)
        self.assertEqual(reason, "accepted"); self.assertEqual(result["upscale_factor"], 1.5)
        self.assertTrue(90 <= result["estimated_dpi"] < 120)
        self.assertAlmostEqual(result["image"].shape[0] / 1.5, 1080 * 0.87, delta=40)

    def test_high_resolution_is_left_untouched(self):
        (result, _), _ = self.capture(1440)
        self.assertNotIn("upscale_factor", result); self.assertGreaterEqual(result["estimated_dpi"], 120)

    def test_manual_capture_keeps_original_pixels_whatever_the_resolution(self):
        (result, reason), _ = self.capture(480, manual=True)
        self.assertEqual(reason, "accepted"); self.assertNotIn("upscale_factor", result)
        self.assertEqual(result["image"].shape[:2], self.frame(480).shape[:2])

    def test_negotiated_resolution_is_reported_from_the_received_frame(self):
        from scripts.v3_cv.live_capture import negotiation_report
        refused = negotiation_report((1920, 1080), 640, 480, True)
        self.assertFalse(refused["matched"]); self.assertIn("non accordée", refused["warning"])
        self.assertTrue(negotiation_report((1280, 720), 1280, 720, True)["matched"])
        self.assertTrue(negotiation_report(None, 640, 480, False)["matched"])


class FunctionalScenarioTests(unittest.TestCase):
    """P2 functional matrix on SYNTHETIC videos built from the fictitious invoice PDFs. Not a physical webcam validation."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        from scripts.v3_cv import p2_video_e2e as video
        cls.tmp = tempfile.TemporaryDirectory()
        cls.rows = {r["scenario"]: r for r in video.functional_matrix(Path(cls.tmp.name))}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_scenario_behaves_as_declared(self):
        self.assertEqual([k for k, r in self.rows.items() if not r["as_expected"]], [])
        self.assertGreaterEqual(len(self.rows), 15)

    def test_distractors_and_empty_desk_never_produce_a_capture(self):
        for name in ("distracteurs_seuls", "bureau_vide"):
            self.assertEqual(self.rows[name]["captures"], 0, name)

    def test_perspective_quadrilateral_matches_true_page_on_clear_scenes(self):
        for name in ("reference", "perspective_forte", "distracteurs_et_document", "resolution_moyenne_1080p"):
            self.assertGreaterEqual(self.rows[name]["quad_iou_with_true_page"], .99, name)

    def test_cluttered_desk_is_degraded_but_still_overlaps_the_page(self):
        self.assertGreaterEqual(self.rows["fond_encombre"]["quad_iou_with_true_page"], .85)  # measured .909: the pile of sheets widens the quadrilateral

    def test_dark_scene_is_reported_as_quality_not_missing_document(self):
        self.assertEqual(self.rows["luminosite_trop_faible"]["rejections"], {"quality": 4})

    def test_no_capture_is_ever_financially_approved_and_all_require_review(self):
        for r in self.rows.values():
            self.assertFalse(r["financial_approval"], r["scenario"])
            self.assertTrue(r["review_required"], r["scenario"])
