import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.v3_cv.p212_collection import SCENARIOS, capture_notes, ingest, pilot_frames_ready, plan, prepare


class CollectionTest(unittest.TestCase):
    def test_prepare_is_idempotent_and_has_exact_plan(self):
        with tempfile.TemporaryDirectory(prefix="p212-collect-test-") as temp:
            root = Path(temp)
            self.assertEqual(prepare(root)["videos_expected"], 24)
            self.assertEqual(prepare(root)["printable_invoices"], 12)
            entries = json.loads((root / "plan-v1.json").read_text(encoding="utf-8"))
            self.assertEqual(entries, plan())
            self.assertEqual(len({x["source_id"] for x in entries}), 24)
            self.assertEqual({x["scenario"] for x in entries}, set(SCENARIOS))
            self.assertEqual(sum(x["expected_frames"] for x in entries), 60)
            self.assertIn("FICTIF", (root / "factures-fictives/facture_01.html").read_text(encoding="utf-8"))
            with self.assertRaisesRegex(ValueError, "permission_p212"):
                ingest(root, root)

    def test_notes_require_actual_session_and_provenance(self):
        with tempfile.TemporaryDirectory(prefix="p212-notes-test-") as temp:
            notes = Path(temp) / "notes.txt"
            notes.write_text("appareil=webcam\nlieu=bureau\ndate=2026-12-21\nconditions=faible lumiere\nsource_id=feuille_01\nsession_id=seance_01\n", encoding="utf-8")
            self.assertEqual(capture_notes(notes)["session_id"], "seance_01")
            notes.write_text("appareil=webcam\nlieu=bureau\ndate=2026-12-21\nconditions=\nsource_id=\nsession_id=\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "incompl"):
                capture_notes(notes)

    def test_cvat_export_gate_requires_two_sources_per_stratum(self):
        with tempfile.TemporaryDirectory(prefix="p212-gate-test-") as temp:
            root = Path(temp)
            frames = []
            for scenario in SCENARIOS:
                frames.extend({"split": "TRAIN", "pilot_stratum": scenario,
                               "source_id": f"{scenario}_one"} for _ in range(5))
            (root / "manifest-v1.json").write_text(json.dumps({"frames": frames}), encoding="utf-8")
            with patch("scripts.v3_cv.p212_collection.validate", return_value={"frames": 60}):
                with self.assertRaisesRegex(ValueError, "2 sources"):
                    pilot_frames_ready(root)
                for index, scenario in enumerate(SCENARIOS):
                    frames[index * 5]["source_id"] = f"{scenario}_two"
                (root / "manifest-v1.json").write_text(json.dumps({"frames": frames}), encoding="utf-8")
                self.assertEqual(pilot_frames_ready(root)["frames"], 60)


if __name__ == "__main__":
    unittest.main()
