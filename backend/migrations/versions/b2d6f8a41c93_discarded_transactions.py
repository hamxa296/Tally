"""Transactions the user discards from Review (status 'discarded').

Revision ID: b2d6f8a41c93
Revises: a9e4c7b21d58
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'b2d6f8a41c93'
down_revision: Union[str, Sequence[str], None] = 'a9e4c7b21d58'
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():   # a new enum value can't be used in the same transaction
            op.execute("ALTER TYPE txnstatus ADD VALUE IF NOT EXISTS 'discarded'")


def downgrade() -> None:
    pass  # PostgreSQL can't drop an enum value; an unused value is harmless
