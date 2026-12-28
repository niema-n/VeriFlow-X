from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Barrier

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select

from backend.app.api.routes import batches
from backend.app.core.config import settings
from backend.app.db.database import get_db
from backend.app.models import Document, ExtractionResult, IngestionJob, Invoice, InvoiceValidationEvent
from backend.app.models.ingestion_job import IngestionBatch
from backend.app.services import ingestion_batch_service, ingestion_job_service as jobs, ingestion_worker as worker
from test_ingestion_jobs import postgres_sessions  # noqa: F401
from test_ingestion_worker import invoice_pdf
from test_line_item_extraction import shifted_invoice


PREFIX = "/api/v1/batches"


def file_part(name, contents):
    return "files", (name, contents, "application/octet-stream")


def submit(client, files, key=None):
    headers = {"Idempotency-Key": key} if key else {}
    return client.post(PREFIX, files=files, headers=headers,
                       data={"document_type": "invoice", "supplier": "Synthetic"})


def fresh_app(sessions):
    app = FastAPI()
    app.include_router(batches.router, prefix="/api/v1")

    def dependency():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = dependency
    return app


def counts(sessions):
    with sessions() as db:
        return tuple(db.scalar(select(func.count()).select_from(table))
                     for table in (IngestionBatch, Document, IngestionJob, Invoice, ExtractionResult,
                                   InvoiceValidationEvent))


@pytest.mark.parametrize("real_db", [False, True], ids=["sqlite", "postgresql"])
def test_mixed_batch_pagination_replay_and_restart(request, isolated_app, real_db):
    sessions = request.getfixturevalue("postgres_sessions") if real_db else isolated_app["sessions"]
    storage = isolated_app["storage"]
    valid, second = invoice_pdf(), invoice_pdf("130.00")
    files = [
        file_part("premier.pdf", valid), file_part("broken.pdf", b"not a PDF"),
        file_part("meme-contenu.pdf", valid), file_part("autre.pdf", second),
        file_part("video.mp4", b"video-not-supported"),
    ]

    with TestClient(fresh_app(sessions)) as client:
        response = submit(client, files, "batch-1")
        assert response.status_code == 202, response.text
        batch = response.json()
        assert batch["job_count"] == 2 and batch["total"] == 5
        assert batch["counts"] == {"queued": 3, "running": 0, "succeeded": 0, "retry_scheduled": 0, "failed": 2}
        path = f"{PREFIX}/{batch['id']}"
        assert response.headers["Location"].endswith(path)
        assert counts(sessions) == (1, 2, 2, 0, 0, 0)
        page = client.get(path + "/items", params={"offset": 1, "limit": 2}).json()
        assert [(r["position"], r["status"]) for r in page["items"]] == [(2, "failed"), (3, "queued")]
        assert page["items"][1]["duplicate_of"] == 1
        replay = submit(client, files, "batch-1")
        assert replay.status_code == 200 and replay.json()["id"] == batch["id"] and replay.json()["replayed"]
        assert submit(client, files[:-1], "batch-1").status_code == 409
        assert counts(sessions) == (1, 2, 2, 0, 0, 0)
        assert len(list(storage.iterdir())) == 2

    while worker.process_one(sessions, worker_id="batch-worker", upload_dir=storage):
        pass

    # New app and client, new database sessions, no memory of the submission.
    with TestClient(fresh_app(sessions)) as restarted:
        summary = restarted.get(path).json()
        assert summary["rejected_count"] == 2 and summary["duplicate_count"] == 1
        assert summary["status"] == "failed"
        assert summary["counts"]["succeeded"] == 3 and summary["counts"]["failed"] == 2
        items = restarted.get(path + "/items").json()["items"]
        assert items[0]["job_id"] == items[2]["job_id"]
        assert items[0]["result"]["financial_approval"] is False
        assert items[3]["result"]["requires_review"] is True
        assert restarted.get(path + "/items?offset=100").json()["items"] == []
        assert restarted.get(PREFIX + "/00000000-0000-0000-0000-000000000000").status_code == 404

    assert counts(sessions) == (1, 2, 2, 2, 2, 0)
    with sessions() as db:
        assert {invoice.validation_status for invoice in db.scalars(select(Invoice))} == {"pending"}


def test_default_key_replays_and_supports_images(client, isolated_app):
    with Image.new("RGB", (100, 80), "white") as bitmap:
        output = BytesIO()
        bitmap.save(output, "PNG")
    first = submit(client, [file_part("scan.png", output.getvalue())])
    second = submit(client, [file_part("scan.png", output.getvalue())])
    assert first.status_code == 202
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]
    assert counts(isolated_app["sessions"]) == (1, 1, 1, 0, 0, 0)


