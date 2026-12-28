"""CAP.OCR.06/09/10 : relecture d'une zone — jamais une supposition ; dates expliquées ; raison sociale légale."""

import pytest

from backend.app.services import document_analysis_service as analysis
from backend.app.services import region_reading as region


@pytest.mark.parametrize("value", ["1635856824SY", "16358568245Y", "90417726BD", "NF26-68434", "AB0C-12"])
def test_identifiers_where_a_letter_can_be_a_digit_are_ambiguous(value):
    assert region.ambiguous_identifier(value)


@pytest.mark.parametrize("value", ["EL-2026-55810", "FR-2026-4471", "55821904", "FAC-2026-001", "77120934KT", ""])
def test_identifiers_without_such_a_contact_are_not(value):
    assert not region.ambiguous_identifier(value)


def test_unstable_first_engine_needs_the_second_one_twice():
    wrong, right = "16358568245Y", "1635856824SY"
    unstable = [wrong, "16356566245Y"]
    assert region.decide(unstable, right, 0.99, {right}) == right
    assert region.decide(unstable, right, 0.99, set()) is None      # non relu sur la page : abstention
    assert region.decide(unstable, right, 0.80, {right}) is None    # score insuffisant
    assert region.decide([wrong, wrong], right, 0.99, {right}) is None  # désaccord stable : jamais tranché
    assert region.decide([right, right], right, 0.97, set()) == right
    assert region.decide([], None, 0.0, {right}) is None


def test_dates_explained_by_their_label_leave_only_the_billing_date():
    text = ("Date 08/11/2026\nPériode de consommation du 03/10/2026 au 02/11/2026\n"
            "Date limite de paiement 26/11/2026")
    assert analysis.unexplained_dates(text) == {"08/11/2026"}
    assert analysis.unexplained_dates("Date 08/11/2026\nLivraison 12/11/2026") == {"08/11/2026", "12/11/2026"}


def line(text, conf=0.95):
    tokens, x = [], 0.0
    for word in text.split():
        tokens.append({"text": word, "box": [x, 0.0, x + 10.0 * len(word), 20.0], "conf": conf})
        x += 10.0 * len(word) + 6
    return tokens


def test_supplier_from_the_legal_mention_only_when_read_with_confidence():
    mention = "Compagnie des Eaux du Littoral SA - Siège Social : 4 rue du Port"
    assert analysis.legal_mention_supplier([{"lines": [line(mention)]}]) == "Compagnie des Eaux du Littoral SA"
    assert analysis.legal_mention_supplier([{"lines": [line(mention, 0.6)]}]) is None
    assert analysis.legal_mention_supplier([{"lines": [line("lanca-Settat SA Siège Social : 48")]}]) is None  # tronqué
    assert analysis.legal_mention_supplier([{"lines": [line("Merci de votre confiance")]}]) is None


def test_dirham_case_variants_and_stray_symbols():
    from backend.app.services import field_verification_service as verification
    for written in ("Montants en Dhs", "Total 12,00 dh", "en dirhams"):
        assert verification.currency_evidence(written) == ["MAD"], written


def test_amount_followed_by_debris_is_read_but_two_amounts_stay_ambiguous():
    from backend.app.services import structured_extraction_service as structured

    def row(*cells):
        tokens, x = [], 0.0
        for cell in cells:
            tokens.append({"text": cell, "box": [x, 0.0, x + 90.0, 20.0], "conf": 0.95})
            x += 260.0
        return [{"number": 1, "method": "tesseract", "lines": [tokens]}]

    def payable(*cells):
        seen = structured.observe(row(*cells))["observations"]
        return [item["value"] for item in seen if item["field"] == "payable"]

    assert payable("Net à payer", "116,30", "*JJ+al3") == ["116.30"]
    assert payable("Net à payer", "116,30", "99,00") in ([], [None])


def test_observations_without_a_page_are_ignored_not_fatal(monkeypatch):
    monkeypatch.setattr(analysis.structured, "observe", lambda pages: {"observations": [
        {"field": "other_reference", "value": "X"}, {"field": "invoice_number", "value": "A1B"}]})
    assert analysis._candidates([[{"number": 1, "method": "tesseract", "transform": {}}]], "invoice_number") == []


def test_two_engines_agreeing_need_no_high_score():
    assert region.decide(["NF26-28353", "NF26-28353"], "NF26-28353", 0.72, set()) == "NF26-28353"
    assert region.decide(["NF26-28353", "NF26-28353"], "NF26-28353", 0.30, set()) is None


@pytest.mark.parametrize("read", ["InvoiceNo:FC26-45655", "No: FC26-45655", ">FC26-45655", "FC26-45655"])
def test_the_label_caught_in_the_region_is_not_part_of_the_value(read):
    assert analysis._parse_identifier(read) == "FC26-45655"


def test_label_remnant_before_the_number_is_dropped():
    assert analysis._parse_identifier("eDOC26-51479") == "DOC26-51479"
    assert analysis._parse_identifier("ab12") == "ab12"   # une valeur en minuscules reste intacte


def test_absent_vat_on_an_exempt_document_is_not_applicable_and_unreadable_is_labelled():
    from backend.app.services import extraction_run_service as runs
    assert runs.field_state(None, None, None, exempt=True) == "not_applicable"
    assert runs.field_state(None, None, None) == "absent"
    assert runs.STATE_LABELS["unreliable"].startswith("Illisible")
