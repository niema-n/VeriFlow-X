"""CAM.FIX.16–18 — factures de services FICTIVES : numéro qualifié, « sous total TTC », dirhams."""

from backend.app.services import field_extraction_service as legacy
from backend.app.services import structured_extraction_service as structured


def test_service_word_between_invoice_and_number():
    for line in ("Facture Eau N° 77120934KT", "Facture d'électricité N° EL-2026-55810", "Facture téléphonique N° TM-2026-981",
                 "Facture internet n° F-2026-7"):
        number, reason, _ = legacy.invoice_number_evidence(line)
        assert number == line.split()[-1] and reason is None, (line, number, reason)
    assert legacy.invoice_number_evidence("Facture client N° 991122")[0] is None  # « client » n'est pas un service


def labels(text):
    tokens, x = [], 0.0
    for word in text.split():
        tokens.append({"text": word, "box": [x, 0.0, x + 10.0 * len(word), 20.0], "conf": 1.0})
        x += 10.0 * len(word) + 8
    return [item[2] for item in structured.find_labels(structured.Line(1, 0, tokens))]


def test_subtotal_including_tax_is_neither_pre_tax_nor_the_total():
    assert labels("Sous total TTC 116,30") == ["other"]
    assert labels("Sous total HT 100,00") == ["subtotal_ht"]
    assert labels("Total TTC 120,00") == ["total_ttc"]
    assert legacy.extract_invoice_fields("Sous total TTC : 116,30 Dhs")["subtotal_ht"] is None


def test_dirham_variants_are_mad_and_other_dirhams_are_not_assumed():
    for text in ("Total TTC 116,30 Dhs", "Total TTC 116,30 DH", "Total TTC 116,30 MAD", "Montants en dirhams"):
        assert legacy.extract_invoice_fields(text)["currency"] == "MAD", text
    # jamais MAD : un dirham des Émirats est reconnu pour ce qu'il est (ISO 4217, GEN.01)
    assert legacy.extract_invoice_fields("Amounts in dirhams UAE")["currency"] == "AED"


def test_inclusive_writing_is_not_a_customer_name():
    assert structured._party("(e)s") is None and structured._party("Atlas Robotics Lab") == "Atlas Robotics Lab"
