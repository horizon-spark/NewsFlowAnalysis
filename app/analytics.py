"""Сводные показатели пайплайна и здоровье источников.

Модуль намеренно не знает о шаблонах: он возвращает простые структуры,
которые UI раскладывает по карточкам и этапам конвейера.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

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


@dataclass(frozen=True)
class FunnelStep:
    label: str
    value: int
    share: float
    hint: str


@dataclass(frozen=True)
class DailyPoint:
    day: date
    articles: int
    relevant: int
    events: int
    article_height: float
    relevant_height: float
    event_height: float


@dataclass(frozen=True)
class DailyActivity:
    points: list[DailyPoint]
    total_articles: int
    total_relevant: int
    total_events: int


@dataclass(frozen=True)
class SourceHealth:
    source: str
    articles: int
    relevant: int
    events: int
    unprocessed: int
    latest_published: datetime | None
    latest_fetched: datetime | None
    freshness_days: int | None
    relevant_share: float
    status: str
    status_label: str
    status_hint: str


_STATUS_LABELS = {
    "ok": "В норме",
    "lagging": "Отстаёт",
    "stale": "Устарел",
    "empty": "Нет данных",
}
_STATUS_ORDER = {"stale": 0, "lagging": 1, "empty": 2, "ok": 3}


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


def daily_activity(session: Session, days: int = 14) -> DailyActivity:
    article_rows = session.execute(
        select(
            func.date(Article.processed_at).label("day"),
            func.count().label("articles"),
            func.count().filter(Article.is_relevant.is_(True)).label("relevant"),
        )
        .where(Article.processed_at.is_not(None))
        .group_by(func.date(Article.processed_at))
    ).all()
    event_rows = session.execute(
        select(func.date(Event.created_at).label("day"), func.count().label("events")).group_by(
            func.date(Event.created_at)
        )
    ).all()

    def _as_date(value) -> date:
        return date.fromisoformat(value) if isinstance(value, str) else value

    articles = {
        _as_date(row.day): (int(row.articles or 0), int(row.relevant or 0)) for row in article_rows
    }
    events = {_as_date(row.day): int(row.events or 0) for row in event_rows}
    all_days = set(articles) | set(events)
    if not all_days:
        return DailyActivity(points=[], total_articles=0, total_relevant=0, total_events=0)

    latest = max(all_days)
    earliest = min(all_days)
    span = min(days, max((latest - earliest).days + 1, 1))
    start = latest - timedelta(days=span - 1)

    points: list[DailyPoint] = []
    max_articles = max(
        (articles.get(start + timedelta(days=index), (0, 0))[0] for index in range(span)), default=0
    )
    max_events = max(
        (events.get(start + timedelta(days=index), 0) for index in range(span)), default=0
    )

    for index in range(span):
        day = start + timedelta(days=index)
        article_count, relevant_count = articles.get(day, (0, 0))
        event_count = events.get(day, 0)
        points.append(
            DailyPoint(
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

    return DailyActivity(
        points=points,
        total_articles=sum(point.articles for point in points),
        total_relevant=sum(point.relevant for point in points),
        total_events=sum(point.events for point in points),
    )


def flow_data(session: Session) -> dict:
    snap = snapshot(session)
    return {
        "snapshot": snap,
        "funnel": funnel(snap),
        "daily": daily_activity(session),
    }


def _health_status(articles: int, freshness_days: int | None) -> tuple[str, str, str]:
    if articles == 0:
        return "empty", _STATUS_LABELS["empty"], "Статей в базе нет"
    if freshness_days is None:
        return "empty", _STATUS_LABELS["empty"], "Нет даты публикации"
    if freshness_days <= 1:
        return "ok", _STATUS_LABELS["ok"], "Публикации поступают"
    if freshness_days <= 7:
        return (
            "lagging",
            _STATUS_LABELS["lagging"],
            f"Последняя публикация {freshness_days} дн. назад",
        )
    return (
        "stale",
        _STATUS_LABELS["stale"],
        f"Нет новых публикаций {freshness_days} дн.",
    )


def source_health_list(session: Session) -> list[SourceHealth]:
    global_latest = session.scalar(
        select(func.max(func.coalesce(Article.published_at, Article.fetched_at)))
    )
    if isinstance(global_latest, str):
        global_latest = datetime.fromisoformat(global_latest)
    reference_date: date | None = global_latest.date() if global_latest else None

    rows = session.execute(
        select(
            Article.source,
            func.count(Article.id).label("articles"),
            func.count(Article.id).filter(Article.is_relevant.is_(True)).label("relevant"),
            func.count(distinct(ArticleMention.event_id)).label("events"),
            func.count(Article.id).filter(Article.processed_at.is_(None)).label("unprocessed"),
            func.max(Article.published_at).label("latest_published"),
            func.max(Article.fetched_at).label("latest_fetched"),
        )
        .outerjoin(ArticleMention, ArticleMention.article_id == Article.id)
        .group_by(Article.source)
    ).all()

    items: list[SourceHealth] = []
    for row in rows:
        source = row.source or "неизвестен"
        articles = int(row.articles or 0)
        latest_published = row.latest_published
        latest_fetched = row.latest_fetched
        latest_at = latest_published or latest_fetched
        freshness_days = (
            (reference_date - latest_at.date()).days
            if reference_date is not None and latest_at is not None
            else None
        )
        status, status_label, status_hint = _health_status(articles, freshness_days)
        relevant = int(row.relevant or 0)
        items.append(
            SourceHealth(
                source=source,
                articles=articles,
                relevant=relevant,
                events=int(row.events or 0),
                unprocessed=int(row.unprocessed or 0),
                latest_published=latest_published,
                latest_fetched=latest_fetched,
                freshness_days=freshness_days,
                relevant_share=round(relevant / articles * 100, 1) if articles else 0.0,
                status=status,
                status_label=status_label,
                status_hint=status_hint,
            )
        )

    return sorted(
        items,
        key=lambda item: (_STATUS_ORDER[item.status], -item.articles, item.source),
    )
