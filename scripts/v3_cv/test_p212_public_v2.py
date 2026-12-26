"""Pure-logic tests for the P2.12 public proxy v2 builder (no real data, no network)."""

import io
from pathlib import Path
import tarfile
import tempfile
import unittest

from scripts.v3_cv import p212_public_v2 as v2
from scripts.v3_cv.p212_smartdoc_inventory import extract, inventory, unsafe_reason


def names():
    out = []
    for bg in range(1, 6):
        for kind in ("datasheet", "letter", "magazine", "paper", "patent", "tax"):
            for n in range(1, 6):
                out += [f"input/background{bg:02}/{kind}{n:03}.avi", f"input/background{bg:02}/{kind}{n:03}.gt.xml"]
    return out


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.pairs = list(v2.layout(names()))
        self.doc, self.bg, self.retained = v2.partition_plan(self.pairs)

    def test_layout_pairs_every_video(self):
        self.assertEqual(len(self.pairs), 150)

    def test_orphan_video_refused(self):
        with self.assertRaises(ValueError):
            v2.layout(names()[:-1])

    def test_three_one_one_per_kind(self):
        for kind in ("datasheet", "letter", "magazine", "paper", "patent", "tax"):
            splits = sorted(s for d, s in self.doc.items() if d.startswith(kind))
            self.assertEqual(splits, ["DEV", "TRAIN", "TRAIN", "TRAIN", "VAL"])

    def test_backgrounds_three_one_one(self):
        self.assertEqual(list(self.bg.values()), ["TRAIN", "TRAIN", "TRAIN", "VAL", "DEV"])

    def test_cross_pairs_dropped(self):
        self.assertTrue(all(self.bg[b] == self.doc[d] for b, d in self.retained))
        self.assertEqual(len(self.retained), 18 * 3 + 6 + 6)

    def test_partition_is_deterministic(self):
        self.assertEqual(v2.partition_plan(list(reversed(self.pairs)))[0], self.doc)


class SelectionTest(unittest.TestCase):
    def test_valid_frames_exclude_ends_rejected_and_outside(self):
        sq = [(100, 100), (500, 100), (500, 400), (100, 400)]
        gt = [{"index": i, "rejected": False, "quad": sq} for i in range(1, 11)]
        gt[3]["rejected"] = True
        gt[4]["quad"] = [(-1, 100), (500, 100), (500, 400), (100, 400)]
        self.assertEqual([f["index"] for f in v2.valid_frames(gt, 1000, 800)], [2, 3, 6, 7, 8, 9])

    def test_bins_cover_all_frames(self):
        frames = list(range(23))
        self.assertEqual(sum(v2.temporal_bins(frames), []), frames)

    def test_choice_prefers_far_and_skips_duplicates(self):
        near = {"index": 1, "features": (0,) * 8, "dhash": 0b0}
        far = {"index": 2, "features": (1,) + (0,) * 7, "dhash": 0xFFFF_FFFF}
        taken = [(0,) * 8]
        self.assertEqual(v2.choose([near, far], taken, [0b0])["index"], 2)
        twin = {"index": 3, "features": (2,) + (0,) * 7, "dhash": 0xFFFF_FFFF}
        self.assertIsNone(v2.choose([twin], taken, [0xFFFF_FFFF]))

    def test_hamming(self):
        self.assertEqual(v2.hamming(0b1011, 0b0001), 2)


class LeakageTest(unittest.TestCase):
    def row(self, source, split, positive=True):
        return {"source_id": source, "session_id": None, "provenance_group": source, "split": split, "positive": positive}

    def test_same_document_in_two_splits_refused(self):
        with self.assertRaises(ValueError):
            v2.check_no_leakage([self.row("a", "TRAIN"), self.row("a", "DEV")])

    def test_clean_partition_passes(self):
        self.assertTrue(v2.check_no_leakage([self.row("a", "TRAIN"), self.row("b", "DEV")]))

    def test_negative_split_is_stratified_per_family(self):
        rows = [{"provenance_group": f"a{i}", "scenario_candidate": "negative_box"} for i in range(14)]
        rows += [{"provenance_group": f"t{i}", "scenario_candidate": "negative_tablet"} for i in range(7)]
        v2.assign_negative_splits(rows)
        for family in ("negative_box", "negative_tablet"):
            splits = {r["split"] for r in rows if r["scenario_candidate"] == family}
            self.assertEqual(splits, {"TRAIN", "VAL", "DEV"})

    def test_author_groups_never_split(self):
        rows = [{"provenance_group": f"author{i % 7}", "scenario_candidate": "negative_book"} for i in range(30)]
        v2.assign_negative_splits(rows)
        by_group = {}
        for r in rows:
            by_group.setdefault(r["provenance_group"], set()).add(r["split"])
        self.assertTrue(all(len(s) == 1 for s in by_group.values()))


class ArchiveSafetyTest(unittest.TestCase):
    def archive(self, entries):
        handle = tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False)
        self.addCleanup(Path(handle.name).unlink)
        with tarfile.open(handle.name, "w:gz") as tar:
            for name, kind in entries:
                info = tarfile.TarInfo(name)
                if kind == "file":
                    data = b"x"
                    info.size = 1
                    tar.addfile(info, io.BytesIO(data))
                else:
                    info.type = tarfile.SYMTYPE
                    info.linkname = "/etc/passwd"
                    tar.addfile(info)
        return handle.name

    def test_traversal_and_links_flagged(self):
        path = self.archive([("ok/a.xml", "file"), ("../evil.xml", "file"), ("link", "sym"), ("/abs", "file")])
        report = inventory(path)
        self.assertEqual(report["files"], 1)
        self.assertEqual(len(report["unsafe_members"]), 3)

    def test_selective_extraction_stays_inside(self):
        path = self.archive([("ok/a.xml", "file"), ("ok/b.avi", "file"), ("../evil.xml", "file")])
        with tempfile.TemporaryDirectory() as tmp:
            written = extract(path, Path(tmp) / "out", lambda n: n.endswith(".xml"))
            self.assertEqual(list(written), ["ok/a.xml"])
            self.assertFalse((Path(tmp) / "evil.xml").exists())
            with self.assertRaises(FileExistsError):
                extract(path, Path(tmp) / "out", lambda n: True)

    def test_unsafe_reason(self):
        info = tarfile.TarInfo("a/../b")
        self.assertEqual(unsafe_reason(info), "path")


if __name__ == "__main__":
    unittest.main()
