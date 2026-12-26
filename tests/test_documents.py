import io
import re
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pymupdf
import pytest
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.api.routes import documents
from backend.app.models.document import Document
from backend.app.services import document_file_service, ocr_service


BASE_URL = "/api/v1/documents"
NATIVE_TEXT = "Facture numerique Atlas Fournitures - Total 120 MAD - Livraison Casablanca"


def image_bytes(fmt="PNG", size=(120, 60)):
    with Image.new("RGB", size, "white") as image:
        output = io.BytesIO()
        image.save(output, format=fmt)
        return output.getvalue()


def pdf_bytes(mixed=False, text=NATIVE_TEXT):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        if text:
            page.insert_text((40, 60), text)
        if mixed:
            page = pdf.new_page()
            page.insert_image(page.rect, stream=image_bytes())
        return pdf.tobytes()


def upload(client, name, content, mime="application/octet-stream", supplier=" Atlas "):
    return client.post(
        f"{BASE_URL}/upload",
        files={"file": (name, content, mime)},
        data={"document_type": "invoice", "supplier": supplier},
    )


def assert_empty(isolated_app):
    assert list(isolated_app["storage"].iterdir()) == []
    with isolated_app["sessions"]() as session:
        assert session.scalar(select(func.count()).select_from(Document)) == 0


@pytest.mark.parametrize("extension,fmt,mime", [
    (".pdf", None, "application/pdf"),
    (".png", "PNG", "image/png"),
    (".jpg", "JPEG", "image/jpeg"),
    (".jpeg", "JPEG", "image/jpeg"),
    (".PNG", "PNG", "image/png"),
])
def test_upload_metadata_download(client, isolated_app, extension, fmt, mime):
    content = image_bytes(fmt) if fmt else pdf_bytes()
    response = upload(client, "invoice" + extension, content)
    assert response.status_code == 201, response.text
    data = response.json()
    assert re.fullmatch(r"[0-9a-f]{32}" + re.escape(extension.lower()), data["filename"])
    assert data["supplier"] == "Atlas"
    assert data["status"] == "registered"
    assert (isolated_app["storage"] / data["filename"]).read_bytes() == content
    with isolated_app["sessions"]() as session:
        assert session.get(Document, data["id"]).filename == data["filename"]
    # Cette route doit renvoyer les métadonnées sans déclencher d'extraction.
    metadata = client.get(f"{BASE_URL}/{data['id']}")
    assert metadata.status_code == 200
    assert metadata.json() == data
    isolated_app["getter"].assert_not_called()
    download = client.get(f"{BASE_URL}/{data['id']}/download")
    assert download.status_code == 200
    assert download.content == content
    assert download.headers["content-type"] == mime
    assert data["filename"] in download.headers["content-disposition"]


@pytest.mark.parametrize("name,content", [
    ("test.txt", b"text"),
    ("test.pdf", b""),
    ("test.png", b""),
    ("test.jpg", b"not a JPEG"),
    ("test.pdf", b"%PDF-1.7\ninvalid contents\n%%EOF"),
    ("test.pdf", b"not a PDF"),
    ("test.jpg", image_bytes("PNG")),
    ("test.png", image_bytes("JPEG")),
    ("test.png", image_bytes("PNG")[:40]),
    ("test.jpg", image_bytes("JPEG")[:-30]),
    ("test.png.exe", image_bytes("PNG")),
])
def test_reject_invalid_files(client, isolated_app, name, content):
    response = upload(client, name, content, "application/pdf")
    assert response.status_code == 400, response.text
    assert str(isolated_app["storage"]) not in response.text
    assert_empty(isolated_app)


def test_reject_oversized_upload(client, isolated_app):
    response = upload(client, "large.pdf", b"%PDF-" + b"x" * documents.MAX_FILE_SIZE)
    assert response.status_code == 413
    assert_empty(isolated_app)


@pytest.mark.parametrize("setting,value", [("MAX_IMAGE_DIMENSION", 100), ("MAX_IMAGE_PIXELS", 100)])
def test_reject_large_dimensions(client, isolated_app, monkeypatch, setting, value):
    monkeypatch.setattr(document_file_service, setting, value)
    assert upload(client, "large.png", image_bytes()).status_code == 400
    assert_empty(isolated_app)


@pytest.mark.parametrize("supplier", ["   ", "x" * 201])
def test_invalid_supplier(client, isolated_app, supplier):
    assert upload(client, "test.png", image_bytes(), supplier=supplier).status_code == 422
    assert_empty(isolated_app)


