"""GEN.02 : précision des montants, prix unitaires et quantités (élargissement sans perte).

Le retour arrière est refusé si une valeur enregistrée ne tient pas dans l'ancienne échelle : il n'arrondit jamais.
"""

import sqlalchemy as sa
from alembic import op

revision = "b8f4c2d9e1a7"
down_revision = "a4c9e2f7b1d6"
branch_labels = None
depends_on = None

# (table, colonne, ancienne (précision, échelle), nouvelle)
COLUMNS = (
    ("invoices", "subtotal_ht", (18, 2), (20, 4)),
    ("invoices", "vat_amount", (18, 2), (20, 4)),
    ("invoices", "total_ttc", (18, 2), (20, 4)),
    ("invoice_items", "quantity", (18, 3), (22, 6)),
    ("invoice_items", "unit_price", (18, 2), (22, 6)),
    ("invoice_items", "line_total", (18, 2), (20, 4)),
    ("invoice_items", "vat_amount", (18, 2), (20, 4)),
)


def _alter(table, column, old, new):
    with op.batch_alter_table(table) as batch:
        batch.alter_column(column, type_=sa.Numeric(*new), existing_type=sa.Numeric(*old), existing_nullable=True)


def upgrade():
    for table, column, old, new in COLUMNS:
        _alter(table, column, old, new)


def downgrade():
    bind = op.get_bind()
    for table, column, (precision, scale), _ in COLUMNS:
        lossy = bind.execute(sa.text(
            f"select count(*) from {table} where {column} is not null and "
            f"({column} <> round({column}, {scale}) or abs({column}) >= 1{'0' * (precision - scale)})")).scalar()
        if lossy:
            raise RuntimeError(f"Retour arrière refusé : {lossy} valeur(s) de {table}.{column} seraient arrondies.")
    for table, column, old, new in COLUMNS:
        _alter(table, column, new, old)
