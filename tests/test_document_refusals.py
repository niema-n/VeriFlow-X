"""DOC.11 — refus de sécurité, fichiers corrompus, formats et tailles interdits, échecs et délais OCR, relances.

Un refus à la réception ne crée ni document ni travail et n'est jamais relançable ; un échec technique est réessayé
sans dupliquer quoi que ce soit."""

import io
import subprocess
from datetime import datetime, timezone

import pymupdf
import pytest
from PIL import Image
from sqlalchemy import func, select

from backend.app.models import Document, Invoice
from backend.app.models.ingestion_job import IngestionJob
from backend.app.services import document_file_service
from backend.app.services import ingestion_worker as worker
from tests.test_ingestion_batches import PREFIX, counts, file_part, submit
from tests.test_ingestion_worker import assert_single_invoice, enqueue, invoice_pdf, make_due, run, status


def _pdf(*, attachment=False, script=False, password=False):
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((50, 50), "Facture")
        if attachment:
            pdf.embfile_add("note.txt", b"cachee")
        if script:
            pdf.xref_set_key(pdf.pdf_catalog(), "OpenAction", "<</S/JavaScript/JS(app.alert\\(1\\))>>")
        if password:
            return pdf.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="secret")
        return pdf.tobytes()


def _png(width=40, height=40):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, "PNG")
    return buffer.getvalue()


REFUSALS = [
    ("piece-jointe.pdf", _pdf(attachment=True), "pièces jointes"),
    ("script.pdf", _pdf(script=True), "Contenu actif"),
    ("protege.pdf", _pdf(password=True), "protégé par mot de passe"),
    ("corrompu.pdf", b"%PDF-1.7\n ceci n'est pas un PDF", "corrompu"),
    ("tronque.png", _png()[:40], "Image invalide ou corrompue"),
    ("deguise.pdf", _png(), "Signature PDF invalide"),
    ("deguise.png", _pdf(), "Image invalide"),
    ("programme.exe", b"MZ\x90\x00", "Seuls les fichiers PDF"),
    ("notes.txt", b"bonjour", "Seuls les fichiers PDF"),
    ("vide.pdf", b"", "vide"),
]


@pytest.mark.parametrize("name,contents,message", REFUSALS, ids=[r[0] for r in REFUSALS])
def test_refused_file_creates_nothing_and_cannot_be_retried(client, isolated_app, name, contents, message):
    response = submit(client, [file_part(name, contents)])
    assert response.status_code == 422, response.text
    batch = response.json()
    assert (batch["job_count"], batch["counts"]["failed"], batch["total"]) == (0, 1, 1)
    item, = client.get(f"{PREFIX}/{batch['id']}/items").json()["items"]
    assert message in item["error"] and item["job_id"] is None and item["attempts"] == 0
    assert client.post(f"{PREFIX}/{batch['id']}/retry", json={}).json()["requeued"] == []
    assert counts(isolated_app["sessions"])[1:3] == (0, 0)  # ni document ni travail
    assert not list(isolated_app["storage"].rglob("*.*"))


def test_size_and_dimension_limits(client, isolated_app, monkeypatch):
    monkeypatch.setattr(document_file_service, "MAX_FILE_SIZE", len(invoice_pdf()))
    monkeypatch.setattr(document_file_service, "MAX_IMAGE_DIMENSION", 100)
    batch = submit(client, [file_part("ok.pdf", invoice_pdf()), file_part("lourd.pdf", invoice_pdf() + b"x"),
                            file_part("immense.png", _png(101, 10))]).json()
    errors = [item.get("error") for item in client.get(f"{PREFIX}/{batch['id']}/items").json()["items"]]
    assert batch["job_count"] == 1 and errors[0] is None
    assert "dépasse 10 Mo" in errors[1] and "Dimensions" in errors[2]


@pytest.mark.parametrize("failure", [RuntimeError("moteur OCR en panne"),
                                     subprocess.TimeoutExpired(cmd="tesseract", timeout=60)],
                         ids=["echec-ocr", "delai-depasse"])
def test_technical_failure_is_retried_then_reported_without_duplication(client, isolated_app, monkeypatch, failure):
    sessions, storage = isolated_app["sessions"], isolated_app["storage"]
    job = enqueue(sessions, storage)

    def broken(_path):
        raise failure

    with monkeypatch.context() as patch:
        patch.setattr(worker, "extract_hybrid_document", broken)
        for attempt in (1, 2, 3):
            assert run(sessions, storage) is True
            state = status(sessions, job.id)
            assert state.attempts == attempt and state.error == "Échec technique de l'extraction."  # aucun détail interne
            if attempt < 3:
                assert state.status == "pending" and state.next_attempt_at is not None  # affiché « nouvel essai »
                make_due(sessions, job.id, "next_attempt_at")
        assert status(sessions, job.id).status == "failed" and run(sessions, storage) is False
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Invoice)) == 0
        assert db.scalar(select(func.count()).select_from(Document)) == 1
        # relance humaine : le même travail repart, avec un budget neuf
        db.get(IngestionJob, job.id).status = "pending"
        db.get(IngestionJob, job.id).attempts = 0
        db.get(IngestionJob, job.id).next_attempt_at = datetime.now(timezone.utc)
        db.commit()
    assert run(sessions, storage) is True
    assert status(sessions, job.id).status == "succeeded"
    assert_single_invoice(sessions)