@pytest.mark.parametrize("extension,fmt", [(".png", "PNG"), (".jpg", "JPEG"), (".jpeg", "JPEG")])
@pytest.mark.parametrize("endpoint", ["extract", "ocr"])
def test_image_extraction(client, isolated_app, extension, fmt, endpoint):
    data = upload(client, "invoice" + extension, image_bytes(fmt)).json()
    response = client.get(f"{BASE_URL}/{data['id']}/{endpoint}")
    assert response.status_code == 200, response.text
    result = response.json()["extraction"]
    assert result["page_count"] == 1
    assert result["text"] == "Facture reconnue\nTotal : 120 MAD"
    assert result["pages"] == [{"page_number": 1, "method": "easyocr", "text": result["text"]}]
    if endpoint == "extract":
        assert result["ocr_pages"] == 1
        assert result["extraction_mode"] == "hybrid"
    else:
        assert result["method"] == "easyocr"
    isolated_app["reader"].readtext.assert_called_once()
    args, kwargs = isolated_app["reader"].readtext.call_args
    assert args[0].shape == (60, 120, 3)
    assert kwargs == {"detail": 0, "paragraph": True}


def test_hybrid_pdf_page_selection(client, isolated_app):
    data = upload(client, "mixed.pdf", pdf_bytes(mixed=True)).json()
    response = client.get(f"{BASE_URL}/{data['id']}/extract")
    assert response.status_code == 200, response.text
    result = response.json()["extraction"]
    assert result["page_count"] == 2
    assert result["ocr_pages"] == 1
    assert [p["method"] for p in result["pages"]] == ["pymupdf", "easyocr"]
    assert [p["page_number"] for p in result["pages"]] == [1, 2]
    assert NATIVE_TEXT in result["text"]
    isolated_app["reader"].readtext.assert_called_once()


def test_spatial_ocr_aligns_skewed_rows_and_preserves_original_polygons(tmp_path, isolated_app):
    from backend.app.services.field_extraction_service import extract_invoice_fields
    from backend.app.services.field_verification_service import verify_extraction_fields
    from backend.app.services.hybrid_extraction_service import extract_hybrid_document

    def block(x, y, width, text, confidence=.98):
        points = [(px, py + .05 * px) for px, py in
                  ((x, y), (x + width, y), (x + width, y + 11), (x, y + 11))]
        return points, text, confidence

    detections = [block(230, 30, 52, "REF-42"), block(100, 51, 68, "PO: X-123"),
                  block(20, 30, 68, "Invoice No:")]
    reader = isolated_app["reader"]
    reader.readtext.return_value = detections
    path = tmp_path / "page.png"
    path.write_bytes(image_bytes(size=(2000, 1000)))
    output = extract_hybrid_document(path, ocr_layout="spatial_scaled")
    args, kwargs = reader.readtext.call_args
    assert args[0].shape == (625, 1250, 3)
    assert kwargs == {"detail": 1, "paragraph": False}
    assert output["text"] == "Invoice No: REF-42\nPO: X-123"
    fields = verify_extraction_fields(extract_invoice_fields(output["text"]), output)
    assert fields["invoice_number"] == "REF-42"
    source = fields["verification"]["fields"]["invoice_number"]["evidence"]["candidates"][0]
    assert source["value_blocks"][1]["polygon"][0][0] == pytest.approx(368)

    reader.readtext.return_value = [block(60, 30, 68, "Invoice No:"), block(230, 51, 52, "REF-42", .49)]
    output = extract_hybrid_document(path, ocr_layout="spatial")
    guarded = verify_extraction_fields(extract_invoice_fields(output["text"]), output)
    assert guarded["invoice_number"] is None
    assert guarded["verification"]["fields"]["invoice_number"]["reasons"] == [
        "ocr_reference_alignment_or_confidence",
    ]


@pytest.mark.parametrize("text", [NATIVE_TEXT, "Total 120 MAD"])
def test_digital_pdf_does_not_load_ocr(client, isolated_app, text):
    data = upload(client, "digital.pdf", pdf_bytes(text=text)).json()
    result = client.get(f"{BASE_URL}/{data['id']}/extract").json()["extraction"]
    assert result["ocr_pages"] == 0
    assert result["text"] == text
    isolated_app["getter"].assert_not_called()


def test_text_pdf_and_image_contract(client, isolated_app):
    data = upload(client, "digital.pdf", pdf_bytes()).json()
    result = client.get(f"{BASE_URL}/{data['id']}/text").json()["extraction"]
    assert result["text"] == NATIVE_TEXT
    assert result["requires_ocr"] is False
    data = upload(client, "scan.pdf", pdf_bytes(text="")).json()
    result = client.get(f"{BASE_URL}/{data['id']}/text").json()["extraction"]
    assert result["requires_ocr"] is True
    data = upload(client, "image.png", image_bytes()).json()
    assert client.get(f"{BASE_URL}/{data['id']}/text").status_code == 415
    isolated_app["getter"].assert_not_called()


def test_forced_pdf_ocr(client, isolated_app):
    data = upload(client, "digital.pdf", pdf_bytes()).json()
    result = client.get(f"{BASE_URL}/{data['id']}/ocr").json()["extraction"]
    assert result["method"] == "easyocr"
    assert result["page_count"] == 1
    isolated_app["reader"].readtext.assert_called_once()


@pytest.mark.parametrize("endpoint", ["", "/download", "/extract", "/text", "/ocr"])
def test_missing_document(client, endpoint):
    assert client.get(f"{BASE_URL}/99999{endpoint}").status_code == 404


