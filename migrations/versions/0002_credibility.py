"""add credibility

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-26

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "events",
        sa.Column("credibility", sa.Float(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "events",
        sa.Column("confirmation_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "events",
        sa.Column(
            "official_confirmed", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )
    op.create_check_constraint(
        "ck_events_credibility_range",
        "events",
        "credibility >= 0 AND credibility <= 1",
    )
    op.create_check_constraint(
        "ck_events_confirmation_count_non_negative",
        "events",
        "confirmation_count >= 0",
    )
    op.create_index("idx_events_credibility", "events", [sa.text("credibility DESC")])


def downgrade() -> None:
    op.drop_index("idx_events_credibility", table_name="events")
    op.drop_constraint("ck_events_confirmation_count_non_negative", "events", type_="check")
    op.drop_constraint("ck_events_credibility_range", "events", type_="check")
    op.drop_column("events", "official_confirmed")
    op.drop_column("events", "confirmation_count")
    op.drop_column("events", "credibility")
