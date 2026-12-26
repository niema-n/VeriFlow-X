"""P7.B19–B31 : persistance, métadonnées, géométrie des preuves, réextraction, export et droits."""

import math
from decimal import Decimal

import numpy as np
import pymupdf
import pytest
from PIL import Image

from backend.app.models.extraction_result import ExtractionResult
from backend.app.models.invoice import Invoice
from backend.app.models.invoice_correction import InvoiceCorrection
from backend.app.security import rbac
from backend.app.services import document_analysis_service as analysis
from backend.app.services import document_representation as representation
from backend.app.services import extraction_run_service as runs
from backend.app.services import ocr_engine_service
from tests.test_p7_extraction import BASE, TABLE, invoice_pdf, p7, page_of, upload  # noqa: F401


def png(tmp_path, name="scan.png"):
    path = tmp_path / name
    Image.new("RGB", (400, 500), "white").save(path)
    return path.read_bytes()


@pytest.fixture
def engines(monkeypatch):
    """Moteurs simulés : les appels sont comptés, les coordonnées restent réalistes."""
    calls = []

    def fake(engine):
        def read(image, number, **_):
            calls.append(engine)
            page = page_of(TABLE, conf=0.96, method=engine)
            return {**page, "number": number, "engine_version": f"{engine}-test",
                    "timings": {"ocr_ms": 5}, "transform": {}}

        return read

    monkeypatch.setattr(representation, "tesseract_page", fake("tesseract"))
    monkeypatch.setattr(representation, "easyocr_page", fake("easyocr"))
    monkeypatch.setattr(ocr_engine_service, "tesseract_version", lambda: "tesseract 5 (test)")
    monkeypatch.setenv("OCR_ENGINE_POLICY", "hybrid")
    return calls


def analyzed(client, content, **upload_options):
    identifier = upload(client, content, **upload_options)
    assert client.post(f"{BASE}/{identifier}/analyze-and-save").status_code == 200
    return identifier


def test_text_and_metadata_are_persisted_and_read_without_ocr(client, p7, engines, tmp_path, monkeypatch):
    identifier = analyzed(client, png(tmp_path), name="scan.png", mime="image/png")
    before = list(engines)
    monkeypatch.setattr(analysis, "analyze", lambda *_a, **_k: pytest.fail("OCR relancé à la consultation"))
    body = client.get(f"{BASE}/{identifier}/text-provenance").json()
    assert engines == before and body["state"] == "ready"
    run = body["run"]
    assert "ZX-4471-B" in run["raw_text"] and run["normalized_text"] and run["metadata_available"]
    assert run["duration_ms"] >= 0 and run["run_id"] and len(run["document_sha256"]) == 64 and run["processed_at"]
    assert {"ocr_ms", "extraction_ms", "validation_ms"} <= set(run["timings"])
    page = run["pages"][0]
    assert page["engine"] == "tesseract" and page["engine_version"] == "tesseract-test"
    word = page["lines"][0][0]
    assert word["score"] == 0.96 and len(word["area"]) == 4 and all(0 <= value <= 1 for value in word["area"])
    states = {item["name"]: item for item in body["fields"]}
    assert states["total_ttc"]["state"] == "corroborated" and states["total_ttc"]["evidence"]["value_area"]
    assert states["invoice_number"]["state"] == "extracted"


def test_historical_row_keeps_its_text_and_declares_missing_metadata(client, isolated_app):
    identifier = upload(client, invoice_pdf())
    with isolated_app["sessions"]() as db:
        db.add(ExtractionResult(document_id=identifier, extraction_method="hybrid", extracted_text="Ancien texte é",
                                extracted_fields={"total_ttc": None}, warnings=[]))
        db.commit()
    body = client.get(f"{BASE}/{identifier}/text-provenance").json()
    assert body["state"] == "ready" and body["run"]["raw_text"] == "Ancien texte é"
    assert body["run"]["metadata_available"] is False and body["run"]["duration_ms"] is None
    assert body["run"]["normalized_text"] is None and body["run"]["pages"] == []


