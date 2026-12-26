from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy import UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.database import Base


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class IngestionBatch(Base):
    __tablename__ = "ingestion_batches"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_ingestion_batches_key"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(220), nullable=False)
    request_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    manifest: Mapped[list[dict[str, Any]]] = mapped_column(JSON(none_as_null=True), nullable=False)


class IngestionSource(Base):
    __tablename__ = "ingestion_sources"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    cursor: Mapped[str | None] = mapped_column(Text)
    generation: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(64))


class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_ingestion_jobs_idempotency_key"),
        CheckConstraint("length(trim(idempotency_key)) > 0 AND length(trim(source)) > 0 "
                        "AND length(trim(document_type)) > 0", name="ck_ingestion_jobs_identity"),
        CheckConstraint("document_id IS NOT NULL OR object_ref IS NOT NULL", name="ck_ingestion_jobs_target"),
        CheckConstraint("object_ref IS NULL OR length(trim(object_ref)) > 0", name="ck_ingestion_jobs_object_ref"),
        CheckConstraint("content_sha256 IS NULL OR (length(content_sha256) = 64 "
                        "AND content_sha256 = lower(content_sha256))", name="ck_ingestion_jobs_sha256"),
        CheckConstraint("status IN ('pending', 'running', 'succeeded', 'failed')", name="ck_ingestion_jobs_status"),
        CheckConstraint("max_attempts > 0 AND attempts BETWEEN 0 AND max_attempts "
                        "AND (status = 'pending' OR attempts > 0) "
                        "AND (status <> 'pending' OR attempts < max_attempts)", name="ck_ingestion_jobs_attempts"),
        CheckConstraint("(status = 'pending' AND next_attempt_at IS NOT NULL) OR "
                        "(status <> 'pending' AND next_attempt_at IS NULL)", name="ck_ingestion_jobs_schedule"),
        CheckConstraint("(status = 'running' AND worker_id IS NOT NULL AND lease_token IS NOT NULL "
                        "AND lease_expires_at IS NOT NULL AND length(trim(worker_id)) > 0) OR "
                        "(status <> 'running' AND worker_id IS NULL AND lease_token IS NULL "
                        "AND lease_expires_at IS NULL)", name="ck_ingestion_jobs_lease"),
        CheckConstraint("(status = 'succeeded' AND error IS NULL) OR "
                        "(status = 'failed' AND error IS NOT NULL AND length(trim(error)) > 0 AND result IS NULL) OR "
                        "(status IN ('pending', 'running') AND result IS NULL)", name="ck_ingestion_jobs_outcome"),
        UniqueConstraint("batch_id", "batch_position", name="uq_ingestion_jobs_batch_position"),
        CheckConstraint("(batch_id IS NULL AND batch_position IS NULL) OR "
                        "(batch_id IS NOT NULL AND batch_position IS NOT NULL AND batch_position > 0)",
                        name="ck_ingestion_jobs_batch_position"),
        Index("ix_ingestion_jobs_claim", "status", "next_attempt_at", "id"),
        Index("ix_ingestion_jobs_expired", "status", "lease_expires_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    document_type: Mapped[str] = mapped_column(String(50), nullable=False)
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    object_ref: Mapped[str | None] = mapped_column(String(1024))
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    batch_id: Mapped[UUID | None] = mapped_column(ForeignKey("ingestion_batches.id", name="fk_ingestion_jobs_batch_id"))
    batch_position: Mapped[int | None] = mapped_column(Integer)

    status: Mapped[str] = mapped_column(String(10), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    worker_id: Mapped[str | None] = mapped_column(String(200))
    lease_token: Mapped[UUID | None] = mapped_column(Uuid)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    result: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    error: Mapped[str | None] = mapped_column(String(2000))

