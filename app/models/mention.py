from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.enums import ArticleRole, enum_type


class ArticleMention(Base):
    """Связь статья–событие: роль принадлежит связи, а не статье."""

    __tablename__ = "article_mentions"

    article_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("articles.id", ondelete="CASCADE"),
        nullable=False,
        autoincrement=False,
    )
    event_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False,
        autoincrement=False,
    )
    role: Mapped[ArticleRole] = mapped_column(
        enum_type(ArticleRole, "article_role"), nullable=False
    )
    confidence: Mapped[float | None] = mapped_column(Float)
    # Вычисляется из role, поэтому не может разъехаться с ней.
    is_primary: Mapped[bool] = mapped_column(
        Boolean,
        Computed("role IN ('incident', 'update')", persisted=True),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        PrimaryKeyConstraint("article_id", "event_id", name="pk_article_mentions"),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="ck_article_mentions_confidence_range",
        ),
        Index("idx_mentions_event_id", "event_id"),
        Index("idx_mentions_role", "role"),
        Index("idx_mentions_primary", "event_id", postgresql_where=text("is_primary")),
    )
