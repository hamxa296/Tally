"""Several inboxes per user may forward to one Tally address (Gmail, Outlook, iCloud).

The single Gmail recorded on `forwarding` is copied over as the user's first inbox.

Revision ID: a9e4c7b21d58
Revises: c3f8a2d6e714
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a9e4c7b21d58'
down_revision: Union[str, Sequence[str], None] = 'c3f8a2d6e714'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "forwarding_source",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("address", sa.String(length=320), nullable=False),
        sa.Column("provider", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("confirm_code", sa.String(length=16), nullable=True),
        sa.Column("confirm_url", sa.String(length=1000), nullable=True),
        sa.Column("confirm_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_alert_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_forwarding_source_user_id_users"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forwarding_source")),
        sa.UniqueConstraint("user_id", "address", name=op.f("uq_forwarding_source_user_id")),
    )
    op.create_index(op.f("ix_forwarding_source_user_id"), "forwarding_source", ["user_id"], unique=False)
    # The Gmail each user already confirmed keeps working: active if alerts arrived, else still confirming.
    op.execute(
        "INSERT INTO forwarding_source (user_id, address, provider, status, confirm_code, confirm_url, "
        "confirm_expires_at, last_alert_at, created_at) "
        "SELECT user_id, lower(source), 'gmail', "
        "CASE WHEN status = 'active' THEN 'active' ELSE 'confirming' END, "
        "confirm_code, confirm_url, confirm_expires_at, last_alert_at, created_at "
        "FROM forwarding WHERE source IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_forwarding_source_user_id"), table_name="forwarding_source")
    op.drop_table("forwarding_source")
