"""add article analysis fields

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-26

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("articles", sa.Column("is_relevant", sa.Boolean(), nullable=True))
    op.add_column("articles", sa.Column("predicted_class", sa.Text(), nullable=True))
    op.add_column("articles", sa.Column("predicted_role", sa.Text(), nullable=True))
    op.add_column(
        "articles",
        sa.Column(
            "analysis",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column("articles", sa.Column("analysis_version", sa.Text(), nullable=True))
    op.create_index(
        "idx_articles_unprocessed",
        "articles",
        ["id"],
        postgresql_where=sa.text("processed_at IS NULL"),
    )
    op.create_index(
        "idx_articles_relevant",
        "articles",
        ["is_relevant"],
        postgresql_where=sa.text("is_relevant IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("idx_articles_relevant", table_name="articles")
    op.drop_index("idx_articles_unprocessed", table_name="articles")
    op.drop_column("articles", "analysis_version")
    op.drop_column("articles", "analysis")
    op.drop_column("articles", "predicted_role")
    op.drop_column("articles", "predicted_class")
    op.drop_column("articles", "is_relevant")
    op.drop_column("articles", "processed_at")
