"""forwarding confirm url

Revision ID: 5b1e7c2a9d40
Revises: d624459e16b6
Create Date: 2026-11-14 03:10:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '5b1e7c2a9d40'
down_revision: Union[str, Sequence[str], None] = 'd624459e16b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Gmail's one-click confirmation link, shown until it expires or forwarding works."""
    with op.batch_alter_table('forwarding') as batch_op:
        batch_op.add_column(sa.Column('confirm_url', sa.String(length=1000), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('forwarding') as batch_op:
        batch_op.drop_column('confirm_url')
