"""Short transactions for the persistent ingestion queue.

Use a dedicated Session with no active transaction. Returned jobs are detached
snapshots. Run OCR outside the service, between claiming and completing a job.
"""

import json
import re
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from backend.app.models.ingestion_job import IngestionJob, JobStatus


class IdempotencyConflict(ValueError):
    """The key already names a job with different input or retry policy."""


class InvalidJobTransition(ValueError):
    """The job has no current reservation for this worker and token."""


def _text(value: str, name: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} doit être une chaîne.")
    value = value.strip()
    if not value or len(value) > max_length or "\x00" in value:
        raise ValueError(f"{name} doit contenir de 1 à {max_length} caractères valides.")
    return value


def _positive_int(value: int, name: str, maximum: int) -> int:
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError(f"{name} doit être un entier compris entre 1 et {maximum}.")
    return value


def _now(db: Session) -> datetime:
    if db.get_bind().dialect.name == "postgresql":
        return db.execute(select(func.clock_timestamp())).scalar_one()
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    # SQLite reflects timestamps without a timezone.
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _detach(db: Session, job: IngestionJob) -> IngestionJob:
    db.flush()
    db.expunge(job)
    return job


def create_job(
    db: Session, *, idempotency_key: str, source: str, document_type: str,
    document_id: int | None = None, object_ref: str | None = None,
    content_sha256: str | None = None, max_attempts: int = 3,
    batch_id: UUID | None = None, batch_position: int | None = None,
) -> IngestionJob:
    """Insert once. A replay must supply the same input and retry policy."""
    key = _text(idempotency_key, "idempotency_key", 200)
    if document_id is None and object_ref is None:
        raise ValueError("Un document ou une référence objet est nécessaire.")
    if document_id is not None:
        _positive_int(document_id, "document_id", 2**31 - 1)
    if content_sha256 is not None:
        content_sha256 = _text(content_sha256, "content_sha256", 64).lower()
        if re.fullmatch(r"[0-9a-f]{64}", content_sha256) is None:
            raise ValueError("content_sha256 doit être une empreinte SHA-256 hexadécimale.")

    if batch_id is None and batch_position is not None:
        raise ValueError("Une position de lot exige un identifiant de lot.")
    if batch_id is not None:
        if not isinstance(batch_id, UUID):
            raise ValueError("Identifiant de lot invalide.")
        _positive_int(batch_position, "batch_position", 2**31 - 1)

    inputs = {
        "source": _text(source, "source", 50),
        "document_type": _text(document_type, "document_type", 50),
        "document_id": document_id,
        "object_ref": _text(object_ref, "object_ref", 1024) if object_ref is not None else None,
        "content_sha256": content_sha256,
        "batch_id": batch_id,
        "batch_position": batch_position,
        "max_attempts": _positive_int(max_attempts, "max_attempts", 2**31 - 1),
    }
    insert = {"postgresql": postgres_insert, "sqlite": sqlite_insert}[db.get_bind().dialect.name]
    with db.begin():
        now = _now(db)
        # A unique index makes concurrent creation idempotent even when the row
        # is absent in both transactions' first snapshots.
        db.execute(insert(IngestionJob).values(
            idempotency_key=key, **inputs, status=JobStatus.PENDING, attempts=0,
            created_at=now, updated_at=now, next_attempt_at=now,
        ).on_conflict_do_nothing(index_elements=[IngestionJob.idempotency_key]))
        job = db.execute(select(IngestionJob).where(
            IngestionJob.idempotency_key == key,
        ).execution_options(populate_existing=True)).scalar_one()
        if any(getattr(job, field) != value for field, value in inputs.items()):
            raise IdempotencyConflict("La clé d'idempotence désigne déjà une autre demande.")
        return _detach(db, job)


def get_job(db: Session, job_id: int) -> IngestionJob | None:
    with db.begin():
        job = db.get(IngestionJob, job_id, populate_existing=True)
        if job is not None:
            db.expunge(job)
        return job


def _claim_query(now: datetime):
    return select(IngestionJob).where(
        IngestionJob.status == JobStatus.PENDING,
        IngestionJob.next_attempt_at <= now,
    ).order_by(IngestionJob.next_attempt_at, IngestionJob.id).limit(1).with_for_update(
        skip_locked=True,
    ).execution_options(populate_existing=True)


def claim_job(db: Session, worker_id: str, *, lease_seconds: int = 60) -> IngestionJob | None:
    worker_id = _text(worker_id, "worker_id", 200)
    duration = timedelta(seconds=_positive_int(lease_seconds, "lease_seconds", 2**31 - 1))
    with db.begin():
        job = db.execute(_claim_query(_now(db))).scalar_one_or_none()
        if job is None:
            return None
        now = _now(db)
        job.status = JobStatus.RUNNING
        job.attempts += 1
        job.next_attempt_at = None
        job.worker_id = worker_id
        job.lease_token = uuid4()
        job.lease_expires_at = now + duration
        job.updated_at = now
        return _detach(db, job)


