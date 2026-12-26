from scripts.p1_ocr import sroie_adapter as s


def box(x, y, w=100, h=20):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


ROW = {"ocr": [
    {"box": box(300, 10), "label": "other", "text": "SDN BHD"},
    {"box": box(20, 12), "label": "company", "text": "ACME"},
    {"box": box(20, 100), "label": "date", "text": "DATE: 25/12/2018"},
    {"box": box(20, 300), "label": "total", "text": "TOTAL: 12.50"},
]}


def test_reading_order_groups_a_line_and_orders_left_to_right():
    assert s.reference_text(ROW["ocr"]).split("\n")[0] == "ACME SDN BHD"


def test_fields_extracted_with_unambiguous_date():
    doc = s.rows_to_documents([ROW])[0]
    assert doc["expected"]["invoice_date"] == "2018-12-25"
    assert doc["expected"]["total"] == "12.50"
    assert set(doc["expected"]["scored"]) == {"vendor_name", "invoice_date", "total"}


def test_ambiguous_dates_are_never_guessed():
    assert s.parse_date("03/04/2018") is None
    assert s.parse_date("2018-04-03") == "2018-04-03"
    assert s.parse_date("3 Apr 2018") == "2018-04-03"
    assert s.parse_date("31/01/19") == "2019-01-31"


def test_total_takes_the_last_amount():
    assert s.parse_total("TOTAL 10,00 ROUND 10.05") == "10.05"
    assert s.parse_total("no amount") is None


def test_fetch_is_locked_without_authorisation():
    import pytest
    from scripts.p1_ocr import p19_corpus_selection as p

    with pytest.raises(PermissionError):
        p.fetch("x.parquet")
