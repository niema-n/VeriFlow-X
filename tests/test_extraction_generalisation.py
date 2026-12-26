"""P1.12 : généralisation de l'extracteur aux factures anglo-saxonnes sans affaiblir les garde-fous."""

from backend.app.services.field_extraction_service import _date_order, _parse_date, extract_invoice_fields
from backend.app.services.field_verification_service import verify_extraction_fields

US = """Acme Industrial Supply Co                                         INVOICE
4820 Commerce Parkway
Columbus, OH 43215                                                  Invoice #:            ACM-100145
Tel (614) 555-0142                                                  Date:      03/12/2024
Tax ID: 31-1234567                                                  Due Date:  04/11/2024
Subtotal                     $346.50
Sales Tax (7.5%)                       $25.99
TOTAL                  $372.49
"""


def guarded(text):
    return verify_extraction_fields(extract_invoice_fields(text), {"text": text, "ocr_pages": 0})


def test_us_invoice_amounts_currency_number_and_supplier():
    raw = extract_invoice_fields(US)
    assert (raw["subtotal_ht"], raw["vat_amount"], raw["total_ttc"]) == ("346.50", "25.99", "372.49")
    assert raw["currency"] == "USD" and raw["invoice_number"] == "ACM-100145"
    assert raw["supplier"] == "Acme Industrial Supply Co" and raw["amounts_consistent"] is True


def test_tax_identifier_is_not_mistaken_for_a_tax_amount():
    assert extract_invoice_fields(US)["vat_amount"] == "25.99"


def test_due_date_is_not_a_competing_invoice_date():
    raw = extract_invoice_fields(US)
    assert raw["invoice_date"] is not None


def test_ambiguous_us_date_without_proof_is_withheld_by_the_guard():
    out = guarded(US)
    assert out["invoice_date"] is None
    assert out["verification"]["fields"]["invoice_date"]["reasons"] == ["ambiguous_day_month"]


def test_us_date_with_proof_is_read_month_first():
    text = US.replace("03/12/2024", "02/27/2024")
    assert guarded(text)["invoice_date"] == "2024-02-27"


def test_french_dates_keep_day_first():
    text = "Facture n° F-2026-001\nDate de facture : 05/03/2026\nTotal TTC 120,00 EUR"
    assert extract_invoice_fields(text)["invoice_date"] == "2026-03-05"
    assert _date_order(text) == "dmy"
    assert _date_order(US) == "mdy"


def test_dollar_sign_alone_stays_ambiguous():
    text = "Invoice No: INV-77\nTotal $120.00"
    assert extract_invoice_fields(text)["currency"] is None


def test_mixed_conventions_are_withheld():
    text = US.replace("04/11/2024", "25/04/2024").replace("03/12/2024", "02/27/2024")
    out = guarded(text)
    assert out["invoice_date"] is None and "date_order_contradicted" in out["verification"]["fields"]["invoice_date"]["reasons"]


def test_named_month_dates():
    assert _parse_date("March 12, 2024") == "2024-03-12"
    assert _parse_date("12 mars 2024") == "2024-03-12"
    assert _parse_date("31 Feb 2024") is None


def test_subtotal_equal_to_total_with_vat_is_ambiguous_and_abstains():
    text = "Invoice No: A-1\nVAT 15%  R 15,00\nSub Total  R 115,00\nTotal  R 115,00\n"
    raw = extract_invoice_fields(text)
    assert raw["subtotal_ht"] is None and raw["total_ttc"] == "115.00"


def test_total_exclusive_is_the_ex_vat_subtotal():
    text = "Invoice No: A-1\nTotal Exclusive R 100,00\nVAT 15%  R 15,00\nTotal  R 115,00\n"
    raw = extract_invoice_fields(text)
    assert (raw["subtotal_ht"], raw["vat_amount"], raw["total_ttc"]) == ("100.00", "15.00", "115.00")


def test_header_company_needs_a_street_and_zip_block():
    assert extract_invoice_fields("Greenleaf Office Supply     INVOICE\n2200 Peachtree Road NE\nAtlanta, GA 30309\n")["supplier"] == "Greenleaf Office Supply"
    assert extract_invoice_fields("Greenleaf Office Supply\nsome words\nmore words\n")["supplier"] is None


def test_glued_columns_do_not_produce_a_supplier():
    text = "Namib Sands Office Supplies (Pty) LtdCREDIT NOTE\n793 Independence Avenue\nWindhoek\n"
    assert extract_invoice_fields(text)["supplier"] is None


def test_ocr_amounts_still_need_corroboration():
    bad = "Subtotal $100.00\nSales Tax (8%) $8.00\nTOTAL $999.00\n123 Main Street\nAtlanta, GA 30309\n"
    out = verify_extraction_fields(extract_invoice_fields(bad), {"text": bad, "ocr_pages": 1})
    assert out["total_ttc"] is None and out["requires_review"] is True
