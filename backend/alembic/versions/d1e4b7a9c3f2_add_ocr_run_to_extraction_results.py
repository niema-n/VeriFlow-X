"""P7.B : type d'exécution et métadonnées OCR sur extraction_results (les lignes historiques restent valides)."""

import sqlalchemy as sa
from alembic import op

revision = "d1e4b7a9c3f2"
down_revision = "c6e8f3a1d2b7"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("extraction_results",
                  sa.Column("run_kind", sa.String(20), nullable=False, server_default="analysis"))
    op.add_column("extraction_results", sa.Column("ocr_run", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("extraction_results", "ocr_run")
    op.drop_column("extraction_results", "run_kind")
