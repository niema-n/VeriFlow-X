"""create invoice validation events

Revision ID: 0957f1ca8158
Revises: 30fcb9a394b0
Create Date: 2026-10-31 02:49:08.779704

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0957f1ca8158'
down_revision: Union[str, Sequence[str], None] = '30fcb9a394b0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'invoice_validation_events',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('invoice_id', sa.BigInteger(), nullable=False),
        sa.Column('previous_status', sa.String(length=30), nullable=False),
        sa.Column('new_status', sa.String(length=30), nullable=False),
        sa.Column('decision_reason', sa.Text(), nullable=False),
        sa.Column('decided_by', sa.String(length=200), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("previous_status = 'pending'", name='ck_invoice_validation_previous_pending'),
        sa.CheckConstraint("new_status IN ('approved', 'rejected')", name='ck_invoice_validation_new_status'),
        sa.CheckConstraint('length(trim(decision_reason)) > 0', name='ck_invoice_validation_reason_nonempty'),
        sa.ForeignKeyConstraint(['invoice_id'], ['invoices.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_invoice_validation_events_invoice_id', 'invoice_validation_events', ['invoice_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_invoice_validation_events_invoice_id', table_name='invoice_validation_events')
    op.drop_table('invoice_validation_events')
