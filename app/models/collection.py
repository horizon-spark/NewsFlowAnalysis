from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Identity, Integer, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class CollectionSettings(Base):
    """Единственная строка с настройками автоматического сбора."""

    __tablename__ = "collection_settings"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)

    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    interval_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("60")
    )
    per_feed_limit: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("50"))
    feed_names: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    run_pipeline: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(Text)
    last_message: Mapped[str | None] = mapped_column(Text)
    last_inserted: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    last_events: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint("id = 1", name="ck_collection_settings_singleton"),
        CheckConstraint(
            "interval_minutes >= 1 AND interval_minutes <= 1440",
            name="ck_collection_settings_interval_range",
        ),
        CheckConstraint(
            "per_feed_limit >= 1 AND per_feed_limit <= 200",
            name="ck_collection_settings_limit_range",
        ),
    )
