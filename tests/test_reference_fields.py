"""Références client, contrat, compteur : libellé imprimé obligatoire, valeurs fictives."""

from backend.app.services import document_analysis_service, document_representation, reference_fields
from tests.test_party_blocks import page


def found(*rows):
    return {item["kind"]: item["value"] for item in reference_fields.references(page(*rows))}


def test_labelled_references_are_read():
    assert found((40, 100, "Référence client : 4471-2208"), (40, 140, "N° contrat CT-99120"),
                 (40, 180, "Numéro de compteur 55120981")) == {
        "client_reference": "4471-2208", "contract_reference": "CT-99120", "meter_reference": "55120981"}


def test_invoice_number_is_never_a_reference():
    assert found((40, 100, "Facture N° 90417726"), (40, 140, "Référence : 0144")) == {}


def test_two_different_values_abstain():
    assert found((40, 100, "Référence client : 44712"), (40, 140, "N° client : 55120")) == {}


def test_date_or_amount_after_a_label_is_refused():
    assert found((40, 100, "Code client 12/08/2026"), (40, 140, "N° compteur 120,00")) == {}


def test_references_are_exposed_as_information_only():
    pages = page((40, 100, "Facture N° AB-2040"), (40, 140, "Référence client : 4471-2208"),
                 (40, 180, "Total TTC 120,00 MAD"))
    fields = document_analysis_service.analyze_fields(
        pages, document_representation.page_text(pages[0]), ocr_used=True)
    assert [r["value"] for r in fields["controls"]["references"]] == ["4471-2208"]
    assert fields["invoice_number"] != "4471-2208"
