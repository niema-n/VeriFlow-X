"""Rapprochements : détail du résultat, quantités consommées et décision humaine.

Colonnes ajoutées seulement, toutes facultatives : aucune donnée existante n'est modifiée.

Revision ID: c3a7f1d9e5b2
Revises: b8f4c2d9e1a7
"""

from alembic import op
import sqlalchemy as sa

revision = "c3a7f1d9e5b2"
down_revision = "b8f4c2d9e1a7"
branch_labels = None
depends_on = None

COLUMNS = (
    ("purchase_order_document_ids", sa.JSON()), ("mode", sa.String(10)), ("score", sa.Integer()),
    ("supplier", sa.String(200)), ("invoice_number", sa.String(100)), ("currency", sa.String(3)),
    ("origin", sa.String(10)), ("fingerprint", sa.String(64)), ("result", sa.JSON()), ("allocations", sa.JSON()),
    ("decision", sa.String(12)), ("decision_reason", sa.Text()), ("decided_by", sa.String(100)),
    ("decided_at", sa.DateTime(timezone=True)), ("events", sa.JSON()), ("row_version", sa.Integer()),
)


def upgrade() -> None:
    for name, kind in COLUMNS:
        op.add_column("matching_runs", sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    decided = op.get_bind().execute(sa.text("SELECT count(*) FROM matching_runs WHERE decision IS NOT NULL")).scalar()
    if decided:
        raise RuntimeError(f"Retour arrière refusé : {decided} décision(s) de rapprochement seraient perdues.")
    for name, _ in reversed(COLUMNS):
        op.drop_column("matching_runs", name)
