"""Ask Tally acts and talks: what it changed (to undo it), and the user's two settings for it

Revision ID: d7a4b9e2c561
Revises: d7f2b8c41e65
Create Date: 2026-12-24 16:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd7a4b9e2c561'
down_revision: Union[str, Sequence[str], None] = 'd7f2b8c41e65'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'assistant_actions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('operation_id', sa.String(length=100), nullable=False),
        sa.Column('text', sa.String(length=300), nullable=False),
        sa.Column('undo', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('undone_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'operation_id'),
    )
    op.create_index(op.f('ix_assistant_actions_user_id'), 'assistant_actions', ['user_id'], unique=False)
    with op.batch_alter_table('users', schema=None) as b:
        b.add_column(sa.Column('ask_voice', sa.Boolean(), nullable=True))
        b.add_column(sa.Column('ask_first', sa.Boolean(), server_default='false', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as b:
        b.drop_column('ask_first')
        b.drop_column('ask_voice')
    op.drop_index(op.f('ix_assistant_actions_user_id'), table_name='assistant_actions')
    op.drop_table('assistant_actions')
