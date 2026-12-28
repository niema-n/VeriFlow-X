"""« Fournisseur à confirmer » est un état : ni saisissable, ni retenable, ni approuvable."""

import pytest
from pydantic import ValidationError

from backend.app.schemas.invoice_correction import EDITABLE_FIELDS, InvoiceCorrectionRequest
from backend.app.services.invoice_correction_service import check_invoice_values
from backend.app.services.supplier_state import UNCONFIRMED_SUPPLIER, is_placeholder

VARIANTS = [UNCONFIRMED_SUPPLIER, "fournisseur a confirmer", "  FOURNISSEUR   À CONFIRMER "]


@pytest.mark.parametrize("value", VARIANTS)
def test_the_placeholder_is_recognised_whatever_its_writing(value):
    assert is_placeholder(value)


@pytest.mark.parametrize("value", ["Atlas SARL", "Fournisseur à confirmer SARL", "", None])
def test_real_names_are_not_placeholders(value):
    assert not is_placeholder(value)


@pytest.mark.parametrize("value", VARIANTS)
def test_it_cannot_be_entered_as_a_supplier(value):
    with pytest.raises(ValidationError):
        InvoiceCorrectionRequest(field_name="supplier_name", new_value=value, reason="essai")


def test_it_blocks_approval_like_a_missing_supplier():
    values = dict.fromkeys(EDITABLE_FIELDS)
    values.update(invoice_number="F-1", invoice_date="2026-01-02", supplier_name=UNCONFIRMED_SUPPLIER,
                  customer_name="Client", currency="MAD")
    checks = check_invoice_values(values)
    assert any("supplier_name" in warning for warning in checks.warnings)
