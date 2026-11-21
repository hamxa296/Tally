"""Second interview round and the survey (SC-22): weekly and per-label limits, repeating bills,
a next income date, and claims (money to be paid back by a society or work).

Revision ID: c3f8a2d6e714
Revises: b7c3e1d9a520
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c3f8a2d6e714'
down_revision: Union[str, Sequence[str], None] = 'b7c3e1d9a520'
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():   # a new enum value can't be used in the same transaction
            op.execute("ALTER TYPE limitperiod ADD VALUE IF NOT EXISTS 'week' AFTER 'day'")
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("next_income_on", sa.Date(), nullable=True))
    with op.batch_alter_table("commitments") as b:
        b.add_column(sa.Column("repeat", sa.String(length=8), nullable=True))
    with op.batch_alter_table("counterparties") as b:
        b.add_column(sa.Column("not_bill", sa.Boolean(), nullable=False, server_default="false"))
    with op.batch_alter_table("loans") as b:
        b.add_column(sa.Column("kind", sa.String(length=8), nullable=False, server_default="loan"))
    with op.batch_alter_table("spending_limits") as b:
        b.add_column(sa.Column("label_id", sa.Integer(), nullable=True))
        b.create_foreign_key(op.f("fk_spending_limits_label_id_labels"), "labels", ["label_id"], ["id"], ondelete="CASCADE")
        b.drop_constraint("uq_spending_limits_user_id", type_="unique")
        b.create_unique_constraint("uq_spending_limits_user_id", ["user_id", "pot_id", "label_id", "period"])
        b.create_check_constraint(op.f("ck_spending_limits_limit_pot_or_label"), "pot_id IS NULL OR label_id IS NULL")


def downgrade() -> None:
    op.execute("DELETE FROM spending_limits WHERE label_id IS NOT NULL OR period = 'week'")
    with op.batch_alter_table("spending_limits") as b:
        b.drop_constraint(op.f("ck_spending_limits_limit_pot_or_label"), type_="check")
        b.drop_constraint("uq_spending_limits_user_id", type_="unique")
        b.create_unique_constraint("uq_spending_limits_user_id", ["user_id", "pot_id", "period"])
        b.drop_constraint(op.f("fk_spending_limits_label_id_labels"), type_="foreignkey")
        b.drop_column("label_id")
    with op.batch_alter_table("loans") as b:
        b.drop_column("kind")
    with op.batch_alter_table("counterparties") as b:
        b.drop_column("not_bill")
    with op.batch_alter_table("commitments") as b:
        b.drop_column("repeat")
    with op.batch_alter_table("users") as b:
        b.drop_column("next_income_on")
    # PostgreSQL can't drop an enum value; 'week' stays unused.
