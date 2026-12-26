"""Create the persistent ingestion queue (P1.1)."""

from alembic import op
import sqlalchemy as sa


revision = "be3e1f7c2a10"
down_revision = "7c2a91d4e5b3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ingestion_jobs",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("idempotency_key", sa.String(200), nullable=False),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("document_type", sa.String(50), nullable=False),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id"), nullable=True),
        sa.Column("object_ref", sa.String(1024), nullable=True),
        sa.Column("content_sha256", sa.String(64), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("worker_id", sa.String(200), nullable=True),
        sa.Column("lease_token", sa.Uuid(), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("error", sa.String(2000), nullable=True),
        sa.UniqueConstraint("idempotency_key", name="uq_ingestion_jobs_idempotency_key"),
        sa.CheckConstraint("length(trim(idempotency_key)) > 0 AND length(trim(source)) > 0 "
                           "AND length(trim(document_type)) > 0", name="ck_ingestion_jobs_identity"),
        sa.CheckConstraint("document_id IS NOT NULL OR object_ref IS NOT NULL", name="ck_ingestion_jobs_target"),
        sa.CheckConstraint("object_ref IS NULL OR length(trim(object_ref)) > 0", name="ck_ingestion_jobs_object_ref"),
        sa.CheckConstraint("content_sha256 IS NULL OR (length(content_sha256) = 64 "
                           "AND content_sha256 = lower(content_sha256))", name="ck_ingestion_jobs_sha256"),
        sa.CheckConstraint("status IN ('pending', 'running', 'succeeded', 'failed')", name="ck_ingestion_jobs_status"),
        sa.CheckConstraint("max_attempts > 0 AND attempts BETWEEN 0 AND max_attempts "
                           "AND (status = 'pending' OR attempts > 0) "
                           "AND (status <> 'pending' OR attempts < max_attempts)", name="ck_ingestion_jobs_attempts"),
        sa.CheckConstraint("(status = 'pending' AND next_attempt_at IS NOT NULL) OR "
                           "(status <> 'pending' AND next_attempt_at IS NULL)", name="ck_ingestion_jobs_schedule"),
        sa.CheckConstraint("(status = 'running' AND worker_id IS NOT NULL AND lease_token IS NOT NULL "
                           "AND lease_expires_at IS NOT NULL AND length(trim(worker_id)) > 0) OR "
                           "(status <> 'running' AND worker_id IS NULL AND lease_token IS NULL "
                           "AND lease_expires_at IS NULL)", name="ck_ingestion_jobs_lease"),
        sa.CheckConstraint("(status = 'succeeded' AND error IS NULL) OR "
                           "(status = 'failed' AND error IS NOT NULL AND length(trim(error)) > 0 AND result IS NULL) OR "
                           "(status IN ('pending', 'running') AND result IS NULL)", name="ck_ingestion_jobs_outcome"),
    )
    op.create_index("ix_ingestion_jobs_claim", "ingestion_jobs", ["status", "next_attempt_at", "id"])
    op.create_index("ix_ingestion_jobs_expired", "ingestion_jobs", ["status", "lease_expires_at", "id"])


def downgrade() -> None:
    op.drop_index("ix_ingestion_jobs_expired", table_name="ingestion_jobs")
    op.drop_index("ix_ingestion_jobs_claim", table_name="ingestion_jobs")
    op.drop_table("ingestion_jobs")

