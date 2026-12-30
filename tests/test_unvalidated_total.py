"""DOC.UI.06 : un total imprimé mais non retenu est montré à part ; il ne devient jamais le total de la facture."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from backend.app.services.export_service import _unvalidated_total


def read(value):
    return {"verification": {"fields": {"total_ttc": {"extracted": value}}}}


INVOICE = SimpleNamespace(total_ttc=None, currency=None)


def test_printed_total_is_reported_when_nothing_is_retained():
    assert _unvalidated_total(INVOICE, read("10570.65"), []) == "10570.65"
    assert _unvalidated_total(INVOICE, read("-12.5"), []) == "-12.50"


def test_retained_or_human_corrected_total_takes_precedence():
    assert _unvalidated_total(SimpleNamespace(total_ttc=Decimal("10.00")), read("12.00"), []) is None
    assert _unvalidated_total(INVOICE, read("12.00"), [SimpleNamespace(field_name="total_ttc")]) is None


@pytest.mark.parametrize("fields", [None, {}, read(None), read("illisible"), read("NaN"), read("")])
def test_nothing_is_invented(fields):
    assert _unvalidated_total(INVOICE, fields, []) is None
