"""Historique des exports, sans modification des documents existants."""
from alembic import op
import sqlalchemy as sa

revision = "e5c9f3b7a012"
down_revision = "d4b8e2a6f9c1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("export_runs", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor", sa.String(100), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("format", sa.String(8), nullable=False), sa.Column("filters", sa.JSON(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False), sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("error", sa.String(200), nullable=True))


def downgrade():
    bind = op.get_bind()
    if bind.scalar(sa.text("SELECT count(*) FROM export_runs")):
        raise RuntimeError("Historique présent : restaurer la sauvegarde pour revenir en arrière.")
    op.drop_table("export_runs")
