from datetime import datetime, timedelta, timezone
from hashlib import sha256
from threading import Event
from uuid import uuid4

import pymupdf
import pytest
from sqlalchemy import func, select, update

from backend.app.models import Document, ExtractionResult, IngestionJob, Invoice, InvoiceValidationEvent
from backend.app.services import ingestion_job_service as jobs, ingestion_worker as worker
from test_ingestion_jobs import postgres_sessions  # noqa: F401


def invoice_pdf(total="120.03"):
    with pymupdf.open() as document:
        document.new_page().insert_text(
            (45, 60), "Facture # TEST-001\nDate : 2026-01-15\nFournisseur : Atelier fictif\n"
                      "Client : Client fictif\nTotal HT : 100.01 MAD\nTVA : 20.02 MAD\n"
                      f"Total TTC : {total} MAD",
        )
        return document.tobytes()


def enqueue(sessions, storage, *, kind="invoice", content=None):
    filename = f"{uuid4().hex}.pdf"
    payload = invoice_pdf() if content is None else content
    (storage / filename).write_bytes(payload)
    with sessions() as db:
        with db.begin():
            document = Document(filename=filename, document_type=kind, supplier="Synthetic")
            db.add(document)
            db.flush()
            document_id = document.id
        return jobs.create_job(db, idempotency_key=filename, source="test", document_type=kind,
                               document_id=document_id, content_sha256=sha256(payload).hexdigest())


def status(sessions, job_id):
    with sessions() as db:
        return jobs.get_job(db, job_id)


def run(sessions, storage, **kw):
    return worker.process_one(sessions, worker_id="worker-test", upload_dir=storage, **kw)


def make_due(sessions, job_id, field):
    with sessions.begin() as db:
        db.execute(update(IngestionJob).where(IngestionJob.id == job_id).values(
            {field: datetime.now(timezone.utc) - timedelta(seconds=1)},
        ))


def assert_single_invoice(sessions):
    with sessions() as db:
        invoice = db.scalar(select(Invoice))
        assert invoice.validation_status == "pending"
        assert db.scalar(select(func.count()).select_from(InvoiceValidationEvent)) == 0
        assert db.scalar(select(func.count()).select_from(Invoice)) == 1
        assert db.scalar(select(func.count()).select_from(ExtractionResult)) == 1


@pytest.mark.parametrize("ocr_pages,expected_total,verification", [
    (0, "119.00", "unverified"), (1, None, "withheld"),
], ids=["native-discrepancy", "ocr-abstention"])
def test_invoice_runs_p15_and_persists_without_approval(
    isolated_app, monkeypatch, ocr_pages, expected_total, verification,
):
    sessions, storage = isolated_app["sessions"], isolated_app["storage"]
    queued = enqueue(sessions, storage, content=invoice_pdf("119.00"))
    real_verify = worker.verify_extraction_fields
    real_extract = worker.extract_hybrid_document
    inputs = []

    def verify(fields, extraction):
        inputs.append(fields["total_ttc"])
        return real_verify(fields, extraction)

    monkeypatch.setattr(worker, "verify_extraction_fields", verify)
    monkeypatch.setattr(worker, "extract_hybrid_document",
                        lambda path: {**real_extract(path), "ocr_pages": ocr_pages})
    assert run(sessions, storage)
    result = status(sessions, queued.id)
    assert result.status == "succeeded" and inputs == ["119.00"]
    assert result.result["requires_review"] is True and result.result["financial_approval"] is False
    assert result.result["line_items_preview"]["status"] == "abstained"
    with sessions() as db:
        saved = db.scalar(select(ExtractionResult))
        assert saved.extracted_fields["total_ttc"] == expected_total
        assert saved.extracted_fields["verification"]["fields"]["total_ttc"]["status"] == verification
        assert saved.extracted_fields["requires_review"] is True
    assert_single_invoice(sessions)
    assert not run(sessions, storage)


@pytest.mark.parametrize("kind", ["purchase_order", "delivery_note"])
def test_procurement_uses_existing_native_service(isolated_app, kind):
    sessions, storage = isolated_app["sessions"], isolated_app["storage"]
    queued = enqueue(sessions, storage, kind=kind)
    assert run(sessions, storage)
    result = status(sessions, queued.id)
    assert result.status == "succeeded" and result.result["procurement_status"] == "abstained"
    assert result.result["requires_review"] is True
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Invoice)) == 0
        history = db.scalar(select(ExtractionResult))
        assert history.extracted_fields["document_type"] == kind


def test_missing_or_modified_file_is_permanent(isolated_app):
    sessions, storage = isolated_app["sessions"], isolated_app["storage"]
    queued = enqueue(sessions, storage)
    with sessions() as db:
        filename = db.get(Document, queued.document_id).filename
    (storage / filename).write_bytes(invoice_pdf("133.00"))
    assert run(sessions, storage)
    failed = status(sessions, queued.id)
    assert failed.status == "failed" and failed.attempts == 1 and "a changé" in failed.error
    other = enqueue(sessions, storage)
    with sessions() as db:
        filename = db.get(Document, other.document_id).filename
    (storage / filename).unlink()
    assert run(sessions, storage)
    assert status(sessions, other.id).status == "failed"


