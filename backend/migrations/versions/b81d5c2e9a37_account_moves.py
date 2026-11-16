"""money to move between accounts; give pots a home when the user has one account

Revision ID: b81d5c2e9a37
Revises: a7c3e19f4d62
Create Date: 2026-11-16 17:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b81d5c2e9a37'
down_revision: Union[str, Sequence[str], None] = 'a7c3e19f4d62'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'account_moves',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('from_account_id', sa.Integer(), nullable=False),
        sa.Column('to_account_id', sa.Integer(), nullable=False),
        sa.Column('amount', sa.BigInteger(), nullable=False),
        sa.Column('txn_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('done_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['from_account_id'], ['accounts.id']),
        sa.ForeignKeyConstraint(['to_account_id'], ['accounts.id']),
        sa.ForeignKeyConstraint(['txn_id'], ['transactions.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_account_moves_user_id'), 'account_moves', ['user_id'], unique=False)
    op.create_index(op.f('ix_account_moves_txn_id'), 'account_moves', ['txn_id'], unique=False)

    # REQ-LED-14: a user with exactly one active account has every user pot kept there.
    op.execute(sa.text("""
        UPDATE pots SET account_id = (
            SELECT a.id FROM accounts a WHERE a.user_id = pots.user_id AND a.archived = false)
        WHERE kind = 'user' AND account_id IS NULL AND (
            SELECT COUNT(*) FROM accounts a WHERE a.user_id = pots.user_id AND a.archived = false) = 1
    """))


def downgrade() -> None:
    op.drop_index(op.f('ix_account_moves_txn_id'), table_name='account_moves')
    op.drop_index(op.f('ix_account_moves_user_id'), table_name='account_moves')
    op.drop_table('account_moves')
