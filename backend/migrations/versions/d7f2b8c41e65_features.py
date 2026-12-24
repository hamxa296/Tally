"""the parts of Tally each person uses, picked in a short questionnaire

Revision ID: d7f2b8c41e65
Revises: c4e1a7d93b52
Create Date: 2026-12-24 16:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd7f2b8c41e65'
down_revision: Union[str, Sequence[str], None] = 'c4e1a7d93b52'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('users', schema=None) as b:
        b.add_column(sa.Column('features', sa.String(length=60), nullable=True))
    # Everyone already here keeps the whole app; only people who join from now on are asked.
    op.execute("UPDATE users SET features = 'loans,money,pots,plan,bank'")


def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as b:
        b.drop_column('features')
