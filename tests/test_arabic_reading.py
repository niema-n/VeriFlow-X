"""CAM : arabe générique — chiffres arabes-indiens, lignes de droite à gauche, libellés, dirhams, photo non réduite."""

import shutil

import pytest
from PIL import Image

from backend.app.services import document_representation as representation
from backend.app.services import field_extraction_service as legacy
from backend.app.services import field_verification_service as verification
from backend.app.services import structured_extraction_service as structured


def tokens(*words):
    """Mots donnés dans l'ordre de lecture arabe, placés de droite à gauche comme sur la page."""
    result, right = [], 1000.0
    for word in words:
        width = 12.0 * len(word)
        result.append({"text": word, "box": [right - width, 0.0, right, 20.0], "conf": 1.0})
        right -= width + 8
    return sorted(result, key=lambda item: item["box"][0])   # ordre géométrique, comme le moteur


def test_arabic_line_is_read_right_to_left_and_label_precedes_value():
    line = structured.Line(1, 0, tokens("المبلغ", "الإجمالي", "960,00", "درهم"))
    assert line.text.startswith("المبلغ الإجمالي")
    assert [item[2] for item in structured.find_labels(line)] == ["total_ttc"]


def test_latin_line_order_is_unchanged():
    words = [{"text": "Total", "box": [0.0, 0.0, 60.0, 20.0], "conf": 1.0},
             {"text": "TTC", "box": [66.0, 0.0, 100.0, 20.0], "conf": 1.0}]
    assert structured.Line(1, 0, words).text == "Total TTC"


def test_arabic_indic_digits_are_read_as_western_digits():
    assert "١٤/٠٩/٢٠٢٦".translate(structured.ARABIC_DIGITS) == "14/09/2026"
    line = structured.Line(1, 0, tokens("رقم", "الفاتورة", "٥٥٨٢١٩٠٤"))
    assert "55821904" in line.text


def test_dirham_in_arabic_is_mad_for_extraction_and_for_the_guard():
    assert legacy.extract_invoice_fields("المبلغ 960,00 درهم")["currency"] == "MAD"
    assert verification.currency_evidence("المبلغ 960,00 درهم") == ["MAD"]


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract absent")
def test_full_resolution_photo_is_not_reduced_before_the_second_reading():
    photo = Image.new("RGB", (3024, 4032), "white")
    _, sparse = representation.prepare_image(photo, sparse=True)
    prepared, _ = representation.prepare_image(photo, sparse=True)
    assert prepared.size == (3024, 4032) and sparse["scale"] == 1.0
    first, _ = representation.prepare_image(photo)
    assert max(first.size) == representation.TARGET_LONG_SIDE   # première lecture : taille validée, inchangée
