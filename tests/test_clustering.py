from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from sqlalchemy import Connection, func, select
from sqlalchemy.orm import Session

from app.models import Article, ArticleMention, Event
from app.pipeline.analysis import analyze
from app.pipeline.clustering import process_article

VECTOR = [0.1] * 384
PUBLISHED = datetime(2026, 11, 26, 10, tzinfo=UTC)


def _article(session: Session, url: str, title: str) -> Article:
    article = Article(
        url=url,
        source="Тест",
        title=title,
        lead=title,
        body=title,
        published_at=PUBLISHED,
        content_hash=hashlib.sha256(url.encode()).hexdigest(),
    )
    session.add(article)
    session.flush()
    return article


def test_clusters_same_event_and_splits_by_geo(connection: Connection) -> None:
    with Session(bind=connection) as session:
        first = _article(
            session,
            "https://example.com/1",
            "В Петербурге локализовали пожар в клинике",
        )
        second = _article(
            session,
            "https://example.com/2",
            "В Петербурге локализовали пожар в клинике №2",
        )
        third = _article(
            session,
            "https://example.com/3",
            "В Волгограде загорелась квартира",
        )

        first_result = process_article(session, first, analyze(first.title, first.body), VECTOR)
        second_result = process_article(session, second, analyze(second.title, second.body), VECTOR)
        third_result = process_article(session, third, analyze(third.title, third.body), VECTOR)

        events = session.execute(select(Event).order_by(Event.id)).scalars().all()
        mentions = session.execute(select(func.count()).select_from(ArticleMention)).scalar_one()

    assert first_result.created is True
    assert second_result.linked is True
    assert second_result.event_id == first_result.event_id
    assert third_result.created is True
    assert third_result.event_id != first_result.event_id
    assert len(events) == 2
    assert mentions == 3
    assert events[0].centroid_n == 2
