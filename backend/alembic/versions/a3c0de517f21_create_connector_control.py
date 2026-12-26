"""Pilotage des connecteurs externes : configurations (sans secret) et historique de synchronisation."""

from alembic import op
import sqlalchemy as sa


revision = "a3c0de517f21"
down_revision = "f59a5de192bf"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "connector_configs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("scope", sa.JSON(), nullable=False),
        sa.Column("supplier", sa.String(200), nullable=False),
        sa.Column("document_type", sa.String(50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("connected_at", sa.DateTime(timezone=True)),
        sa.Column("disconnected_at", sa.DateTime(timezone=True)),
        sa.Column("last_sync_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.String(64)),
    )
    op.create_table(
        "connector_sync_runs",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("connector_id", sa.String(32), sa.ForeignKey("connector_configs.id"), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("pages", sa.Integer(), nullable=False),
        sa.Column("created", sa.Integer(), nullable=False),
        sa.Column("replayed", sa.Integer(), nullable=False),
        sa.Column("rejected", sa.Integer(), nullable=False),
        sa.Column("ignored", sa.Integer(), nullable=False),
        sa.Column("bytes_received", sa.BigInteger(), nullable=False),
        sa.Column("more", sa.Boolean(), nullable=False),
        sa.Column("error_code", sa.String(64)),
        sa.Column("trigger", sa.String(16), nullable=False),
    )
    op.create_index("ix_connector_sync_runs_connector", "connector_sync_runs", ["connector_id", "id"])


def downgrade() -> None:
    op.drop_index("ix_connector_sync_runs_connector", table_name="connector_sync_runs")
    op.drop_table("connector_sync_runs")
    op.drop_table("connector_configs")
