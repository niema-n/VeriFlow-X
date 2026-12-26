import pytest

from scripts.p1_ocr import ocr_metrics as m


def test_cer_wer_exact_and_known_edits():
    assert m.cer("facture 123", "facture 123") == 0
    assert m.cer("abcd", "abxd") == pytest.approx(0.25)
    assert m.wer("une facture de test", "une facture du test") == pytest.approx(0.25)
    assert m.wer("a b c", "") == 1.0


def test_normalisation_ignores_layout_whitespace_only():
    assert m.cer("Total  TTC\n45,60", "Total TTC 45,60") == 0
    assert m.cer("Total", "total") > 0  # la casse compte


def test_empty_reference_is_refused():
    with pytest.raises(ValueError):
        m.cer("  ", "x")


def test_bag_f1_is_order_insensitive():
    assert m.bag_f1("a b c d", "d c b a") == 1.0
    assert m.bag_f1("a b", "c d") == 0.0
    assert 0 < m.bag_f1("a b c", "a b x") < 1


def test_fallback_levenshtein_matches_a_known_value(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "rapidfuzz", None)
    monkeypatch.setitem(sys.modules, "rapidfuzz.distance", None)
    assert m.edit_distance("kitten", "sitting") == 3


def test_receipts_are_never_scored_as_invoices():
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / "scripts" / "p1_ocr"), str(root / "scripts" / "v2_phase0"), str(root)]
    import bench_ocr

    rows = [{"doc_id": "a", "group": "ieb_pdf", "document_class": "invoice", "seconds": 1.0, "error": None, "fields": {"total": "correct", "invoice_number": "abstention"}, "cer": 0.1, "wer": 0.2, "bag_f1": 0.9},
            {"doc_id": "r", "group": "receipt", "document_class": "receipt", "seconds": 1.0, "error": None, "fields": {}, "cer": 0.3, "wer": 0.4, "bag_f1": 0.8}]
    summary = bench_ocr.summarise({"engine": "x", "preprocess": False, "init_s": 0, "rss_peak_mb": 1, "rss_before_mb": 1, "rows": rows})
    assert summary["fields_total"] == 2 and summary["fields_correct"] == 0.5          # le ticket n'ajoute aucun champ facture
    assert summary["by_class"]["receipt"]["documents"] == 1 and summary["by_class"]["invoice"]["documents"] == 1