def test_states_distinguish_never_analyzed_empty_and_foreign_run(client, p7, isolated_app):
    identifier = upload(client, invoice_pdf())
    assert client.get(f"{BASE}/{identifier}/text-provenance").json()["state"] == "not_run"
    with isolated_app["sessions"]() as db:
        db.add(ExtractionResult(document_id=identifier, extraction_method="hybrid", extracted_text="",
                                extracted_fields={}, warnings=[]))
        db.commit()
    assert client.get(f"{BASE}/{identifier}/text-provenance").json()["state"] == "empty"
    assert client.get(f"{BASE}/{identifier}/text-provenance?run_id=99999").status_code == 404
    assert client.get(f"{BASE}/{identifier}/text-provenance/export").status_code == 404


def test_text_export_is_utf8_and_separates_raw_from_normalized(client, p7, isolated_app):
    identifier = analyzed(client, invoice_pdf())
    for variant in ("raw", "normalized"):
        response = client.get(f"{BASE}/{identifier}/text-provenance/export?variant={variant}")
        assert response.status_code == 200
        assert response.headers["content-type"] == "text/plain; charset=utf-8"
        assert f"-{variant}.txt" in response.headers["content-disposition"]
        assert "ZX-4471-B" in response.content.decode("utf-8")


def test_reextraction_is_kept_apart_and_never_touches_a_corrected_invoice(client, p7, engines, tmp_path,
                                                                          isolated_app):
    identifier = analyzed(client, png(tmp_path), name="scan.png", mime="image/png")
    with isolated_app["sessions"]() as db:
        invoice = db.query(Invoice).filter_by(document_id=identifier).one()
        invoice.total_ttc = Decimal("150.00")
        db.add(InvoiceCorrection(invoice_id=invoice.id, field_name="total_ttc", old_value="144.00",
                                 new_value="150.00", reason="relu"))
        db.commit()
    reference = client.get(f"{BASE}/{identifier}/text-provenance").json()
    response = client.post(f"{BASE}/{identifier}/reextract?engine=easyocr")
    assert response.status_code == 202 and response.json()["invoice_modified"] is False
    assert engines[-1] == "easyocr"
    after = client.get(f"{BASE}/{identifier}/text-provenance").json()
    assert after["run"]["id"] == reference["run"]["id"]  # la référence reste l'analyse
    assert [item["kind"] for item in after["history"]] == ["reextraction", "analysis"]
    total = next(item for item in after["fields"] if item["name"] == "total_ttc")
    assert total["state"] == "corrected" and total["value"] == "150.00" and total["extracted_value"] == "144.00"
    attempt = client.get(f"{BASE}/{identifier}/text-provenance?run_id={response.json()['run_id']}").json()
    assert attempt["run"]["pages"][0]["engine"] == "easyocr" and attempt["run"]["requested_engine"] == "easyocr"
    assert client.get(f"{BASE}/{identifier}/saved-fields").json()["total_ttc"].startswith("150")
    from backend.app.services.export_service import build_records
    from backend.app.services.invoice_validation_service import unresolved_extraction_warnings

    with isolated_app["sessions"]() as db:  # export et approbation ignorent l'essai
        assert build_records(db)[0]["provenance"]["extraction_method"] == "hybrid"
        invoice = db.query(Invoice).filter_by(document_id=identifier).one()
        assert not any("subtotal" in item for item in unresolved_extraction_warnings(db, invoice))


def test_failed_reextraction_is_recorded_and_shown_as_a_failure(client, p7, engines, tmp_path, monkeypatch):
    identifier = analyzed(client, png(tmp_path), name="scan.png", mime="image/png")

    def broken(*_args, **_kwargs):
        raise RuntimeError("panne interne")

    monkeypatch.setattr(representation, "easyocr_page", broken)
    response = client.post(f"{BASE}/{identifier}/reextract?engine=easyocr")
    assert response.status_code == 202 and response.json()["status"] == "running"
    shown = client.get(f"{BASE}/{identifier}/text-provenance?run_id={response.json()['run_id']}").json()
    assert shown["state"] == "failed" and shown["run"]["error"] == "RuntimeError" and "panne" not in str(shown)


