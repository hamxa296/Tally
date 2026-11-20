"""Labels for what money was spent on, and spending-review preferences (SRS 4.19, 4.20).

Revision ID: b7c3e1d9a520
Revises: a4d2e8f1c907
"""
from typing import Sequence, Union

from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision: str = 'b7c3e1d9a520'
down_revision: Union[str, Sequence[str], None] = 'a4d2e8f1c907'
branch_labels = None
depends_on = None

# A copy of app.services.labels.DEFAULTS as of this migration (migrations never import app code).
DEFAULTS = [
    ("Food", "#E07A5F"), ("Groceries", "#81B29A"), ("Transport", "#3D85C6"), ("Laundry", "#7FB7BE"),
    ("Hostel & rent", "#6D597A"), ("Mobile & internet", "#5E60CE"), ("Shopping", "#E9A93A"),
    ("Studies", "#2A9D8F"), ("Health", "#D1495B"), ("Fun", "#F4A261"), ("Bills", "#8D99AE"),
    ("Gifts & charity", "#C77DFF"), ("Personal care", "#B5838D"), ("Other", "#9AA19C"),
]


def upgrade() -> None:
    op.create_table(
        "labels",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("color", sa.String(7), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "name", name="uq_labels_user_id"),
    )
    op.create_index("ix_labels_user_id", "labels", ["user_id"])
    # Existing users get the ready-made labels now, as new users get them at sign-up.
    conn = op.get_bind()
    labels = sa.table("labels", sa.column("user_id", sa.Integer), sa.column("name", sa.String),
                      sa.column("color", sa.String), sa.column("archived", sa.Boolean),
                      sa.column("created_at", sa.DateTime(timezone=True)))
    now = datetime.now(timezone.utc)
    rows = [{"user_id": uid, "name": n, "color": c, "archived": False, "created_at": now}
            for (uid,) in conn.execute(sa.text("SELECT id FROM users")) for n, c in DEFAULTS]
    if rows:
        op.bulk_insert(labels, rows)
    with op.batch_alter_table("transactions") as b:
        b.add_column(sa.Column("label_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_transactions_label_id_labels", "labels", ["label_id"], ["id"], ondelete="SET NULL")
        b.create_index("ix_transactions_label_id", ["label_id"])
    with op.batch_alter_table("counterparties") as b:
        b.add_column(sa.Column("label_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_counterparties_label_id_labels", "labels", ["label_id"], ["id"], ondelete="SET NULL")
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("digests", sa.String(30), nullable=False, server_default="week,month"))


def downgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.drop_column("digests")
    with op.batch_alter_table("counterparties") as b:
        b.drop_constraint("fk_counterparties_label_id_labels", type_="foreignkey")
        b.drop_column("label_id")
    with op.batch_alter_table("transactions") as b:
        b.drop_index("ix_transactions_label_id")
        b.drop_constraint("fk_transactions_label_id_labels", type_="foreignkey")
        b.drop_column("label_id")
    op.drop_index("ix_labels_user_id", table_name="labels")
    op.drop_table("labels")
