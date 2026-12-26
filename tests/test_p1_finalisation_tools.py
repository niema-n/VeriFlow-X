import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "p1_ocr"))

import cord_sample  # noqa: E402
import p18_field_prf  # noqa: E402


def test_prf_definitions():
    r = p18_field_prf.prf({"correct": 8, "wrong": 2, "abstention": 10})
    assert r["precision"] == 0.8 and r["recall"] == 0.4 and abs(r["f1"] - 2 * 0.8 * 0.4 / 1.2) < 1e-9
    assert p18_field_prf.prf({"correct": 0, "wrong": 0, "abstention": 5})["precision"] is None


def test_prf_analyse_counts_per_field(tmp_path):
    run = {"engine": "x", "preprocess": False, "rows": [
        {"group": "g", "fields": {"total": "correct", "tax": "abstention"}},
        {"group": "g", "fields": {"total": "wrong", "tax": "abstention"}}]}
    f = tmp_path / "r.json"; f.write_text(json.dumps(run))
    res = p18_field_prf.analyse([f])["x:False"]
    assert res["fields"]["total"]["tp"] == 1 and res["fields"]["total"]["fp"] == 1
    assert res["fields"]["__micro__"]["fn"] == 2


def test_cord_reference_text_orders_lines_and_words():
    q = lambda x, y: {"x1": x, "y1": y, "x3": x + 10, "y3": y + 10}
    gt = {"valid_line": [{"words": [{"text": "B", "quad": q(50, 100)}, {"text": "A", "quad": q(10, 100)}]},
                         {"words": [{"text": "TOP", "quad": q(10, 10)}]}]}
    assert cord_sample.reference_text(gt) == "TOP\nA B"


def test_cord_sample_is_receipt_class_and_never_invoice_fields():
    # le manifeste produit par fetch() étiquette « receipt » et laisse « expected » vide : aucun champ de facture n'est noté
    src = Path(cord_sample.__file__).read_text(encoding="utf-8")
    assert '"document_class": "receipt"' in src and '"expected": {}' in src
    assert cord_sample.SPLIT == "test"