def _owned_job(db: Session, job_id: int, worker_id: str, lease_token: UUID) -> tuple[IngestionJob, datetime]:
    worker_id = _text(worker_id, "worker_id", 200)
    job = db.execute(select(IngestionJob).where(
        IngestionJob.id == job_id,
    ).with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
    # Check time after acquiring the lock. A worker that was delayed may have expired while waiting.
    now = _now(db)
    if (job is None or job.status != JobStatus.RUNNING or job.worker_id != worker_id
            or job.lease_token != lease_token or job.lease_expires_at is None):
        raise InvalidJobTransition("Le job ne correspond pas à ce bail.")
    if _as_utc(job.lease_expires_at) <= now:
        raise InvalidJobTransition("Le bail a expiré.")
    return job, now


def renew_lease(
    db: Session, job_id: int, worker_id: str, lease_token: UUID, *, lease_seconds: int = 60,
) -> IngestionJob:
    duration = timedelta(seconds=_positive_int(lease_seconds, "lease_seconds", 2**31 - 1))
    with db.begin():
        job, now = _owned_job(db, job_id, worker_id, lease_token)
        job.lease_expires_at = max(_as_utc(job.lease_expires_at), now + duration)
        job.updated_at = now
        return _detach(db, job)


def _release_lease(job: IngestionJob, now: datetime) -> None:
    job.worker_id = None
    job.lease_token = None
    job.lease_expires_at = None
    job.updated_at = now


def complete_job(
    db: Session, job_id: int, worker_id: str, lease_token: UUID, *,
    result: dict[str, Any] | None = None, persist: Callable[[Session], None] | None = None,
) -> IngestionJob:
    """Finalize and optionally persist prepared SQL changes in the same fenced transaction.

    The callback must use the supplied session for all writes. Commit calls on
    that session release only its savepoint. Keep processing and external
    effects outside this callback.
    """
    if result is not None:
        if not isinstance(result, dict):
            raise ValueError("Le résultat doit être un objet JSON.")
        try:
            json.dumps(result, allow_nan=False)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("Le résultat doit être sérialisable en JSON standard.") from None
    with db.begin():
        job, now = _owned_job(db, job_id, worker_id, lease_token)
        job.status = JobStatus.SUCCEEDED
        job.result = result
        job.error = None
        _release_lease(job, now)
        if persist is not None:
            # Acquire a database write transaction before the savepoint, including on SQLite.
            db.flush()
            with Session(bind=db.connection(), join_transaction_mode="create_savepoint", autoflush=False) as work:
                persist(work)
                work.commit()
        return _detach(db, job)


def _record_failure(job: IngestionJob, now: datetime, error: str, retryable: bool) -> None:
    _release_lease(job, now)
    job.error = error
    if retryable and job.attempts < job.max_attempts:
        delay = min(900, 30 * 2 ** min(job.attempts - 1, 5))
        job.status = JobStatus.PENDING
        job.next_attempt_at = now + timedelta(seconds=delay)
    else:
        job.status = JobStatus.FAILED
        job.next_attempt_at = None


def fail_job(
    db: Session, job_id: int, worker_id: str, lease_token: UUID, *,
    error: str, retryable: bool = True,
) -> IngestionJob:
    """Retry with exponential backoff, or fail permanently."""
    error = _text(error, "error", 2000)
    if type(retryable) is not bool:
        raise ValueError("retryable doit être un booléen.")
    with db.begin():
        job, now = _owned_job(db, job_id, worker_id, lease_token)
        _record_failure(job, now, error, retryable)
        return _detach(db, job)


def recover_expired_jobs(db: Session, *, limit: int = 100) -> int:
    """Release a bounded batch of expired reservations using the same retry policy."""
    limit = _positive_int(limit, "limit", 2**31 - 1)
    with db.begin():
        now = _now(db)
        jobs = db.execute(select(IngestionJob).where(
            IngestionJob.status == JobStatus.RUNNING,
            IngestionJob.lease_expires_at <= now,
        ).order_by(IngestionJob.lease_expires_at, IngestionJob.id).limit(limit).with_for_update(
            skip_locked=True,
        ).execution_options(populate_existing=True)).scalars().all()
        if jobs:
            now = _now(db)
            for job in jobs:
                _record_failure(job, now, "Le bail du worker a expiré.", retryable=True)
        return len(jobs)



def requeue_failed(db: Session, batch_id: UUID, positions: list[int] | None = None) -> list[int]:
    """Relance humaine de travaux EN ÉCHEC d'un lot (les autres ne sont jamais touchés). Renvoie leurs positions."""
    with db.begin():
        query = select(IngestionJob).where(IngestionJob.batch_id == batch_id, IngestionJob.status == JobStatus.FAILED)
        if positions is not None:
            query = query.where(IngestionJob.batch_position.in_(positions))
        now = datetime.now(timezone.utc)
        requeued = []
        for job in db.scalars(query.with_for_update()):
            job.status, job.attempts, job.error = JobStatus.PENDING, 0, None
            job.next_attempt_at, job.updated_at = now, now
            requeued.append(job.batch_position)
    return sorted(requeued)
