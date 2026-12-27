"""CAM : montant surligné relu, lignes recollées, total corroboré par deux contrôles imprimés (jamais un seul)."""

from decimal import Decimal

from backend.app.services import document_analysis_service as analysis
from backend.app.services import document_representation as representation


def word(text, x, y, w=60.0, h=20.0):
    return {"text": text, "box": [x, y, x + w, y + h], "conf": 0.95}


def page(*words):
    return {"number": 1, "lines": representation.group_lines(list(words))}


def withheld():
    guarded = {"total_ttc": None, "verification": {"withheld": ["total_ttc"]},
               "warnings": ["Champ ambigu ou invalide : total_ttc."]}
    return guarded, {"total_ttc": {"status": "withheld", "extracted": "116.30", "reasons": ["ocr_amount_not_corroborated"]}}


def test_two_printed_checks_are_both_required():
    good = [page(word("116,01", 800, 100), word("0,29", 800, 140), word("116,30", 800, 180), word("116,30", 800, 400))]
    once = [page(word("116,01", 800, 100), word("0,29", 800, 140), word("116,30", 800, 400))]
    wrong_sum = [page(word("110,00", 800, 100), word("116,30", 800, 180), word("116,30", 800, 400))]
    for pages, expected in ((good, "116.30"), (once, None), (wrong_sum, None)):
        guarded, report = withheld()
        analysis.corroborate_total(guarded, report, pages, Decimal("0.29"), {})
        assert guarded["total_ttc"] == expected, pages


def test_nothing_is_added_without_other_taxes_or_for_another_reason():
    pages = [page(word("116,30", 800, 100), word("116,30", 800, 400), word("116,01", 800, 200))]
    guarded, report = withheld()
    analysis.corroborate_total(guarded, report, pages, Decimal("0"), {})
    assert guarded["total_ttc"] is None
    report["total_ttc"]["reasons"] = ["conflicting_values"]
    analysis.corroborate_total(guarded, report, pages, Decimal("0.29"), {})
    assert guarded["total_ttc"] is None


def test_a_row_split_by_a_small_mark_is_rejoined_but_stacked_rows_are_not():
    row = [word("Net", 100, 100), word("à", 170, 100, 20), word("*", 520, 92, 8, 9), word("116,30", 600, 101),
           word("payer", 200, 108)]
    assert len(representation.group_lines(row)) <= 2
    assert any({"Net", "payer"} <= {t["text"] for t in line} for line in representation.group_lines(row))
    stacked = [word("Total", 100, 100), word("HT", 170, 100), word("Total", 100, 130), word("TTC", 170, 130)]
    assert len(representation.group_lines(stacked)) == 2
