from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import (
    Article,
    ArticleMention,
    ArticleRole,
    Event,
    EventKind,
    EventStatus,
    HazardClass,
)
from app.pipeline.aggregation import recompute_event
from app.pipeline.analysis import ArticleAnalysis

INCIDENT_WINDOW_DAYS = 3
WARNING_WINDOW_DAYS = 7
INCIDENT_THRESHOLD = 0.78
INCIDENT_UNKNOWN_GEO_THRESHOLD = 0.85
WARNING_THRESHOLD = 0.80
WARNING_NO_GEO_THRESHOLD = 0.90
CANDIDATE_LIMIT = 10


@dataclass(frozen=True)
class ClusterResult:
    event_id: int | None
    created: bool = False
    linked: bool = False
    similarity: float | None = None


def event_kind_for(role: ArticleRole | None) -> EventKind | None:
    if role in (ArticleRole.INCIDENT, ArticleRole.UPDATE):
        return EventKind.INCIDENT
    if role == ArticleRole.WARNING:
        return EventKind.WARNING
    return None


def process_article(
    session: Session,
    article: Article,
    analysis: ArticleAnalysis,
    vector: list[float],
) -> ClusterResult:
    existing = session.execute(
        select(ArticleMention.event_id).where(ArticleMention.article_id == article.id)
    ).scalar_one_or_none()
    if existing is not None:
        return ClusterResult(event_id=existing)

    if not analysis.is_relevant:
        return ClusterResult(event_id=None)

    kind = event_kind_for(analysis.role)
    if kind is None:
        # advice/mention в v0 не создают событие
        return ClusterResult(event_id=None)

    if analysis.hazard_class == HazardClass.OTHER:
        event = _create_event(session, article, analysis, vector, kind=EventKind.INCIDENT)
        return ClusterResult(event_id=event.id, created=True)

    candidate = _find_candidate(session, article, analysis, vector, kind)
    if candidate is not None:
        event, similarity = candidate
        _link(session, event, article, analysis, vector)
        return ClusterResult(event_id=event.id, linked=True, similarity=similarity)

    event = _create_event(session, article, analysis, vector, kind=kind)
    return ClusterResult(event_id=event.id, created=True)


def _find_candidate(
    session: Session,
    article: Article,
    analysis: ArticleAnalysis,
    vector: list[float],
    kind: EventKind,
) -> tuple[Event, float] | None:
    if kind == EventKind.INCIDENT and (analysis.hazard_class is None or analysis.geo is None):
        return None

    anchor = article.published_at or datetime.now(UTC)
    window = WARNING_WINDOW_DAYS if kind == EventKind.WARNING else INCIDENT_WINDOW_DAYS
    distance = Event.centroid_sum.cosine_distance(vector)

    conditions = [
        Event.centroid_sum.is_not(None),
        Event.status == EventStatus.OPEN,
        Event.kind == kind,
        Event.occurred_at >= anchor - timedelta(days=window),
        Event.occurred_at <= anchor + timedelta(days=window),
    ]

    if analysis.hazard_class is None:
        conditions.append(Event.hazard_class.is_(None))
    else:
        conditions.append(Event.hazard_class == analysis.hazard_class)

    if analysis.geo is None:
        conditions.append(Event.geo.is_(None))
    else:
        conditions.append(or_(Event.geo == analysis.geo, Event.geo.is_(None)))

    row = session.execute(
        select(Event, distance.label("distance"))
        .where(*conditions)
        .order_by(distance)
        .limit(CANDIDATE_LIMIT)
    ).first()
    if row is None:
        return None

    event, distance_value = row
    similarity = 1.0 - float(distance_value)

    if kind == EventKind.WARNING:
        threshold = WARNING_NO_GEO_THRESHOLD if analysis.geo is None else WARNING_THRESHOLD
    elif event.geo is None:
        threshold = INCIDENT_UNKNOWN_GEO_THRESHOLD
    else:
        threshold = INCIDENT_THRESHOLD

    if similarity < threshold:
        return None
    return event, round(similarity, 4)


def _create_event(
    session: Session,
    article: Article,
    analysis: ArticleAnalysis,
    vector: list[float],
    *,
    kind: EventKind,
) -> Event:
    event = Event(
        kind=kind,
        hazard_class=analysis.hazard_class,
        other_reason=(
            analysis.other_reason if analysis.hazard_class == HazardClass.OTHER else None
        ),
        status=EventStatus.OPEN,
        title=article.title,
        geo=analysis.geo,
        occurred_at=article.published_at or datetime.now(UTC),
        severity=dict(analysis.severity),
        needs_review=analysis.needs_review,
        centroid_sum=vector,
        centroid_n=1,
    )
    session.add(event)
    session.flush()

    session.add(ArticleMention(article_id=article.id, event_id=event.id, role=analysis.role))
    session.flush()

    recompute_event(session, event)
    return event


def _link(
    session: Session,
    event: Event,
    article: Article,
    analysis: ArticleAnalysis,
    vector: list[float],
) -> None:
    session.add(ArticleMention(article_id=article.id, event_id=event.id, role=analysis.role))
    session.flush()

    severity = dict(event.severity or {})
    for key, value in analysis.severity.items():
        severity[key] = max(float(severity.get(key, 0)), float(value))
    event.severity = severity

    if event.title is None:
        event.title = article.title
    if event.geo is None and analysis.geo is not None:
        event.geo = analysis.geo
    if event.occurred_at is None:
        event.occurred_at = article.published_at or datetime.now(UTC)

    current = list(event.centroid_sum) if event.centroid_sum is not None else [0.0] * len(vector)
    event.centroid_sum = [left + right for left, right in zip(current, vector, strict=True)]
    event.centroid_n = (event.centroid_n or 0) + 1
    event.needs_review = bool(event.needs_review or analysis.needs_review)

    recompute_event(session, event)
