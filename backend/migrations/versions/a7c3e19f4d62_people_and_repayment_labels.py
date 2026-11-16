"""people for loans; label on repayments

Revision ID: a7c3e19f4d62
Revises: f3a91c7d5b20
Create Date: 2026-11-16 17:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a7c3e19f4d62'
down_revision: Union[str, Sequence[str], None] = 'f3a91c7d5b20'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'people',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('name_key', sa.String(length=120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'name_key', name='uq_person_name'),
    )
    op.create_index(op.f('ix_people_user_id'), 'people', ['user_id'], unique=False)
    with op.batch_alter_table('loans', schema=None) as batch_op:
        batch_op.add_column(sa.Column('person_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_loans_person_id'), ['person_id'], unique=False)
        batch_op.create_foreign_key(batch_op.f('fk_loans_person_id_people'), 'people', ['person_id'], ['id'], ondelete='SET NULL')
    with op.batch_alter_table('loan_payments', schema=None) as batch_op:
        batch_op.add_column(sa.Column('note', sa.String(length=300), nullable=True))

    # Give every existing loan a person: one per user and name, ignoring capitalisation and spacing.
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, user_id, person FROM loans ORDER BY id")).fetchall()
    seen: dict[tuple[int, str], int] = {}
    now = sa.func.now()
    for loan_id, user_id, name in rows:
        clean = " ".join((name or "Someone").split())[:120] or "Someone"
        key = clean.lower()
        pid = seen.get((user_id, key))
        if pid is None:
            bind.execute(sa.text("INSERT INTO people (user_id, name, name_key, created_at) VALUES (:u, :n, :k, CURRENT_TIMESTAMP)"),
                         {"u": user_id, "n": clean, "k": key})
            pid = bind.execute(sa.text("SELECT id FROM people WHERE user_id = :u AND name_key = :k"),
                               {"u": user_id, "k": key}).scalar()
            seen[(user_id, key)] = pid
        bind.execute(sa.text("UPDATE loans SET person_id = :p, person = :n WHERE id = :i"),
                     {"p": pid, "n": clean, "i": loan_id})


def downgrade() -> None:
    with op.batch_alter_table('loan_payments', schema=None) as batch_op:
        batch_op.drop_column('note')
    with op.batch_alter_table('loans', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('fk_loans_person_id_people'), type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_loans_person_id'))
        batch_op.drop_column('person_id')
    op.drop_index(op.f('ix_people_user_id'), table_name='people')
    op.drop_table('people')
