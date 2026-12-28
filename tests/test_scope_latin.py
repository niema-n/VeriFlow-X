"""Périmètre V3 : écriture latine. Ailleurs, un avertissement, aucune valeur devinée ; l'arabe reste activable."""

from PIL import Image

from backend.app.services import document_analysis_service as analysis
from backend.app.services import document_representation as representation


def test_non_latin_native_text_is_reported():
    arabic = "شركة الموانئ الثلاثة رقم الفاتورة تاريخ الفاتورة المبلغ الإجمالي"
    assert analysis.unsupported_script({}, {1: (None, arabic)}, {})
    assert not analysis.unsupported_script({}, {1: (None, "Invoice number AB-2040 Total 120,00 EUR Müller Señor")}, {})


def test_a_few_foreign_words_in_a_latin_document_do_not_raise_the_warning():
    assert not analysis.unsupported_script({}, {1: (None, "Facture N° AB-2040 " * 20 + "الواجب أداؤه")}, {})


def test_images_are_checked_only_when_the_reading_is_incomplete(monkeypatch):
    calls = []
    monkeypatch.setattr(representation, "detect_script", lambda image: calls.append(image) or "Arabic")
    images = {1: Image.new("L", (10, 10), 255)}
    monkeypatch.setattr(analysis, "insufficient", lambda fields: False)
    assert not analysis.unsupported_script({}, {}, images) and calls == []
    monkeypatch.setattr(analysis, "insufficient", lambda fields: True)
    assert analysis.unsupported_script({}, {}, images)
