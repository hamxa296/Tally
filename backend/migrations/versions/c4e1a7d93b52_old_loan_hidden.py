"""let old loan sorts be cleared from the Loans page without changing them

Revision ID: c4e1a7d93b52
Revises: b2d6f8a41c93
Create Date: 2026-12-18 07:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c4e1a7d93b52'
down_revision: Union[str, Sequence[str], None] = 'b2d6f8a41c93'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('transactions', schema=None) as b:
        b.add_column(sa.Column('old_loan_hidden', sa.Boolean(), server_default='false', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('transactions', schema=None) as b:
        b.drop_column('old_loan_hidden')
