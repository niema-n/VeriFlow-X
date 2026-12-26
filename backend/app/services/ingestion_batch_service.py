"""Persist the ordered batch manifest and queue its accepted documents."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from backend.app.models.ingestion_job import IngestionBatch, IngestionJob, JobStatus
from backend.app.schemas.document import DocumentCreate, DocumentType
from backend.app.services import document_service, ingestion_job_service as jobs
from backend.app.services.document_file_service import InvalidDocument, discard_upload, store_upload


STATES = ("queued", "running", "succeeded", "retry_scheduled", "failed")


class BatchConflict(ValueError):
    """The batch key already identifies different inputs."""


def _describe(files):
    result = []
    for upload in files:
        name = display_name(upload.filename)
        upload.file.seek(0)
        digest = hashlib.file_digest(upload.file, "sha256").hexdigest()
        upload.file.seek(0)
        result.append((name, digest))
    return result


def display_name(filename):
    basename = Path((filename or "").replace("\\", "/")).name
    return "".join(char for char in basename if char.isprintable())[:255] or "document"


def _existing_batch(db, key, digest):
    row = db.execute(select(IngestionBatch.id, IngestionBatch.request_sha256).where(
        IngestionBatch.idempotency_key == key,
    )).one_or_none()
    if row is not None:
        if row.request_sha256 != digest:
            raise BatchConflict("Cette clé d'idempotence est déjà utilisée pour un autre lot.")
        return row.id
    return None


def _lookup(db, key, digest):
    with db.begin():
        return _existing_batch(db, key, digest)


def _commit_batch(db, *, key, digest, manifest, staged, document_type, supplier, preserve_paths,
                  source="batch"):
    insert = {"postgresql": postgres_insert, "sqlite": sqlite_insert}[db.get_bind().dialect.name]
    with db.begin():
        batch_id = db.execute(insert(IngestionBatch).values(
            id=uuid4(), idempotency_key=key, request_sha256=digest,
            created_at=datetime.now(timezone.utc), manifest=manifest,
        ).on_conflict_do_nothing(index_elements=[IngestionBatch.idempotency_key]).returning(
            IngestionBatch.id,
        )).scalar_one_or_none()
        if batch_id is None:
            # Another submission has committed the same key while files were staged.
            return _existing_batch(db, key, digest), True

        # Both existing services own their sessions. Their commits are savepoints
        # of this transaction, so documents and jobs become visible together.
        with Session(bind=db.connection(), join_transaction_mode="create_savepoint") as work:
            for position, (path, file_digest) in staged.items():
                document = document_service.create_document(work, DocumentCreate(
                    filename=path.name, document_type=document_type, supplier=supplier,
                ))
                jobs.create_job(work, idempotency_key=f"batch:{batch_id}:{position}", source=source,
                                document_type=document_type.value, document_id=document.id,
                                content_sha256=file_digest, batch_id=batch_id, batch_position=position)
        # Preserve files once a commit is attempted, including on an ambiguous
        # network failure. A retry resolves the batch by its key.
        preserve_paths.update(path for path, _ in staged.values())
        return batch_id, False


async def submit_batch(
    db: Session, files, *, document_type: DocumentType, supplier: str,
    upload_dir: Path, idempotency_key: str | None, stream: bool = False,
    external: dict | None = None,
) -> tuple[UUID, bool]:
    described = await run_in_threadpool(_describe, files)
    digest = hashlib.sha256(json.dumps(
        [document_type.value, supplier, described], ensure_ascii=True, separators=(",", ":"),
    ).encode("ascii")).hexdigest()
    key = f"client:{idempotency_key}" if idempotency_key is not None else f"body:{digest}"
    if stream:
        key = f"stream:{digest}"
    if external is not None:
        if len(described) != 1 or stream or idempotency_key is None:
            raise ValueError("Une réception externe correspond à un document.")
        key = idempotency_key
        # The provider identity and content revision identify the event. A retry
        # must not open a second batch even if display metadata has changed.
        digest = external_digest(key)
    prior = await run_in_threadpool(_lookup, db, key, digest)
    if prior is not None:
        return prior, True

    staged = {}
    preserve_paths = set()
    manifest = []
    accepted = {}
    try:
        for position, (upload, (name, file_digest)) in enumerate(zip(files, described, strict=True), start=1):
            entry = {"name": name}
            if external is not None:
                entry["provenance"] = {**external, "sha256": file_digest}
            manifest.append(entry)
            try:
                path = await store_upload(upload, upload_dir)
            except InvalidDocument as error:
                entry["error"] = str(error)
                continue
            if file_digest in accepted:
                entry["duplicate_of"] = accepted[file_digest]
                discard_upload(path)
                continue
            staged[position] = (path, file_digest)
            accepted[file_digest] = position
        return await run_in_threadpool(
            _commit_batch, db, key=key, digest=digest, manifest=manifest, staged=staged,
            document_type=document_type, supplier=supplier, preserve_paths=preserve_paths,
            source=external["provider"] if external is not None else "stream" if stream else "batch",
        )
    finally:
        for path, _ in staged.values():
            if path not in preserve_paths:
                discard_upload(path)


def external_digest(key):
    return hashlib.sha256(key.encode("ascii")).hexdigest()


def external_receipt(db, key):
    with db.begin():
        return _existing_batch(db, key, external_digest(key))


def record_external_rejection(db, key, filename, provenance, error):
    return _commit_batch(db, key=key, digest=external_digest(key),
                         manifest=[{"name": display_name(filename), "provenance": provenance, "error": error}],
                         staged={}, document_type=None, supplier=None, preserve_paths=set())


def known_external_document(db, source_key, remote_id):
    with db.begin():
        entry = IngestionBatch.manifest[0]["provenance"]["remote_id"].as_string()
        return db.scalar(select(IngestionBatch.id).where(
            IngestionBatch.idempotency_key.startswith(f"external:{source_key}:"),
            entry == remote_id,
        ).limit(1)) is not None


def _status(job) -> str:
    if job.status == JobStatus.PENDING:
        return "retry_scheduled" if job.attempts else "queued"
    return job.status


def read_batch(db: Session, batch_id: UUID) -> dict | None:
    with db.begin():
        batch = db.get(IngestionBatch, batch_id)
        if batch is None:
            return None
        by_position = {row.batch_position: row for row in db.execute(select(
            IngestionJob.batch_position, IngestionJob.status, IngestionJob.attempts,
        ).where(IngestionJob.batch_id == batch_id))}
        counts = dict.fromkeys(STATES, 0)
        for position, entry in enumerate(batch.manifest, start=1):
            state = "failed" if "error" in entry else _status(by_position[entry.get("duplicate_of", position)])
            counts[state] += 1
        status = next(state for state in ("running", "queued", "retry_scheduled", "failed", "succeeded")
                      if counts[state])
        return {"id": batch_id, "status": status, "total": len(batch.manifest), "job_count": len(by_position),
                "counts": counts, "created_at": batch.created_at}


def read_items(db: Session, batch_id: UUID, *, offset: int, limit: int) -> dict | None:
    with db.begin():
        batch = db.get(IngestionBatch, batch_id)
        if batch is None:
            return None
        page = list(enumerate(batch.manifest[offset:offset + limit], start=offset + 1))
        positions = {entry.get("duplicate_of", position) for position, entry in page if "error" not in entry}
        by_position = {job.batch_position: job for job in db.scalars(select(IngestionJob).where(
            IngestionJob.batch_id == batch_id, IngestionJob.batch_position.in_(positions),
        ))} if positions else {}
        items = []
        for position, entry in page:
            item = {"position": position, **{key: value for key, value in entry.items() if key != "provenance"}}
            if "error" in entry:
                item.update(status="failed", attempts=0, job_id=None, document_id=None)
            else:
                job = by_position[entry.get("duplicate_of", position)]
                state = _status(job)
                item.update(status=state, attempts=job.attempts, job_id=job.id, document_id=job.document_id,
                            next_attempt_at=job.next_attempt_at if state == "retry_scheduled" else None,
                            error=job.error, result=job.result)
            items.append(item)
        return {"batch_id": batch_id, "offset": offset, "limit": limit, "total": len(batch.manifest), "items": items}


def record_stream_rejection(db, name, error, fingerprint):
    digest = hashlib.sha256(json.dumps([name, error, fingerprint]).encode("ascii")).hexdigest()
    return _commit_batch(db, key=f"stream:{digest}", digest=digest,
                         manifest=[{"name": name, "error": error}], staged={}, document_type=None,
                         supplier=None, preserve_paths=set())


def recent_stream_items(db: Session, limit: int) -> dict:
    """One read-only query. A stream receipt always has exactly one manifest entry."""
    with db.begin():
        rows = db.execute(select(IngestionBatch, IngestionJob).outerjoin(
            IngestionJob, IngestionJob.batch_id == IngestionBatch.id,
        ).where(IngestionBatch.idempotency_key.startswith("stream:")).order_by(
            IngestionBatch.created_at.desc(), IngestionBatch.id.desc(),
        ).limit(limit))
        items = [{
            "batch_id": batch.id, "received_at": batch.created_at, **batch.manifest[0],
            "status": _status(job) if job else "failed",
            "document_id": job.document_id if job else None,
            "attempts": job.attempts if job else 0,
            "error": job.error if job else batch.manifest[0].get("error"),
            "result": job.result if job else None,
        } for batch, job in rows]
    return {"connector_status": "unknown", "items": items}

