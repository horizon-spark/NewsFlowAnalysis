"""add collection settings

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-07

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "collection_settings",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True, nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("interval_minutes", sa.Integer(), nullable=False, server_default=sa.text("60")),
        sa.Column("per_feed_limit", sa.Integer(), nullable=False, server_default=sa.text("50")),
        sa.Column(
            "feed_names",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("run_pipeline", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_status", sa.Text(), nullable=True),
        sa.Column("last_message", sa.Text(), nullable=True),
        sa.Column("last_inserted", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("last_events", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("id = 1", name="ck_collection_settings_singleton"),
        sa.CheckConstraint(
            "interval_minutes >= 1 AND interval_minutes <= 1440",
            name="ck_collection_settings_interval_range",
        ),
        sa.CheckConstraint(
            "per_feed_limit >= 1 AND per_feed_limit <= 200",
            name="ck_collection_settings_limit_range",
        ),
    )
    op.execute("INSERT INTO collection_settings (id) VALUES (1)")


def downgrade() -> None:
    op.drop_table("collection_settings")
