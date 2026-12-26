"""add invoice item traceability (A2)

Revision ID: 7c2a91d4e5b3
Revises: 0957f1ca8158
Create Date: 2026-12-09 21:00:00.000000

Migration additive : colonnes nullables, une contrainte d'unicité et des CHECK portant uniquement sur les
nouvelles colonnes. Aucune table ni colonne existante n'est modifiée ou supprimée par upgrade().
Si des doublons (invoice_id, line_number) existaient déjà, la création de la contrainte échouerait sans
rien détruire : la migration doit alors être analysée, pas forcée.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7c2a91d4e5b3'
down_revision: Union[str, Sequence[str], None] = '0957f1ca8158'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = 'invoice_items'
COLUMNS = (
    ('reference', sa.String(length=100)),
    ('unit', sa.String(length=30)),
    ('discount_percent', sa.Numeric(precision=6, scale=3)),
    ('vat_rate', sa.Numeric(precision=6, scale=3)),
    ('vat_amount', sa.Numeric(precision=18, scale=2)),
    ('confidence', sa.String(length=10)),
    ('source', sa.JSON()),
    ('extraction_version', sa.String(length=20)),
)
CHECKS = (
    ('ck_invoice_items_confidence', "confidence IN ('high', 'medium', 'low')"),
    ('ck_invoice_items_vat_rate', 'vat_rate >= 0 AND vat_rate <= 100'),
    ('ck_invoice_items_discount', 'discount_percent >= 0 AND discount_percent <= 100'),
)
UNIQUE = 'uq_invoice_items_invoice_line'


def upgrade() -> None:
    """Upgrade schema."""
    for name, column_type in COLUMNS:
        op.add_column(TABLE, sa.Column(name, column_type, nullable=True))
    for name, condition in CHECKS:
        op.create_check_constraint(name, TABLE, condition)
    op.create_unique_constraint(UNIQUE, TABLE, ['invoice_id', 'line_number'])


def downgrade() -> None:
    """Downgrade schema : retire uniquement les objets créés par upgrade()."""
    op.drop_constraint(UNIQUE, TABLE, type_='unique')
    for name, _ in reversed(CHECKS):
        op.drop_constraint(name, TABLE, type_='check')
    for name, _ in reversed(COLUMNS):
        op.drop_column(TABLE, name)
