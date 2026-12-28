import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
import os

from PIL import Image
import pytest
from sqlalchemy import select, update

from backend.app.models import IngestionJob
from backend.app.schemas.document import DocumentType
from backend.app.services import ingestion_job_service as jobs, ingestion_stream as stream
from backend.app.services import ingestion_worker as worker
from backend.app.services.stream_watcher import LocalWatcher
from test_ingestion_batches import counts
from test_ingestion_jobs import postgres_sessions  # noqa: F401
from test_ingestion_worker import invoice_pdf


def drop(inbox, name, data):
    staging = inbox / (name + ".part")
    staging.write_bytes(data)
    staging.rename(inbox / (name + ".ready"))


def scan(sessions, inbox, storage, **kwargs):
    return asyncio.run(stream.scan_once(sessions, inbox, storage,
                                       document_type=DocumentType.INVOICE, supplier="Synthetic", **kwargs))


def test_partial_invalid_links_and_restart(isolated_app, tmp_path, client):
    inbox = tmp_path / "incoming"
    inbox.mkdir()
    storage = isolated_app["storage"]
    sessions = isolated_app["sessions"]
    cache = {}
    partial = inbox / "offline.pdf.part"
    partial.write_bytes(b"%PDF-")
    (inbox / "subdir").mkdir()
    drop(inbox / "subdir", "invisible.pdf", invoice_pdf())
    assert scan(sessions, inbox, storage, receipts=cache) == []
    with partial.open("ab") as output:
        output.write(b"broken")
    partial.rename(inbox / "broken.pdf.ready")
    drop(inbox, "clip.mp4", b"video")
    drop(inbox, "invoice.pdf", invoice_pdf())
    drop(inbox, "invoice-two.pdf", invoice_pdf("121.00"))
    outside = tmp_path / "external.pdf"
    outside.write_bytes(invoice_pdf())
    os.link(outside, inbox / "linked.pdf.ready")
    assert len(scan(sessions, inbox, storage, receipts=cache)) == 5
    assert scan(sessions, inbox, storage, receipts=cache) == []
    assert scan(sessions, inbox, storage) == []
    assert counts(sessions) == (5, 2, 2, 0, 0, 0)
    response = client.get("/api/v1/stream/recent?limit=5")
    assert response.status_code == 200
    assert response.json()["connector_status"] == "unknown"
    entries = {row["name"]: row for row in response.json()["items"]}
    assert entries["linked.pdf"]["error"] == "Lien ou fichier non autorisé."
    assert "PNG" in entries["clip.mp4"]["error"]
    assert all(entries[name]["status"] == "failed" for name in ("broken.pdf", "clip.mp4", "linked.pdf"))
    assert entries["invoice.pdf"]["status"] == "queued"
    assert len(list(inbox.glob("*.ready"))) == 5
    assert client.post("/api/v1/stream/recent").status_code == 405


def test_unsafe_locations_refused(tmp_path):
    for path in (stream.DEFAULT_UPLOAD_DIR, tmp_path / "OneDrive" / "inbox", stream.Path("relative")):
        with pytest.raises(ValueError):
            stream.isolated_path(path, must_exist=False)


def test_watcher_start_is_local_only(client, monkeypatch):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "APP_ENV", "production")
    response = client.post("/api/v1/stream/watcher/start", json={
        "inbox_path": "C:/private/inbox", "supplier": "Synthetic", "document_type": "invoice", "poll_seconds": 3,
    })
    assert response.status_code == 403


def test_local_watcher_runs_stops_and_persists_real_ready_file(isolated_app, tmp_path, monkeypatch):
    from backend.app.db import database

    inbox = tmp_path / "watch-inbox"
    inbox.mkdir()
    drop(inbox, "watch.pdf", invoice_pdf())
    monkeypatch.setattr(database, "SessionLocal", isolated_app["sessions"])
    watcher = LocalWatcher()

    async def run():
        started = await watcher.start(inbox, isolated_app["storage"], supplier="Synthetic",
                                      document_type=DocumentType.INVOICE, poll_seconds=1)
        assert started["state"] == "running"
        for _ in range(50):
            if watcher.status()["received"] == 1:
                break
            await asyncio.sleep(0.02)
        assert watcher.status()["received"] == 1
        stopped = await watcher.stop()
        assert stopped["state"] == "stopped"

    asyncio.run(run())
    assert counts(isolated_app["sessions"]) == (1, 1, 1, 0, 0, 0)
    stored = list(isolated_app["storage"].iterdir())
    assert len(stored) == 1 and stored[0].suffix == ".pdf"


