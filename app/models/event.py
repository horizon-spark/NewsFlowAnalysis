from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    Identity,
    Index,
    Integer,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.enums import (
    EventCause,
    EventKind,
    EventMedium,
    EventStatus,
    HazardClass,
    OtherReason,
    enum_type,
)


class Event(Base):
    """Кластер публикаций об одном инциденте, предупреждении или фоновом процессе."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)

    kind: Mapped[EventKind] = mapped_column(enum_type(EventKind, "event_kind"), nullable=False)
    hazard_class: Mapped[HazardClass | None] = mapped_column(
        enum_type(HazardClass, "hazard_class"), nullable=True
    )
    other_reason: Mapped[OtherReason | None] = mapped_column(
        enum_type(OtherReason, "other_reason"), nullable=True
    )

    status: Mapped[EventStatus] = mapped_column(
        enum_type(EventStatus, "event_status"), nullable=False, server_default=text("'open'")
    )
    cause: Mapped[EventCause | None] = mapped_column(enum_type(EventCause, "event_cause"))
    medium: Mapped[EventMedium | None] = mapped_column(enum_type(EventMedium, "event_medium"))

    title: Mapped[str | None] = mapped_column(Text)
    geo: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    severity: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    resonance: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))

    # Достоверность — отдельная ось от резонанса: заметность не равна доверию.
    # Эвристика: независимые источники + официальное подтверждение + вес источника.
    credibility: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))
    confirmation_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    official_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )

    needs_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    mixed_roles: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    # Сумма L2-нормированных векторов статей, а не среднее: обновляется точно за O(1),
    # а косинусная дистанция pgvector нормирует вектор сама.
    centroid_sum: Mapped[list[float] | None] = mapped_column(Vector(384))
    centroid_n: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "other_reason IS NULL OR kind = 'incident'",
            name="ck_events_other_reason_only_incident",
        ),
        CheckConstraint(
            "COALESCE(hazard_class = 'other', false) = (other_reason IS NOT NULL)",
            name="ck_events_other_reason_matches_class",
        ),
        CheckConstraint(
            "kind <> 'incident' OR hazard_class IS NOT NULL",
            name="ck_events_incident_requires_hazard_class",
        ),
        CheckConstraint(
            "(centroid_sum IS NULL) = (centroid_n = 0)",
            name="ck_events_centroid_consistency",
        ),
        CheckConstraint("centroid_n >= 0", name="ck_events_centroid_n_non_negative"),
        CheckConstraint(
            "credibility >= 0 AND credibility <= 1",
            name="ck_events_credibility_range",
        ),
        CheckConstraint(
            "confirmation_count >= 0",
            name="ck_events_confirmation_count_non_negative",
        ),
        Index("idx_events_kind", "kind"),
        Index("idx_events_hazard_class", "hazard_class"),
        Index("idx_events_occurred_at", "occurred_at"),
        Index("idx_events_resonance", text("resonance DESC")),
        Index("idx_events_credibility", text("credibility DESC")),
        Index("idx_events_needs_review", "needs_review", postgresql_where=text("needs_review")),
        Index(
            "idx_events_other_reason",
            "other_reason",
            postgresql_where=text("other_reason IS NOT NULL"),
        ),
        Index(
            "idx_events_centroid",
            "centroid_sum",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"centroid_sum": "vector_cosine_ops"},
        ),
    )
