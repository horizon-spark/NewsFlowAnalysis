"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-11-26

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


event_kind = postgresql.ENUM(
    "incident", "warning", "background", name="event_kind", create_type=False
)
hazard_class = postgresql.ENUM(
    "fire",
    "geological",
    "hydrological",
    "meteorological",
    "technogenic",
    "chemical_oil",
    "other",
    name="hazard_class",
    create_type=False,
)
other_reason = postgresql.ENUM(
    "out_of_scope", "low_confidence", "unclassified_ml", name="other_reason", create_type=False
)
article_role = postgresql.ENUM(
    "incident", "update", "warning", "advice", "mention", name="article_role", create_type=False
)
event_cause = postgresql.ENUM(
    "natural", "technogenic", "mixed", name="event_cause", create_type=False
)
event_medium = postgresql.ENUM("air", "land", "water", name="event_medium", create_type=False)
event_status = postgresql.ENUM("open", "closed", name="event_status", create_type=False)

ENUMS = (
    event_kind,
    hazard_class,
    other_reason,
    article_role,
    event_cause,
    event_medium,
    event_status,
)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    bind = op.get_bind()
    for enum in ENUMS:
        enum.create(bind, checkfirst=True)

    op.create_table(
        "articles",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("lead", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("simhash", sa.BigInteger(), nullable=True),
        sa.Column("duplicate_of", sa.BigInteger(), nullable=True),
        sa.Column("embedding", Vector(384), nullable=True),
        sa.Column("embedding_model", sa.Text(), nullable=True),
        sa.Column("pipeline_version", sa.Text(), nullable=False, server_default=sa.text("'dev'")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "duplicate_of IS NULL OR duplicate_of <> id",
            name="ck_articles_duplicate_not_self",
        ),
        sa.CheckConstraint(
            "(embedding IS NULL) = (embedding_model IS NULL)",
            name="ck_articles_embedding_model_consistency",
        ),
        sa.ForeignKeyConstraint(["duplicate_of"], ["articles.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("url"),
        sa.UniqueConstraint("content_hash"),
    )
    op.create_index("idx_articles_source", "articles", ["source"])
    op.create_index("idx_articles_published_at", "articles", ["published_at"])
    op.create_index("idx_articles_simhash", "articles", ["simhash"])
    op.create_index(
        "idx_articles_active",
        "articles",
        ["published_at"],
        postgresql_where=sa.text("duplicate_of IS NULL"),
    )
    op.create_index(
        "idx_articles_embedding",
        "articles",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    op.create_table(
        "events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("kind", event_kind, nullable=False),
        sa.Column("hazard_class", hazard_class, nullable=True),
        sa.Column("other_reason", other_reason, nullable=True),
        sa.Column("status", event_status, nullable=False, server_default=sa.text("'open'")),
        sa.Column("cause", event_cause, nullable=True),
        sa.Column("medium", event_medium, nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("geo", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "severity",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("resonance", sa.Float(), nullable=False, server_default=sa.text("0")),
        sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("mixed_roles", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("centroid_sum", Vector(384), nullable=True),
        sa.Column("centroid_n", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "other_reason IS NULL OR kind = 'incident'",
            name="ck_events_other_reason_only_incident",
        ),
        sa.CheckConstraint(
            "COALESCE(hazard_class = 'other', false) = (other_reason IS NOT NULL)",
            name="ck_events_other_reason_matches_class",
        ),
        sa.CheckConstraint(
            "kind <> 'incident' OR hazard_class IS NOT NULL",
            name="ck_events_incident_requires_hazard_class",
        ),
        sa.CheckConstraint(
            "(centroid_sum IS NULL) = (centroid_n = 0)",
            name="ck_events_centroid_consistency",
        ),
        sa.CheckConstraint("centroid_n >= 0", name="ck_events_centroid_n_non_negative"),
    )
    op.create_index("idx_events_kind", "events", ["kind"])
    op.create_index("idx_events_hazard_class", "events", ["hazard_class"])
    op.create_index("idx_events_occurred_at", "events", ["occurred_at"])
    op.create_index("idx_events_resonance", "events", [sa.text("resonance DESC")])
    op.create_index(
        "idx_events_needs_review",
        "events",
        ["needs_review"],
        postgresql_where=sa.text("needs_review"),
    )
    op.create_index(
        "idx_events_other_reason",
        "events",
        ["other_reason"],
        postgresql_where=sa.text("other_reason IS NOT NULL"),
    )
    op.create_index(
        "idx_events_centroid",
        "events",
        ["centroid_sum"],
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"centroid_sum": "vector_cosine_ops"},
    )

    op.create_table(
        "article_mentions",
        sa.Column("article_id", sa.BigInteger(), nullable=False, autoincrement=False),
        sa.Column("event_id", sa.BigInteger(), nullable=False, autoincrement=False),
        sa.Column("role", article_role, nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column(
            "is_primary",
            sa.Boolean(),
            sa.Computed("role IN ('incident', 'update')", persisted=True),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["article_id"], ["articles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["event_id"], ["events.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("article_id", "event_id", name="pk_article_mentions"),
        sa.CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="ck_article_mentions_confidence_range",
        ),
    )
    op.create_index("idx_mentions_event_id", "article_mentions", ["event_id"])
    op.create_index("idx_mentions_role", "article_mentions", ["role"])
    op.create_index(
        "idx_mentions_primary",
        "article_mentions",
        ["event_id"],
        postgresql_where=sa.text("is_primary"),
    )


def downgrade() -> None:
    op.drop_table("article_mentions")
    op.drop_table("events")
    op.drop_table("articles")

    bind = op.get_bind()
    for enum in reversed(ENUMS):
        enum.drop(bind, checkfirst=True)