def test_local_watcher_imports_into_isolated_postgres(isolated_app, postgres_sessions, tmp_path, monkeypatch):
    from backend.app.db import database

    inbox = tmp_path / "watch-postgres"
    inbox.mkdir()
    drop(inbox, "postgres.pdf", invoice_pdf())
    monkeypatch.setattr(database, "SessionLocal", postgres_sessions)
    watcher = LocalWatcher()

    async def run():
        await watcher.start(inbox, isolated_app["storage"], supplier="Synthetic",
                            document_type=DocumentType.INVOICE, poll_seconds=1)
        for _ in range(100):
            if watcher.status()["received"] == 1:
                break
            await asyncio.sleep(0.02)
        assert watcher.status()["received"] == 1
        await watcher.stop()

    asyncio.run(run())
    assert counts(postgres_sessions) == (1, 1, 1, 0, 0, 0)


def test_nonregular_reparse_rejected():
    class WindowsLink:
        st_mode = 0o100644
        st_nlink = 1
        st_file_attributes = stream.stat.FILE_ATTRIBUTE_REPARSE_POINT
    assert not stream._regular(WindowsLink())


def test_published_image_and_oversized_file(isolated_app, tmp_path, client):
    inbox = tmp_path / "incoming"
    inbox.mkdir()
    storage, sessions = isolated_app["storage"], isolated_app["sessions"]
    with BytesIO() as buffer, Image.new("RGB", (20, 20), "white") as image:
        image.save(buffer, format="JPEG")
        drop(inbox, "scan.jpg", buffer.getvalue())
    with (inbox / "oversized.png.ready").open("wb") as large:
        large.truncate(stream.MAX_FILE_SIZE + 1)
    assert len(scan(sessions, inbox, storage)) == 2
    assert scan(sessions, inbox, storage) == []
    entries = {row["name"]: row for row in client.get("/api/v1/stream/recent").json()["items"]}
    assert entries["scan.jpg"]["status"] == "queued"
    assert entries["oversized.png"]["error"] == "Le fichier dépasse 10 Mo."
    assert [path.suffix for path in storage.iterdir()] == [".jpg"]


def test_postgres_replay_and_expired_worker_lease(postgres_sessions, isolated_app, tmp_path):
    sessions = postgres_sessions
    storage = isolated_app["storage"]
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    drop(inbox, "new.pdf", invoice_pdf())
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(scan, sessions, inbox, storage) for _ in range(2)]
        assert sorted(len(attempt.result(timeout=15)) for attempt in attempts) == [0, 1]
    assert len(list(storage.iterdir())) == 1
    assert scan(sessions, inbox, storage) == []
    with sessions() as db:
        claimed = jobs.claim_job(db, "interrupted")
        assert claimed.source == "stream"
        assert claimed.attempts == 1
        now = jobs._now(db)
        db.execute(update(IngestionJob).where(IngestionJob.id == claimed.id).values(
            lease_expires_at=now - timedelta(seconds=1),
        ))
        db.commit()
        assert jobs.recover_expired_jobs(db) == 1
        db.execute(update(IngestionJob).where(IngestionJob.id == claimed.id).values(next_attempt_at=now))
        db.commit()
    assert worker.process_one(sessions, worker_id="resumed", upload_dir=storage)
    with sessions() as db:
        row = db.scalar(select(IngestionJob))
        assert (row.id, row.status, row.attempts) == (claimed.id, "succeeded", 2)
        assert row.result["document_id"]
    assert counts(sessions) == (1, 1, 1, 1, 1, 0)
    assert (inbox / "new.pdf.ready").exists()
