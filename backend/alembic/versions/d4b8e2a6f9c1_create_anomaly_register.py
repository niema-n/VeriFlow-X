"""Registre des anomalies (cycle de vie, affectation, historique). Tables nouvelles : aucune donnée modifiée.

Revision ID: d4b8e2a6f9c1
Revises: c3a7f1d9e5b2
"""

from alembic import op
import sqlalchemy as sa

revision = "d4b8e2a6f9c1"
down_revision = "c3a7f1d9e5b2"
branch_labels = None
depends_on = None


def _when(name, nullable=False):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "anomalies", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fingerprint", sa.String(200), nullable=False),
        sa.Column("signature", sa.String(64), nullable=False), sa.Column("origin", sa.String(12), nullable=False),
        sa.Column("category", sa.String(12), nullable=False), sa.Column("rule", sa.String(40), nullable=False),
        sa.Column("qualification", sa.String(12), nullable=False), sa.Column("severity", sa.String(8), nullable=False),
        sa.Column("title", sa.String(200), nullable=False), sa.Column("message", sa.Text(), nullable=False),
        sa.Column("document_id", sa.Integer()), sa.Column("related_document_ids", sa.JSON(), nullable=False),
        sa.Column("run_id", sa.Integer()), sa.Column("supplier", sa.String(200)),
        sa.Column("details", sa.JSON(), nullable=False), sa.Column("status", sa.String(12), nullable=False),
        sa.Column("resolution", sa.String(8)), sa.Column("assignee", sa.String(64)), _when("created_at"),
        _when("updated_at"), _when("closed_at", True), sa.Column("row_version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("fingerprint", name="uq_anomalies_fingerprint"))
    op.create_index("ix_anomalies_status", "anomalies", ["status"])
    op.create_index("ix_anomalies_document_id", "anomalies", ["document_id"])
    op.create_table(
        "anomaly_events", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("anomaly_id", sa.Integer(), sa.ForeignKey("anomalies.id"), nullable=False),
        sa.Column("action", sa.String(20), nullable=False), sa.Column("actor", sa.String(64)),
        sa.Column("reason", sa.Text()), sa.Column("detail", sa.JSON()), _when("at"))
    op.create_index("ix_anomaly_events_anomaly_id", "anomaly_events", ["anomaly_id"])
    op.create_table("anomaly_sync_state", sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("watermark", sa.Text(), nullable=False))


def downgrade() -> None:
    decided = op.get_bind().execute(sa.text(
        "SELECT count(*) FROM anomaly_events WHERE action IN ('assigned', 'started', 'resolved', 'rejected', "
        "'reopened', 'commented') AND actor IS NOT NULL")).scalar()
    if decided:
        raise RuntimeError(f"Retour arrière refusé : {decided} décision(s) humaine(s) sur des anomalies seraient perdues.")
    op.drop_table("anomaly_sync_state")
    op.drop_table("anomaly_events")
    op.drop_table("anomalies")
