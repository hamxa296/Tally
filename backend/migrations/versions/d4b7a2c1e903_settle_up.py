"""settle up with a person in one payment

Revision ID: d4b7a2c1e903
Revises: c92e6d1a8b45
Create Date: 2026-11-16 22:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd4b7a2c1e903'
down_revision: Union[str, Sequence[str], None] = 'c92e6d1a8b45'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('loan_payments', schema=None) as b:
        b.add_column(sa.Column('settlement_txn_id', sa.Integer(), nullable=True))
        b.create_index(b.f('ix_loan_payments_settlement_txn_id'), ['settlement_txn_id'], unique=False)
        b.create_foreign_key(b.f('fk_loan_payments_settlement_txn_id_transactions'), 'transactions',
                             ['settlement_txn_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    with op.batch_alter_table('loan_payments', schema=None) as b:
        b.drop_constraint(b.f('fk_loan_payments_settlement_txn_id_transactions'), type_='foreignkey')
        b.drop_index(b.f('ix_loan_payments_settlement_txn_id'))
        b.drop_column('settlement_txn_id')
