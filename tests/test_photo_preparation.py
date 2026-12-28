"""Photo à éclairage inégal : le texte n'est pas effacé, et une page illisible est relue avec un fond aplani."""

import numpy as np
from PIL import Image

from backend.app.services import document_representation as representation

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def tsv(*words):
    rows = [f"5\t1\t1\t1\t1\t{i}\t{20 + 90 * i}\t40\t80\t20\t{conf}\t{text}" for i, (text, conf) in enumerate(words, 1)]
    return "\n".join([HEADER, *rows])


def page(monkeypatch, *outputs):
    calls = []

    def run(image, arguments):
        calls.append(image)
        return outputs[min(len(calls), len(outputs)) - 1]

    monkeypatch.setattr(representation, "_run_tesseract", run)
    monkeypatch.setattr(representation.ocr_engine_service, "tesseract_version", lambda: "test")
    result = representation.tesseract_page(Image.new("L", (600, 800), 255), 1)
    return result, len(calls)


def test_a_readable_page_is_read_once_and_left_untouched(monkeypatch):
    result, reads = page(monkeypatch, tsv(("FACTURE", 95), ("Comptoir-des-Trois-Ports-et-de-la-Vallée", 93),
                                          ("Numéro-de-facture-AB-2040", 92)))
    assert reads == 1 and "illumination_corrected" not in result["transform"]


def test_an_unreadable_page_is_prepared_again_and_the_better_reading_kept(monkeypatch):
    result, reads = page(monkeypatch, tsv(("x#", 20)), tsv(("FACTURE", 95), ("AB-2040", 93)))
    assert reads >= 2 and result["transform"]["illumination_corrected"]
    assert representation.page_text(result) == "FACTURE AB-2040"


def test_a_worse_second_reading_is_discarded(monkeypatch):
    result, reads = page(monkeypatch, tsv(("Total", 40), ("120", 40)), tsv(("x", 10)))
    assert reads == 3 and "illumination_corrected" not in result["transform"]   # les deux préparations, écartées


def test_a_dark_side_of_the_page_is_never_erased_as_table_rules():
    array = np.full((900, 700), 235, np.uint8)
    array[:, 400:] = 140                                  # moitié à l'ombre (au-dessus du seuil des bandeaux foncés)
    for x in range(450, 600, 20):
        array[100:118, x:x + 4] = 20                      # des traits de lettres dans l'ombre
    prepared, transform = representation.prepare_image(Image.fromarray(array))
    scale = transform["scale"]
    assert not transform["rules_removed"] and np.array(prepared)[round(109 * scale), round(452 * scale)] < 90


def test_real_table_rules_are_still_removed():
    array = np.full((900, 700), 255, np.uint8)
    array[300:303, 50:650] = 0
    prepared, transform = representation.prepare_image(Image.fromarray(array))
    scale = transform["scale"]
    assert transform["rules_removed"] and np.array(prepared)[round(301 * scale), round(300 * scale)] == 255


def test_an_out_of_range_skew_is_measured_again_on_a_flat_background(monkeypatch):
    from backend.app.services import image_preprocessing_service as preprocessing

    answers = iter([(16.0, 3.0), (-6.0, 1.2)])
    monkeypatch.setattr(preprocessing, "estimate_skew", lambda _: next(answers))
    _, transform = representation.prepare_image(Image.new("L", (2400, 1700), 255))
    assert transform["deskew_deg"] == -6.0


def test_a_single_confident_word_is_not_a_read_page(monkeypatch):
    result, reads = page(monkeypatch, tsv(("FACTURE", 96)), tsv(("FACTURE", 95), ("AB-2040-du-Comptoir", 93)))
    assert reads >= 2 and representation.page_text(result).startswith("FACTURE AB-2040")