@pytest.mark.parametrize("endpoint", ["download", "extract", "text", "ocr"])
def test_missing_file(client, isolated_app, endpoint):
    data = upload(client, "test.pdf", pdf_bytes()).json()
    (isolated_app["storage"] / data["filename"]).unlink()
    assert client.get(f"{BASE_URL}/{data['id']}/{endpoint}").status_code == 404
    assert client.get(f"{BASE_URL}/{data['id']}").status_code == 200


@pytest.mark.parametrize("operation", ["flush", "refresh", "commit"])
def test_database_failure_cleans_file(client, isolated_app, monkeypatch, operation):
    with monkeypatch.context() as patch:
        patch.setattr(Session, operation, Mock(side_effect=SQLAlchemyError("private connection/path")))
        response = upload(client, "test.png", image_bytes())
    assert response.status_code == 500
    assert response.json() == {"detail": "Impossible d'enregistrer le document."}
    assert_empty(isolated_app)


def test_storage_failure_is_sanitized(client, isolated_app, monkeypatch):
    original_open = Path.open

    def fail_write(path, mode="r", *args, **kwargs):
        if mode == "xb":
            raise PermissionError("private storage path")
        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_write)
    response = upload(client, "test.png", image_bytes())
    assert response.status_code == 500
    assert "private" not in response.text
    assert_empty(isolated_app)


@pytest.mark.parametrize("endpoint", ["extract", "ocr"])
def test_ocr_failure_is_sanitized(client, isolated_app, endpoint):
    data = upload(client, "image.png", image_bytes()).json()
    isolated_app["reader"].readtext.side_effect = RuntimeError("private model path")
    response = client.get(f"{BASE_URL}/{data['id']}/{endpoint}")
    assert response.status_code == 422
    assert "private" not in response.text
    assert (isolated_app["storage"] / data["filename"]).exists()


@pytest.mark.parametrize("name", ["../../invoice.png", "C:\\private\\invoice.png"])
def test_upload_filename_cannot_escape_storage(client, isolated_app, name):
    data = upload(client, name, image_bytes()).json()
    assert re.fullmatch(r"[0-9a-f]{32}\.png", data["filename"])
    assert len(list(isolated_app["storage"].iterdir())) == 1


@pytest.mark.parametrize("name", ["../secret.pdf", "C:\\private\\secret.pdf", "x.pdf"])
def test_metadata_filename_cannot_escape_storage(client, name):
    response = client.post(f"{BASE_URL}/", json={
        "filename": name, "document_type": "invoice", "supplier": "Atlas",
    })
    assert response.status_code == 201
    document_id = response.json()["id"]
    for endpoint in ("download", "extract", "text", "ocr"):
        assert client.get(f"{BASE_URL}/{document_id}/{endpoint}").status_code == 404


def test_legacy_uuid_pdf_remains_accessible(client, isolated_app):
    name = "a" * 32 + ".pdf"
    content = pdf_bytes()
    (isolated_app["storage"] / name).write_bytes(content)
    with isolated_app["sessions"]() as session:
        record = Document(filename=name, document_type="invoice", supplier="Legacy")
        session.add(record)
        session.commit()
        document_id = record.id
    assert client.get(f"{BASE_URL}/{document_id}").json()["supplier"] == "Legacy"
    assert client.get(f"{BASE_URL}/{document_id}/download").content == content
    assert client.get(f"{BASE_URL}/{document_id}/extract").status_code == 200


def test_reject_encrypted_pdf(client, isolated_app):
    with pymupdf.open(stream=pdf_bytes(), filetype="pdf") as pdf:
        content = pdf.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="reader")
    assert upload(client, "locked.pdf", content).status_code == 400
    assert_empty(isolated_app)


@pytest.mark.parametrize("active_content", ["javascript", "attachment"])
def test_reject_active_pdf(client, isolated_app, active_content):
    with pymupdf.open(stream=pdf_bytes(), filetype="pdf") as pdf:
        if active_content == "attachment":
            pdf.embfile_add("payload.txt", b"payload")
        else:
            xref = pdf.get_new_xref()
            pdf.update_object(xref, r"<< /S /JavaScript /JS (app.alert\(1\)) >>")
            pdf.xref_set_key(pdf.pdf_catalog(), "OpenAction", f"{xref} 0 R")
        content = pdf.tobytes()
    assert upload(client, "active.pdf", content).status_code == 400
    assert_empty(isolated_app)


def test_ocr_is_lazy_and_reader_is_reused():
    # Processus neuf, module EasyOCR factice : aucun import torch ni téléchargement.
    code = '''
import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock
from backend.app.main import app
from backend.app.services import ocr_service
assert "easyocr" not in sys.modules
assert "torch" not in sys.modules
factory = Mock(return_value=object())
sys.modules["easyocr"] = SimpleNamespace(Reader=factory)
with ThreadPoolExecutor(max_workers=4) as pool:
    readers = list(pool.map(lambda _: ocr_service.get_ocr_reader(), range(8)))
assert all(reader is readers[0] for reader in readers)
factory.assert_called_once_with(["fr", "en"], gpu=False)
'''
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
