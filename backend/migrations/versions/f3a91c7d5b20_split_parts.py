"""split payments: parent_id on transactions

Revision ID: f3a91c7d5b20
Revises: cd2b2c458e6d
Create Date: 2026-11-16 12:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f3a91c7d5b20'
down_revision: Union[str, Sequence[str], None] = 'cd2b2c458e6d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('transactions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('parent_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_transactions_parent_id'), ['parent_id'], unique=False)
        batch_op.create_foreign_key(batch_op.f('fk_transactions_parent_id_transactions'), 'transactions', ['parent_id'], ['id'])


def downgrade() -> None:
    with op.batch_alter_table('transactions', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('fk_transactions_parent_id_transactions'), type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_transactions_parent_id'))
        batch_op.drop_column('parent_id')
