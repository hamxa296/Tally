"""group the payments of one settle-up so both sides see it as one

Revision ID: e5c8b3d2f014
Revises: d4b7a2c1e903
Create Date: 2026-11-17 00:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e5c8b3d2f014'
down_revision: Union[str, Sequence[str], None] = 'd4b7a2c1e903'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('loan_payments', schema=None) as b:
        b.add_column(sa.Column('settlement_group', sa.String(length=40), nullable=True))
        b.add_column(sa.Column('settlement_cash', sa.BigInteger(), nullable=True))
        b.create_index(b.f('ix_loan_payments_settlement_group'), ['settlement_group'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('loan_payments', schema=None) as b:
        b.drop_index(b.f('ix_loan_payments_settlement_group'))
        b.drop_column('settlement_cash')
        b.drop_column('settlement_group')
