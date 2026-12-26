import json
from pathlib import Path
import tempfile
import unittest

from scripts.v3_cv import p212_webcam_campaign as camp, p212_webcam_guided as g


class GuidedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (camp.ROOT, camp.REPO_DATA)
        camp.ROOT = Path(self.tmp.name)
        (camp.ROOT / "print").mkdir()
        camp.REPO_DATA = Path(self.tmp.name) / "data"
        camp.REPO_DATA.mkdir()
        (camp.REPO_DATA / "truth.json").write_text("{}")
        self.log, self.runs = [], []

    def tearDown(self):
        camp.ROOT, camp.REPO_DATA = self.old
        self.tmp.cleanup()

    def run_fn(self, session, camera, saved=1):
        self.runs.append((session, camera))
        folder = camp.ROOT / "captures" / session
        folder.mkdir(parents=True)
        (folder / "run.json").write_text("{}")
        return {"saved": ["x.png"] * saved, "rejections": {}, "negotiated_resolution": {"match": True}}

    def go(self, answers, **kw):
        it = iter(answers)
        return g.guided(camera=kw.pop("camera", 0), ask=lambda p: next(it, ""), say=self.log.append, run_fn=kw.pop("run_fn", self.run_fn),
                        analyse_fn=lambda: {"summary": {"sessions": 12}, "captures": []}, report_fn=lambda r: None, **kw)

    def test_runs_all_twelve_in_order_then_reports(self):
        out = self.go([])
        self.assertEqual([s for s, _ in self.runs], [r["session"] for r in camp.protocol_rows()])
        self.assertTrue(out["completed"])
        self.assertEqual(out["summary"], {"sessions": 12})

    def test_resume_skips_done_sessions_and_quit_keeps_progress(self):
        out = self.go(["", "", "", "q"])  # intro, S01 ready, S02 ready, S03 quit
        self.assertFalse(out["completed"])
        self.assertEqual([s for s, _ in self.runs], ["S01", "S02"])
        self.runs.clear()
        self.go([])
        self.assertEqual(self.runs[0][0], "S03")
        self.assertEqual(len(self.runs), 10)

    def test_zero_capture_positive_can_be_redone_and_old_folder_is_kept(self):
        calls = []

        def run(session, camera):
            calls.append(session)
            return self.run_fn(session, camera, saved=0 if len(calls) == 1 else 1)
        self.go(["", "", "o"], run_fn=run)  # intro, S01 ready, redo yes
        self.assertEqual(calls[:2], ["S01", "S01"])
        self.assertTrue(any(p.name.startswith("S01.old-") for p in (camp.ROOT / "captures").iterdir()))

    def test_skipped_session_marks_run_incomplete(self):
        out = self.go(["", "p"])
        self.assertEqual(out["skipped"], ["S01"])
        self.assertFalse(out["completed"])

    def test_camera_choice_prefers_single_colour_camera_and_refuses_none(self):
        found = [{"index": 0, "width": 640, "height": 480, "likely": "infrarouge/gris (à éviter)", "preview": "a"},
                 {"index": 1, "width": 1920, "height": 1080, "likely": "couleur (RGB)", "preview": "b"}]
        self.assertEqual(g.choose_camera(lambda: found, lambda p: "", lambda m: None), 1)
        with self.assertRaises(RuntimeError):
            g.choose_camera(lambda: [], lambda p: "", lambda m: None)


if __name__ == "__main__":
    unittest.main()
