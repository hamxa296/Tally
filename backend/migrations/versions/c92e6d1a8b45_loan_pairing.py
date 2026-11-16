"""pair people across two Tally users and keep their loans in step

Revision ID: c92e6d1a8b45
Revises: b81d5c2e9a37
Create Date: 2026-11-16 19:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c92e6d1a8b45'
down_revision: Union[str, Sequence[str], None] = 'b81d5c2e9a37'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('people', schema=None) as b:
        b.add_column(sa.Column('peer_person_id', sa.Integer(), nullable=True))
        b.add_column(sa.Column('pair_token', sa.String(length=64), nullable=True))
        b.create_unique_constraint(b.f('uq_people_pair_token'), ['pair_token'])
        b.create_foreign_key(b.f('fk_people_peer_person_id_people'), 'people', ['peer_person_id'], ['id'], ondelete='SET NULL')
    with op.batch_alter_table('loans', schema=None) as b:
        b.add_column(sa.Column('peer_loan_id', sa.Integer(), nullable=True))
        b.add_column(sa.Column('shared', sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(sa.Column('review', sa.String(length=12), nullable=True))
        b.add_column(sa.Column('review_note', sa.String(length=300), nullable=True))
        b.add_column(sa.Column('proposed_amount', sa.BigInteger(), nullable=True))
        b.create_foreign_key(b.f('fk_loans_peer_loan_id_loans'), 'loans', ['peer_loan_id'], ['id'], ondelete='SET NULL')
    with op.batch_alter_table('loan_payments', schema=None) as b:
        b.add_column(sa.Column('peer_payment_id', sa.Integer(), nullable=True))
        b.add_column(sa.Column('shared', sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(sa.Column('review', sa.String(length=12), nullable=True))
        b.add_column(sa.Column('proposed_amount', sa.BigInteger(), nullable=True))
        b.create_foreign_key(b.f('fk_loan_payments_peer_payment_id_loan_payments'), 'loan_payments', ['peer_payment_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    with op.batch_alter_table('loan_payments', schema=None) as b:
        b.drop_constraint(b.f('fk_loan_payments_peer_payment_id_loan_payments'), type_='foreignkey')
        for c in ('proposed_amount', 'review', 'shared', 'peer_payment_id'):
            b.drop_column(c)
    with op.batch_alter_table('loans', schema=None) as b:
        b.drop_constraint(b.f('fk_loans_peer_loan_id_loans'), type_='foreignkey')
        for c in ('proposed_amount', 'review_note', 'review', 'shared', 'peer_loan_id'):
            b.drop_column(c)
    with op.batch_alter_table('people', schema=None) as b:
        b.drop_constraint(b.f('fk_people_peer_person_id_people'), type_='foreignkey')
        b.drop_constraint(b.f('uq_people_pair_token'), type_='unique')
        b.drop_column('pair_token')
        b.drop_column('peer_person_id')
