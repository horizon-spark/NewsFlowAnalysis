from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Article(Base):
    """Сырьё: публикация как она пришла из источника, без привязки к событию."""

    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)

    url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    source: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    lead: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    content_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    simhash: Mapped[int | None] = mapped_column(BigInteger)
    duplicate_of: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("articles.id", ondelete="SET NULL")
    )

    embedding: Mapped[list[float] | None] = mapped_column(Vector(384))
    embedding_model: Mapped[str | None] = mapped_column(Text)

    pipeline_version: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'dev'")
    )

    # Диагностика пайплайна: не доменная роль, а результат обработки статьи.
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_relevant: Mapped[bool | None] = mapped_column(Boolean)
    predicted_class: Mapped[str | None] = mapped_column(Text)
    predicted_role: Mapped[str | None] = mapped_column(Text)
    analysis: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    analysis_version: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "duplicate_of IS NULL OR duplicate_of <> id",
            name="ck_articles_duplicate_not_self",
        ),
        CheckConstraint(
            "(embedding IS NULL) = (embedding_model IS NULL)",
            name="ck_articles_embedding_model_consistency",
        ),
        Index("idx_articles_source", "source"),
        Index("idx_articles_published_at", "published_at"),
        Index("idx_articles_simhash", "simhash"),
        Index(
            "idx_articles_active",
            "published_at",
            postgresql_where=text("duplicate_of IS NULL"),
        ),
        Index(
            "idx_articles_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index(
            "idx_articles_unprocessed",
            "id",
            postgresql_where=text("processed_at IS NULL"),
        ),
        Index(
            "idx_articles_relevant",
            "is_relevant",
            postgresql_where=text("is_relevant IS NOT NULL"),
        ),
    )
