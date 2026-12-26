import io

import pymupdf
import pytest
from PIL import Image, ImageDraw

from backend.app.services import hybrid_extraction_service, ocr_engine_service as engine, ocr_service


@pytest.fixture
def tesseract_present(monkeypatch):
    monkeypatch.setattr(engine, "tesseract_version", lambda: "tesseract 5.5.0")
    monkeypatch.setattr(engine, "recognize_tesseract", lambda image: "Facture TESSERACT\nTotal 10,00 EUR")


def scanned_pdf(tmp_path):
    image = Image.new("RGB", (800, 1000), "white")
    ImageDraw.Draw(image).rectangle([50, 50, 600, 80], fill="black")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=buffer.getvalue())
    path = tmp_path / "scan.pdf"
    document.save(path)
    return path


def test_policy_default_and_validation(monkeypatch):
    monkeypatch.delenv("OCR_ENGINE_POLICY", raising=False)
    assert engine.policy() == "hybrid"
    monkeypatch.setenv("OCR_ENGINE_POLICY", "nonsense")
    with pytest.raises(ValueError):
        engine.policy()


@pytest.mark.parametrize("policy,category,expected", [
    ("easyocr", "scanned_pdf_page", ("easyocr", "policy_easyocr")),
    ("hybrid", "scanned_pdf_page", ("tesseract", "category_qualified")),
    ("hybrid", "image", ("easyocr", "category_not_qualified")),
    ("hybrid", "unknown_category", ("easyocr", "category_not_qualified")),
    ("tesseract", "image", ("tesseract", "policy_tesseract")),
])
def test_engine_choice_matrix(monkeypatch, tesseract_present, policy, category, expected):
    monkeypatch.setenv("OCR_ENGINE_POLICY", policy)
    assert engine.choose_engine(category) == expected


def test_missing_tesseract_falls_back_to_easyocr_with_a_reason(monkeypatch):
    monkeypatch.setenv("OCR_ENGINE_POLICY", "hybrid")
    monkeypatch.setattr(engine, "tesseract_version", lambda: None)
    assert engine.choose_engine("scanned_pdf_page") == ("easyocr", "tesseract_unavailable_fallback")


def test_tesseract_failure_falls_back_and_is_traced(monkeypatch, tesseract_present):
    monkeypatch.setenv("OCR_ENGINE_POLICY", "hybrid")
    monkeypatch.setattr(engine, "recognize_tesseract", lambda image: (_ for _ in ()).throw(engine.TesseractUnavailable("boom")))
    monkeypatch.setattr(ocr_service, "recognize_image", lambda image: "texte easyocr")
    text = ocr_service.recognize_routed(Image.new("RGB", (10, 10)), "scanned_pdf_page")
    trace = ocr_service.last_trace()
    assert text == "texte easyocr"
    assert trace["ocr_engine"] == "easyocr" and trace["ocr_engine_reason"].startswith("tesseract_failed_fallback")


def test_scanned_pdf_page_uses_tesseract_and_records_the_trace(monkeypatch, tmp_path, tesseract_present):
    monkeypatch.setenv("OCR_ENGINE_POLICY", "hybrid")
    result = hybrid_extraction_service.extract_hybrid_pdf(scanned_pdf(tmp_path))
    page = result["pages"][0]
    assert page["method"] == "tesseract" and "TESSERACT" in page["text"]
    assert page["ocr_engine_reason"] == "category_qualified" and page["ocr_policy"] == "hybrid" and page["ocr_engine_version"] == "tesseract 5.5.0"


def test_native_pdf_stays_on_pymupdf_without_any_ocr_trace(monkeypatch, tmp_path, tesseract_present):
    monkeypatch.setenv("OCR_ENGINE_POLICY", "hybrid")
    document = pymupdf.open()
    document.new_page().insert_text((72, 100), "Facture native FR-2026-001 avec assez de texte pour ne pas passer par OCR.")
    path = tmp_path / "native.pdf"
    document.save(path)
    page = hybrid_extraction_service.extract_hybrid_pdf(path)["pages"][0]
    assert page["method"] == "pymupdf" and "ocr_engine" not in page


def test_contextual_layout_mode_keeps_easyocr(monkeypatch, tmp_path, tesseract_present):
    monkeypatch.setenv("OCR_ENGINE_POLICY", "hybrid")
    monkeypatch.setattr(ocr_service, "extract_page_ocr", lambda page, spatial=False: ("texte", [], 842.0) if spatial else "texte")
    page = hybrid_extraction_service.extract_hybrid_pdf(scanned_pdf(tmp_path), contextual=True)["pages"][0]
    assert page["method"] == "easyocr" and "ocr_engine" not in page  # contrat historique : pas de trace sans écart


def test_image_documents_stay_on_easyocr(monkeypatch, tmp_path, tesseract_present):
    monkeypatch.setenv("OCR_ENGINE_POLICY", "hybrid")
    monkeypatch.setattr(ocr_service, "recognize_image", lambda image: "photo")
    path = tmp_path / "photo.png"
    Image.new("RGB", (200, 100), "white").save(path)
    page = ocr_service.extract_image_text(path)["pages"][0]
    assert page == {"page_number": 1, "method": "easyocr", "text": "photo"}  # contrat d'API validé inchangé


def test_command_injection_through_settings_is_refused(monkeypatch):
    monkeypatch.setattr(engine, "tesseract_command", lambda: "tesseract")
    monkeypatch.setenv("TESSERACT_LANGS", "fra; rm -rf /")
    with pytest.raises(ValueError):
        engine.recognize_tesseract(Image.new("RGB", (5, 5)))