def test_transient_extraction_error_retries_without_business_duplication(isolated_app, monkeypatch):
    sessions, storage = isolated_app["sessions"], isolated_app["storage"]
    queued = enqueue(sessions, storage)
    real = worker.extract_hybrid_document

    def unavailable(_path):
        raise OSError("internal extraction detail")

    with monkeypatch.context() as patch:
        patch.setattr(worker, "extract_hybrid_document", unavailable)
        assert run(sessions, storage)
    waiting = status(sessions, queued.id)
    assert waiting.status == "pending" and waiting.attempts == 1 and waiting.error == "Échec technique de l'extraction."
    assert not run(sessions, storage)
    make_due(sessions, queued.id, "next_attempt_at")
    assert worker.extract_hybrid_document is real
    assert run(sessions, storage)
    assert status(sessions, queued.id).attempts == 2
    assert_single_invoice(sessions)


def test_restart_recovers_abandoned_job(isolated_app):
    sessions, storage = isolated_app["sessions"], isolated_app["storage"]
    queued = enqueue(sessions, storage)
    with sessions() as db:
        abandoned = jobs.claim_job(db, "old-worker")
    make_due(sessions, queued.id, "lease_expires_at")
    assert not run(sessions, storage)
    assert status(sessions, queued.id).status == "pending"
    make_due(sessions, queued.id, "next_attempt_at")
    assert run(sessions, storage)
    with sessions() as db:
        with pytest.raises(jobs.InvalidJobTransition):
            jobs.complete_job(db, queued.id, "old-worker", abandoned.lease_token,
                              persist=lambda work: pytest.fail("worker expiré autorisé"))
    assert_single_invoice(sessions)


def test_heartbeat_and_graceful_shutdown_do_not_hold_extraction_transaction(isolated_app, monkeypatch):
    sessions, storage = isolated_app["sessions"], isolated_app["storage"]
    first = enqueue(sessions, storage)
    second = enqueue(sessions, storage)
    stop, renewed = Event(), Event()
    real_renew = jobs.renew_lease
    real_extract = worker.extract_hybrid_document
    renewals = []

    def renew(db, *args, **kwargs):
        updated = real_renew(db, *args, **kwargs)
        renewals.append(updated)
        renewed.set()
        return updated

    def extract(path):
        assert renewed.wait(4), "Le renouvellement n'a pas pu progresser pendant l'extraction."
        stop.set()
        return real_extract(path)

    monkeypatch.setattr(jobs, "renew_lease", renew)
    monkeypatch.setattr(worker, "extract_hybrid_document", extract)
    worker.run_worker(sessions, worker_id="worker-test", upload_dir=storage, stop=stop, lease_seconds=2)
    assert renewals[0].id == first.id
    assert status(sessions, first.id).status == "succeeded"
    assert status(sessions, second.id).attempts == 0
    assert not run(sessions, storage, stop=stop)


def test_live_worker_losing_lease_during_ocr_cannot_persist(isolated_app, monkeypatch):
    sessions, storage = isolated_app["sessions"], isolated_app["storage"]
    queued = enqueue(sessions, storage)
    real_extract = worker.extract_hybrid_document

    def extract(path):
        make_due(sessions, queued.id, "lease_expires_at")
        with sessions() as db:
            assert jobs.recover_expired_jobs(db) == 1
        make_due(sessions, queued.id, "next_attempt_at")
        with sessions() as db:
            other = jobs.claim_job(db, "new-worker")
            assert other.id == queued.id
        return real_extract(path)

    monkeypatch.setattr(worker, "extract_hybrid_document", extract)
    assert run(sessions, storage)
    assert status(sessions, queued.id).worker_id == "new-worker"
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Invoice)) == 0


@pytest.mark.parametrize("real_db", [False, True], ids=["sqlite", "postgresql"])
def test_fenced_worker_persistence_rolls_back_after_inner_commit(request, isolated_app, monkeypatch, real_db):
    sessions = request.getfixturevalue("postgres_sessions") if real_db else isolated_app["sessions"]
    storage = isolated_app["storage"]
    queued = enqueue(sessions, storage)
    real = worker.save_invoice_extraction

    def failure(*args, **kwargs):
        real(*args, **kwargs)
        raise RuntimeError("synthetic error after the service commits its savepoint")

    with monkeypatch.context() as patch:
        patch.setattr(worker, "save_invoice_extraction", failure)
        assert run(sessions, storage)
    assert status(sessions, queued.id).status == "pending"
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Invoice)) == 0
        assert db.scalar(select(func.count()).select_from(ExtractionResult)) == 0
    make_due(sessions, queued.id, "next_attempt_at")
    assert run(sessions, storage)
    assert status(sessions, queued.id).status == "succeeded"
    assert_single_invoice(sessions)

