import numpy as np
import pymupdf
import pytest
from PIL import Image, ImageDraw

from backend.app.services import image_preprocessing_service as prep


def text_page(width=900, height=1200, lines=28):
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    for i in range(lines):
        y = 80 + i * 36
        draw.rectangle([90, y, 90 + 520 + (i * 37) % 200, y + 14], fill="black")
    return image


def gray(image):
    return np.array(image.convert("L"))


def test_scale_is_150_dpi_and_a4_page_has_the_expected_size():
    assert prep.render_scale(595.28, 841.89) == pytest.approx(150 / 72)
    document = pymupdf.open()
    page = document.new_page(width=595.28, height=841.89)
    page.insert_text((72, 100), "Facture 2026-001")
    image = prep.render_pdf_page(page)
    assert abs(image.size[0] - 1240) <= 1 and abs(image.size[1] - 1754) <= 1  # A4 à 150 DPI
    assert abs(prep.render_pdf_page(page, 300).size[0] - 2480) <= 1


def test_render_scale_is_capped_for_huge_pages():
    assert prep.render_scale(20000, 20000) < 150 / 72


def test_render_scale_rejects_invalid_pages():
    with pytest.raises(ValueError):
        prep.render_scale(0, 100)
    with pytest.raises(ValueError):
        prep.render_scale(float("nan"), 100)


@pytest.mark.parametrize("tilt", [-8.0, -3.0, 2.0, 5.0, 11.0])
def test_estimate_skew_recovers_the_tilt(tilt):
    straight = text_page()
    tilted = straight.rotate(-tilt, resample=Image.BICUBIC, fillcolor="white")  # PIL: positif = anti-horaire
    angle, confidence = prep.estimate_skew(gray(tilted))
    assert abs(angle - tilt) < 0.7
    assert confidence > prep.MIN_SKEW_CONFIDENCE


def test_deskew_brings_the_text_back_to_horizontal():
    tilted = text_page().rotate(-4.0, resample=Image.BICUBIC, fillcolor="white")
    out, report = prep.preprocess(tilted, do_enhance=False)
    assert report["deskewed"]
    residual, _ = prep.estimate_skew(gray(out))
    assert abs(residual) < 0.6


def test_straight_pages_are_left_untouched():
    straight = text_page()
    out, report = prep.preprocess(straight)
    assert not report["deskewed"] and not report["enhanced"]
    assert np.array_equal(np.array(out), np.array(straight))


def test_blank_page_does_not_crash():
    out, report = prep.preprocess(Image.new("RGB", (400, 500), "white"))
    assert out.size == (400, 500) and not report["deskewed"]


def test_low_contrast_page_is_enhanced_and_gains_contrast():
    dull = text_page().point(lambda v: 150 + v // 8)  # texte et fond proches
    out, report = prep.preprocess(dull, do_deskew=False)
    assert report["enhanced"]
    assert report["contrast"] < prep.LOW_CONTRAST
    assert prep.quality_metrics(gray(out))["contrast"] > report["contrast"]


def test_sharp_high_contrast_page_is_not_enhanced():
    _, report = prep.preprocess(text_page(), do_deskew=False)
    assert not report["enhanced"]


def test_sparse_text_on_white_is_not_mistaken_for_low_contrast():
    """Régression P1.8 : l'écart-type global d'une page claire à peu de texte déclenchait à tort l'amélioration."""
    sparse = Image.new("RGB", (1240, 1754), "white")
    ImageDraw.Draw(sparse).rectangle([100, 100, 700, 114], fill="black")
    out, report = prep.preprocess(sparse, do_deskew=False)
    assert report["contrast"] > 200 and not report["enhanced"]


def test_blurred_page_is_enhanced():
    from PIL import ImageFilter
    blurred = text_page().filter(ImageFilter.GaussianBlur(6))
    _, report = prep.preprocess(blurred, do_deskew=False)
    assert report["sharpness"] < prep.LOW_SHARPNESS and report["enhanced"]


def test_ocr_service_default_behaviour_is_unchanged():
    import inspect
    from backend.app.services import ocr_service

    source = inspect.getsource(ocr_service.extract_page_ocr)
    assert "2.0" in source and "image_preprocessing_service" not in inspect.getsource(ocr_service)


def test_denoise_reduces_noise_and_keeps_size():
    import cv2
    from backend.app.services import image_preprocessing_service as prep

    rng = np.random.default_rng(1)
    base = np.full((200, 300), 235, np.uint8)
    cv2.putText(base, "Total 120.00", (10, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.2, 20, 2)
    noisy = np.clip(base + rng.normal(0, 25, base.shape), 0, 255).astype(np.uint8)
    out = prep.denoise(Image.fromarray(noisy).convert("RGB"))
    assert out.size == (300, 200)
    assert prep.noise_level(np.array(out.convert("L"))) < prep.noise_level(noisy)


def test_binarize_adaptive_is_two_level_and_keeps_text():
    import cv2
    from backend.app.services import image_preprocessing_service as prep

    base = np.full((200, 300), 200, np.uint8)
    cv2.putText(base, "ABC", (10, 120), cv2.FONT_HERSHEY_SIMPLEX, 2.0, 40, 3)
    out = np.array(prep.binarize_adaptive(Image.fromarray(base).convert("RGB")).convert("L"))
    assert set(np.unique(out)) <= {0, 255}
    assert (out == 0).sum() > 100 and (out == 255).mean() > 0.8
