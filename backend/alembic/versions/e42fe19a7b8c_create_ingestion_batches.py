"""Group ingestion jobs and keep the ordered import manifest (P1.3)."""

from alembic import op
import sqlalchemy as sa


revision = "e42fe19a7b8c"
down_revision = "be3e1f7c2a10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ingestion_batches",
        sa.Column("id", sa.Uuid(), nullable=False, primary_key=True),
        sa.Column("idempotency_key", sa.String(220), nullable=False),
        sa.Column("request_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("manifest", sa.JSON(none_as_null=True), nullable=False),
        sa.UniqueConstraint("idempotency_key", name="uq_ingestion_batches_key"),
    )
    op.add_column("ingestion_jobs", sa.Column("batch_id", sa.Uuid(), nullable=True))
    op.add_column("ingestion_jobs", sa.Column("batch_position", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_ingestion_jobs_batch_id", "ingestion_jobs", "ingestion_batches", ["batch_id"], ["id"])
    op.create_unique_constraint("uq_ingestion_jobs_batch_position", "ingestion_jobs", ["batch_id", "batch_position"])
    op.create_check_constraint(
        "ck_ingestion_jobs_batch_position", "ingestion_jobs",
        "(batch_id IS NULL AND batch_position IS NULL) OR "
        "(batch_id IS NOT NULL AND batch_position IS NOT NULL AND batch_position > 0)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_ingestion_jobs_batch_position", "ingestion_jobs", type_="check")
    op.drop_constraint("uq_ingestion_jobs_batch_position", "ingestion_jobs", type_="unique")
    op.drop_constraint("fk_ingestion_jobs_batch_id", "ingestion_jobs", type_="foreignkey")
    op.drop_column("ingestion_jobs", "batch_position")
    op.drop_column("ingestion_jobs", "batch_id")
    op.drop_table("ingestion_batches")

