"""Сводные показатели пайплайна для страницы обзора.

Модуль намеренно не знает о шаблонах: он возвращает простые структуры,
которые UI раскладывает по карточкам и графикам.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.models import Article, ArticleMention, Event, EventKind


@dataclass(frozen=True)
class Snapshot:
    articles: int = 0
    duplicates: int = 0
    unique_articles: int = 0
    processed: int = 0
    unprocessed: int = 0
    relevant: int = 0
    irrelevant: int = 0
    linked_articles: int = 0
    events: int = 0
    incidents: int = 0
    warnings: int = 0
    background: int = 0
    review: int = 0
    official: int = 0
    sources: int = 0

    @property
    def relevant_share(self) -> float:
        base = self.processed or self.articles
        return round(self.relevant / base * 100, 1) if base else 0.0

    @property
    def linked_share(self) -> float:
        return round(self.linked_articles / self.relevant * 100, 1) if self.relevant else 0.0

    @property
    def review_share(self) -> float:
        return round(self.review / self.events * 100, 1) if self.events else 0.0


@dataclass(frozen=True)
class DistributionItem:
    key: str
    value: int
    share: float


@dataclass(frozen=True)
class SourceRow:
    source: str
    articles: int
    relevant: int
    events: int
    share: float


@dataclass(frozen=True)
class TimelinePoint:
    day: date
    articles: int
    relevant: int
    events: int
    article_height: float
    relevant_height: float
    event_height: float


@dataclass(frozen=True)
class FunnelStep:
    label: str
    value: int
    share: float
    hint: str


def snapshot(session: Session) -> Snapshot:
    article_row = session.execute(
        select(
            func.count().label("articles"),
            func.count().filter(Article.duplicate_of.is_not(None)).label("duplicates"),
            func.count().filter(Article.processed_at.is_not(None)).label("processed"),
            func.count().filter(Article.is_relevant.is_(True)).label("relevant"),
            func.count().filter(Article.is_relevant.is_(False)).label("irrelevant"),
            func.count(distinct(Article.source)).label("sources"),
        )
    ).one()

    event_row = session.execute(
        select(
            func.count().label("events"),
            func.count().filter(Event.kind == EventKind.INCIDENT).label("incidents"),
            func.count().filter(Event.kind == EventKind.WARNING).label("warnings"),
            func.count().filter(Event.kind == EventKind.BACKGROUND).label("background"),
            func.count().filter(Event.needs_review.is_(True)).label("review"),
            func.count().filter(Event.official_confirmed.is_(True)).label("official"),
        )
    ).one()

    linked_articles = session.scalar(select(func.count(distinct(ArticleMention.article_id)))) or 0

    return Snapshot(
        articles=int(article_row.articles or 0),
        duplicates=int(article_row.duplicates or 0),
        unique_articles=int((article_row.articles or 0) - (article_row.duplicates or 0)),
        processed=int(article_row.processed or 0),
        unprocessed=int((article_row.articles or 0) - (article_row.processed or 0)),
        relevant=int(article_row.relevant or 0),
        irrelevant=int(article_row.irrelevant or 0),
        linked_articles=int(linked_articles),
        events=int(event_row.events or 0),
        incidents=int(event_row.incidents or 0),
        warnings=int(event_row.warnings or 0),
        background=int(event_row.background or 0),
        review=int(event_row.review or 0),
        official=int(event_row.official or 0),
        sources=int(article_row.sources or 0),
    )


def _distribution(
    rows: list[tuple[str | None, int]], *, empty_key: str = "none"
) -> list[DistributionItem]:
    total = sum(int(value) for _, value in rows)
    items = [
        DistributionItem(
            key=key or empty_key,
            value=int(value),
            share=round(int(value) / total * 100, 1) if total else 0.0,
        )
        for key, value in rows
    ]
    return sorted(items, key=lambda item: (-item.value, item.key))


def events_by_class(session: Session) -> list[DistributionItem]:
    rows = session.execute(
        select(Event.hazard_class, func.count())
        .group_by(Event.hazard_class)
        .order_by(func.count().desc())
    ).all()
    return _distribution([(value.value if value else None, count) for value, count in rows])


def events_by_kind(session: Session) -> list[DistributionItem]:
    rows = session.execute(
        select(Event.kind, func.count()).group_by(Event.kind).order_by(func.count().desc())
    ).all()
    return _distribution([(value.value if value else None, count) for value, count in rows])


def roles_of_relevant(session: Session) -> list[DistributionItem]:
    rows = session.execute(
        select(Article.predicted_role, func.count())
        .where(Article.is_relevant.is_(True))
        .group_by(Article.predicted_role)
        .order_by(func.count().desc())
    ).all()
    return _distribution([(value or None, count) for value, count in rows])


def sources_breakdown(session: Session, limit: int = 12) -> list[SourceRow]:
    rows = session.execute(
        select(
            Article.source,
            func.count(Article.id).label("articles"),
            func.count(Article.id).filter(Article.is_relevant.is_(True)).label("relevant"),
            func.count(distinct(ArticleMention.event_id)).label("events"),
        )
        .outerjoin(ArticleMention, ArticleMention.article_id == Article.id)
        .group_by(Article.source)
        .order_by(func.count(Article.id).desc())
        .limit(limit)
    ).all()

    max_articles = max((int(row.articles or 0) for row in rows), default=0)
    return [
        SourceRow(
            source=row.source or "неизвестен",
            articles=int(row.articles or 0),
            relevant=int(row.relevant or 0),
            events=int(row.events or 0),
            share=round(int(row.articles or 0) / max_articles * 100, 1) if max_articles else 0.0,
        )
        for row in rows
    ]


def timeline(session: Session, days: int = 14) -> list[TimelinePoint]:
    latest = session.scalar(select(func.max(func.date(Article.published_at))))
    if latest is None:
        return []

    if isinstance(latest, str):
        latest = date.fromisoformat(latest)

    earliest = session.scalar(select(func.min(func.date(Article.published_at))))
    if isinstance(earliest, str):
        earliest = date.fromisoformat(earliest)
    if earliest is not None:
        span = (latest - earliest).days + 1
        days = min(days, max(span, 1))

    start = latest - timedelta(days=days - 1)

    article_rows = session.execute(
        select(
            func.date(Article.published_at).label("day"),
            func.count().label("articles"),
            func.count().filter(Article.is_relevant.is_(True)).label("relevant"),
        )
        .where(func.date(Article.published_at) >= start)
        .group_by(func.date(Article.published_at))
    ).all()
    event_rows = session.execute(
        select(func.date(Event.occurred_at).label("day"), func.count().label("events"))
        .where(func.date(Event.occurred_at) >= start)
        .group_by(func.date(Event.occurred_at))
    ).all()

    def _as_date(value) -> date:
        return date.fromisoformat(value) if isinstance(value, str) else value

    articles = {_as_date(row.day): (int(row.articles), int(row.relevant)) for row in article_rows}
    events = {_as_date(row.day): int(row.events) for row in event_rows}
    max_events = max(events.values(), default=0)
    max_articles = max((row[0] for row in articles.values()), default=0)

    points: list[TimelinePoint] = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        article_count, relevant_count = articles.get(day, (0, 0))
        event_count = events.get(day, 0)
        points.append(
            TimelinePoint(
                day=day,
                articles=article_count,
                relevant=relevant_count,
                events=event_count,
                article_height=round(article_count / max_articles * 100, 1)
                if max_articles
                else 0.0,
                relevant_height=round(relevant_count / max_articles * 100, 1)
                if max_articles
                else 0.0,
                event_height=round(event_count / max_events * 100, 1) if max_events else 0.0,
            )
        )
    return points


def funnel(snap: Snapshot) -> list[FunnelStep]:
    def _share(value: int, base: int) -> float:
        return round(value / base * 100, 1) if base else 0.0

    return [
        FunnelStep("Собрано из RSS", snap.articles, 100.0 if snap.articles else 0.0, "все записи"),
        FunnelStep(
            "Уникальных публикаций",
            snap.unique_articles,
            _share(snap.unique_articles, snap.articles),
            "после SimHash-дедупликации",
        ),
        FunnelStep(
            "Прошло фильтр",
            snap.relevant,
            _share(snap.relevant, snap.unique_articles),
            "релевантные опасные явления",
        ),
        FunnelStep(
            "Привязано к событиям",
            snap.linked_articles,
            _share(snap.linked_articles, snap.relevant),
            "incident / update / warning",
        ),
        FunnelStep(
            "Событий-кластеров",
            snap.events,
            _share(snap.events, snap.linked_articles),
            "объединение публикаций",
        ),
    ]


def dashboard(session: Session, *, timeline_days: int = 14) -> dict:
    snap = snapshot(session)
    return {
        "snapshot": snap,
        "class_distribution": events_by_class(session),
        "kind_distribution": events_by_kind(session),
        "role_distribution": roles_of_relevant(session),
        "sources": sources_breakdown(session),
        "timeline": timeline(session, timeline_days),
        "funnel": funnel(snap),
    }
