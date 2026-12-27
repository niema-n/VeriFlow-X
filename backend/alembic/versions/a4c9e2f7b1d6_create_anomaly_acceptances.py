"""DOC.FIX.04 : anomalies acceptées avec justification (historique en ajout seul)."""

import sqlalchemy as sa
from alembic import op

revision = "a4c9e2f7b1d6"
down_revision = "f1b7d3a9c5e2"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "anomaly_acceptances",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("invoice_id", sa.BigInteger(), sa.ForeignKey("invoices.id"), nullable=False, index=True),
        sa.Column("extraction_id", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("accepted_by", sa.String(200), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("invoice_id", "extraction_id", "message", name="uq_anomaly_acceptance"),
    )


def downgrade():
    op.drop_table("anomaly_acceptances")
