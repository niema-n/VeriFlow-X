"""Synchronisation périodique des connecteurs : intervalle optionnel (NULL = désactivée, valeur par défaut)."""

from alembic import op
import sqlalchemy as sa


revision = "b5d7e2a91c44"
down_revision = "a3c0de517f21"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("connector_configs", sa.Column("sync_interval_minutes", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("connector_configs", "sync_interval_minutes")
