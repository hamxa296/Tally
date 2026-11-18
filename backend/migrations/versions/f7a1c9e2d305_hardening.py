"""Hardening from the edge-case audit: session revocation, verified email, password resets,
pair-link expiry and a per-user alert log.

Revision ID: f7a1c9e2d305
Revises: e5c8b3d2f014
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f7a1c9e2d305'
down_revision: Union[str, Sequence[str], None] = 'e5c8b3d2f014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("people") as b:
        b.add_column(sa.Column("pair_token_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "password_resets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_password_resets_user_id", "password_resets", ["user_id"])
    op.create_table(
        "alert_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sender", sa.String(120), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("transaction_id", sa.Integer(), nullable=True),
    )
    op.create_index("ix_alert_log_user_id", "alert_log", ["user_id"])
    op.create_index("ix_alert_log_received_at", "alert_log", ["received_at"])


def downgrade() -> None:
    op.drop_table("alert_log")
    op.drop_table("password_resets")
    with op.batch_alter_table("people") as b:
        b.drop_column("pair_token_at")
    with op.batch_alter_table("users") as b:
        b.drop_column("email_verified")
        b.drop_column("token_version")
