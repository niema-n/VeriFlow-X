"""Store durable checkpoints for external ingestion."""

from alembic import op
import sqlalchemy as sa


revision = "f59a5de192bf"
down_revision = "e42fe19a7b8c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ingestion_sources",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("cursor", sa.Text()),
        sa.Column("generation", sa.BigInteger(), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.String(64)),
    )


def downgrade() -> None:
    op.drop_table("ingestion_sources")