def test_postgres_batch_preserves_corrected_pdf_line_and_review(postgres_sessions, isolated_app):
    storage = isolated_app["storage"]
    with TestClient(fresh_app(postgres_sessions)) as client:
        data = shifted_invoice("2", "62.00 EUR", "124.00 EUR")
        response = submit(client, [file_part("columns.pdf", data), file_part("broken.pdf", b"broken")])
        assert response.status_code == 202
        batch_id = response.json()["id"]
        assert worker.process_one(postgres_sessions, worker_id="shifted-columns", upload_dir=storage)
        rows = client.get(f"{PREFIX}/{batch_id}/items").json()["items"]
    assert [row["status"] for row in rows] == ["succeeded", "failed"]
    result = rows[0]["result"]
    line, = result["line_items_preview"]["lines"]
    assert (line["quantity"], line["unit_price"], line["line_total"]) == ("2", "62.00", "124.00")
    assert line["source"]["cells"]["quantity"][0]["text"] == "2"
    assert result["financial_approval"] is False
    assert counts(postgres_sessions) == (1, 1, 1, 1, 1, 0)
    with postgres_sessions() as db:
        assert db.scalar(select(Invoice.validation_status)) == "pending"


def test_rejected_only_batch_is_reported_without_accepting_work(client, isolated_app):
    result = submit(client, [file_part("corrupt.pdf", b"nope"), file_part("video.mp4", b"no")], "rejected")
    assert result.status_code == 422
    batch = result.json()
    assert batch["job_count"] == 0 and batch["status"] == "failed"
    assert not list(isolated_app["storage"].iterdir())
    assert counts(isolated_app["sessions"]) == (1, 0, 0, 0, 0, 0)
    assert len(client.get(f"{PREFIX}/{batch['id']}/items").json()["items"]) == 2


def test_batch_limits_before_storage_and_per_file_rejection(client, isolated_app, monkeypatch):
    from backend.app.services import document_file_service

    valid = invoice_pdf()
    with monkeypatch.context() as patch:
        patch.setattr(settings, "BATCH_MAX_FILES", 1)
        denied = submit(client, [file_part("a.pdf", valid), file_part("b.pdf", valid)])
        assert denied.status_code == 413
    with monkeypatch.context() as patch:
        patch.setattr(settings, "BATCH_MAX_TOTAL_BYTES", len(valid) - 1)
        assert submit(client, [file_part("a.pdf", valid)]).status_code == 413
        assert submit(client, [file_part("huge.pdf", b"x" * 100_000)]).status_code == 413
    assert counts(isolated_app["sessions"]) == (0, 0, 0, 0, 0, 0)
    assert not list(isolated_app["storage"].iterdir())

    monkeypatch.setattr(document_file_service, "MAX_FILE_SIZE", len(valid))
    response = submit(client, [file_part("a.pdf", valid), file_part("too-big.pdf", valid + b"x")])
    assert response.status_code == 202 and response.json()["job_count"] == 1
    assert response.json()["counts"]["failed"] == 1


def test_retry_and_running_states(client, isolated_app):
    sessions = isolated_app["sessions"]
    response = submit(client, [file_part("a.pdf", invoice_pdf())])
    batch_id = response.json()["id"]
    with sessions() as db:
        claimed = jobs.claim_job(db, "test")
    assert client.get(f"{PREFIX}/{batch_id}").json()["status"] == "running"
    with sessions() as db:
        jobs.fail_job(db, claimed.id, "test", claimed.lease_token, error="Erreur synthétique")
    assert client.get(f"{PREFIX}/{batch_id}").json()["status"] == "retry_scheduled"
    item, = client.get(f"{PREFIX}/{batch_id}/items").json()["items"]
    assert item["attempts"] == 1 and item["next_attempt_at"] is not None


def test_failure_rolls_back_batch_documents_jobs_and_files(client, isolated_app, monkeypatch):
    from sqlalchemy.exc import OperationalError

    real_create = jobs.create_job
    added = []

    def interrupted(*args, **kwargs):
        if added:
            raise OperationalError("synthetic", {}, Exception("database interrupted"))
        result = real_create(*args, **kwargs)
        added.append(result.id)
        return result

    monkeypatch.setattr(jobs, "create_job", interrupted)
    response = submit(client, [file_part("first.pdf", invoice_pdf()), file_part("second.pdf", invoice_pdf("121.00"))])
    assert response.status_code == 500 and added
    assert counts(isolated_app["sessions"]) == (0, 0, 0, 0, 0, 0)
    assert not list(isolated_app["storage"].iterdir())


def test_concurrent_batch_replay_creates_only_one_set(postgres_sessions, isolated_app, monkeypatch):
    storage = isolated_app["storage"]
    app = fresh_app(postgres_sessions)
    payload = invoice_pdf()
    first_commit = ingestion_batch_service._commit_batch
    barrier = Barrier(2)

    def compete_to_commit(*args, **kwargs):
        barrier.wait(timeout=8)
        return first_commit(*args, **kwargs)

    def compete():
        with TestClient(app) as client:
            return submit(client, [file_part("a.pdf", payload)], "shared-key")

    monkeypatch.setattr(ingestion_batch_service, "_commit_batch", compete_to_commit)
    with ThreadPoolExecutor(max_workers=2) as executor:
        left, right = [executor.submit(compete) for _ in range(2)]
        results = [left.result(timeout=20), right.result(timeout=20)]
    assert {result.status_code for result in results} == {200, 202}
    assert results[0].json()["id"] == results[1].json()["id"]
    assert counts(postgres_sessions) == (1, 1, 1, 0, 0, 0)
    assert len(list(Path(storage).iterdir())) == 1