def test_a_running_reextraction_blocks_a_second_one_and_is_shown_as_processing(client, p7, engines, tmp_path,
                                                                             monkeypatch):
    identifier = analyzed(client, png(tmp_path), name="scan.png", mime="image/png")
    monkeypatch.setattr(runs, "finish_reextraction", lambda *_: None)  # calcul jamais terminé
    first = client.post(f"{BASE}/{identifier}/reextract?engine=easyocr").json()
    assert client.post(f"{BASE}/{identifier}/reextract?engine=easyocr").status_code == 409
    shown = client.get(f"{BASE}/{identifier}/text-provenance?run_id={first['run_id']}").json()
    assert shown["state"] == "processing" and shown["run"]["status"] == "running"


def test_reextraction_refuses_a_native_pdf_and_an_unknown_engine(client):
    identifier = upload(client, invoice_pdf())
    refused = client.post(f"{BASE}/{identifier}/reextract?engine=easyocr")
    assert refused.status_code == 422 and "natif" in refused.json()["detail"]
    assert client.post(f"{BASE}/{identifier}/reextract?engine=autre").status_code == 422


def test_new_routes_are_classified_by_role():
    for method, path, permission in (("GET", "/documents/1/text-provenance", "documents:read"),
                                     ("GET", "/documents/1/text-provenance/export", "documents:read"),
                                     ("POST", "/documents/1/reextract", "documents:ocr")):
        assert rbac.classify(method, path)[1] == permission
    assert rbac.allowed("auditor", "documents:read") and not rbac.allowed("auditor", "documents:ocr")
    assert rbac.allowed("operator", "documents:ocr") and not rbac.allowed("validator", "documents:ocr")


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize("angle", [0.0, 6.0])
def test_word_area_returns_to_the_original_image(rotation, angle):
    """Un repère dessiné sur l'original, passé par la préparation réelle, doit retrouver sa place."""
    original = Image.new("L", (600, 800), 255)
    original.paste(0, (100, 200, 140, 230))
    turned = original.rotate(-rotation, expand=True, fillcolor=255)
    if angle:
        from backend.app.services.image_preprocessing_service import deskew

        turned = deskew(turned, angle).convert("L")
    scale = 1.5
    prepared = turned.resize((round(turned.width * scale), round(turned.height * scale)))
    ys, xs = np.nonzero(np.array(prepared) < 128)
    page = {"method": "tesseract", "width": prepared.width, "height": prepared.height,
            "turned_size": [turned.width, turned.height],
            "transform": {"rotation_deg": rotation, "deskew_deg": angle}}
    area = representation.to_source(page, [xs.min(), ys.min(), xs.max() + 1, ys.max() + 1])
    center = ((area[0] + area[2]) / 2 * 600, (area[1] + area[3]) / 2 * 800)
    assert math.dist(center, (120, 215)) < 4


def test_rotated_native_page_area_follows_the_displayed_page():
    with pymupdf.open() as pdf:
        sheet = pdf.new_page(width=600, height=800)
        sheet.insert_text((50, 100), "Repere")
        sheet.set_rotation(90)
        page = representation.native_page(sheet, 1)
    x0, y0, x1, y1 = representation.to_source(page, page["lines"][0][0]["box"])
    assert x0 > 0.8 and y0 < 0.2  # en haut à droite une fois la page pivotée de 90°


def test_field_state_vocabulary():
    assert runs.field_state({"status": "withheld", "reasons": ["extractors_disagree"]}, None, None) == "ambiguous"
    assert runs.field_state({"status": "withheld", "reasons": ["implausible_date"]}, None, None) == "invalid"
    assert runs.field_state({"status": "withheld", "reasons": ["ocr_low_confidence"]}, None, None) == "unreliable"
    assert runs.field_state({"status": "unverified", "reasons": ["not_corroborated"]}, "1", None) == "unreliable"
    assert runs.field_state(None, None, None) == "absent"
