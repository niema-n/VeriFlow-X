"""Small synthetic fixtures only; no real capture or existing DEV is opened."""

import json
from pathlib import Path
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib

from scripts.v3_cv.p212_corpus import PILOT_STRATA, export_cvat, export_masks, import_cvat, pilot_check, sha, validate, verify_annotations, verify_masks


def png(path, width=8, height=8):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
                     chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class CorpusTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "frames").mkdir()
        (self.root / "authorizations").mkdir()
        authorization = self.root / "authorizations/permission_01.txt"
        authorization.write_text("Owned fictional images; train and evaluate allowed.", encoding="utf-8")
        self.rows = []
        for index, positive in enumerate((True, False)):
            frame_id = f"frame_0{index}"
            image = self.root / "frames" / f"{frame_id}.png"
            png(image)
            self.rows.append(dict(frame_id=frame_id, source_id=f"source_0{index}", session_id="session_01",
                                  video_id=f"video_0{index}", frame_index=0, split="TRAIN",
                                  image=f"frames/{frame_id}.png", image_sha256=sha(image), width=8, height=8,
                                  positive=positive, conditions=["toy"], provenance="synthetic test fixture",
                                  authorization_id="permission_01", authorization_file="authorizations/permission_01.txt",
                                  authorization_sha256=sha(authorization), authorization_scope="train,evaluate"))
        self.save()

    def save(self):
        (self.root / "manifest-v1.json").write_text(json.dumps({"schema": "p212-real-v1", "dataset_id": "toy", "frames": self.rows}), encoding="utf-8")

    def test_roundtrip_and_immutability(self):
        self.assertEqual(validate(self.root)["frames"], 2)
        archive = self.root / "cvat-images.zip"
        export_cvat(self.root, archive)
        self.assertTrue(archive.exists())
        xml = self.root / "annotations.xml"
        annotations = ET.Element("annotations")
        for index in range(2):
            image = ET.SubElement(annotations, "image", name=f"frame_0{index}.png", width="8", height="8")
            if index == 0:
                shape = ET.SubElement(image, "polygon", label="invoice_visible", points="1,1;6,1;6,6;1,6")
                ET.SubElement(shape, "attribute", name="corners_observable").text = "true"
                ET.SubElement(shape, "attribute", name="corners").text = "1,1;6,1;6,6;1,6"
        ET.ElementTree(annotations).write(xml, encoding="utf-8")
        self.assertEqual(import_cvat(self.root, xml)["frames"], 2)
        self.assertEqual(verify_annotations(self.root)["frames"], 2)
        self.assertEqual(export_masks(self.root)["frames"], 2)
        self.assertEqual(verify_masks(self.root)["frames"], 2)
        with self.assertRaises(FileExistsError):
            export_masks(self.root)
        with self.assertRaises(FileExistsError):
            import_cvat(self.root, xml)

    def test_rejects_leakage_and_tamper(self):
        self.rows[1]["split"] = "DEV"
        self.save()
        with self.assertRaisesRegex(ValueError, "Fuite"):
            validate(self.root)
        self.rows[1]["split"] = "TRAIN"
        self.save()
        (self.root / "frames/frame_01.png").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "SHA"):
            validate(self.root)

    def test_rejects_missing_invoice_annotation(self):
        xml = self.root / "empty.xml"
        annotations = ET.Element("annotations")
        for index in range(2):
            ET.SubElement(annotations, "image", name=f"frame_0{index}.png", width="8", height="8")
        ET.ElementTree(annotations).write(xml, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Présence facture"):
            import_cvat(self.root, xml)

    def test_pilot_gate(self):
        template = self.rows[0]
        self.rows = []
        annotations = ET.Element("annotations")
        reviews = []
        for stratum in sorted(PILOT_STRATA):
            for index in range(5):
                frame_id = f"{stratum}_{index}"
                image_path = self.root / "frames" / f"{frame_id}.png"
                png(image_path)
                positive = stratum.startswith("positive")
                row = {**template, "frame_id": frame_id, "source_id": f"src_{frame_id}",
                       "video_id": f"vid_{frame_id}", "frame_index": 0,
                       "image": f"frames/{frame_id}.png", "image_sha256": sha(image_path),
                       "positive": positive, "pilot_stratum": stratum}
                self.rows.append(row)
                image = ET.SubElement(annotations, "image", name=f"{frame_id}.png", width="8", height="8")
                if positive:
                    shape = ET.SubElement(image, "polygon", label="invoice_visible", points="1,1;6,1;6,6;1,6")
                    ET.SubElement(shape, "attribute", name="corners_observable").text = "true"
                    ET.SubElement(shape, "attribute", name="corners").text = "1,1;6,1;6,6;1,6"
                critical = stratum in {"positive_low_light", "positive_occlusion", "negative_screen_light"}
                reviews.append(dict(frame_id=frame_id, reviewer_id="reviewer_1", accepted=True,
                                    second_reviewer_id="reviewer_2" if critical else None,
                                    mask_iou_interannotator=0.95 if positive and critical else None,
                                    corners_observable=positive, corner_error_px=2 if positive and critical else None,
                                    false_invoice_label=False))
        self.save()
        xml = self.root / "pilot.xml"
        ET.ElementTree(annotations).write(xml, encoding="utf-8")
        result = import_cvat(self.root, xml)
        export_masks(self.root)
        qc = {"annotation_sha256": result["annotation_sha256"], "reviews": reviews}
        (self.root / "annotations/pilot-qc-v1.json").write_text(json.dumps(qc), encoding="utf-8")
        self.assertEqual(pilot_check(self.root)["double_reviewed"], 15)
        reviews[0]["accepted"] = False
        (self.root / "annotations/pilot-qc-v1.json").write_text(json.dumps(qc), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "non acceptée"):
            pilot_check(self.root)


if __name__ == "__main__":
    unittest.main()
