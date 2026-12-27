"""DASH.16 / DASH.23 : résultats de rapprochement enregistrés (historique en ajout seul)."""

import sqlalchemy as sa
from alembic import op

revision = "f1b7d3a9c5e2"
down_revision = "e8a2c5f1b9d4"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "matching_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("invoice_document_id", sa.Integer(), sa.ForeignKey("documents.id"), nullable=False, index=True),
        sa.Column("purchase_order_document_id", sa.Integer(), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("delivery_note_document_ids", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("lines_total", sa.Integer(), nullable=False),
        sa.Column("lines_matched", sa.Integer(), nullable=False),
        sa.Column("lines_discrepancy", sa.Integer(), nullable=False),
        sa.Column("requires_review", sa.Boolean(), nullable=False),
        sa.Column("anomaly_codes", sa.JSON(), nullable=False),
        sa.Column("actor", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("matching_runs")
