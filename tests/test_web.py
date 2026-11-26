from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import Connection
from sqlalchemy.orm import Session

from app.db import get_session
from app.main import app
from app.models import (
    Article,
    ArticleMention,
    ArticleRole,
    Event,
    EventKind,
    EventStatus,
    HazardClass,
)


def test_index_and_event_detail(connection: Connection) -> None:
    with Session(bind=connection) as session:
        event = Event(
            kind=EventKind.INCIDENT,
            hazard_class=HazardClass.FIRE,
            status=EventStatus.OPEN,
            title="Пожар в тестовом городе",
            geo="ru-spb",
            occurred_at=datetime(2026, 11, 26, 10, tzinfo=UTC),
            severity={"injured": 2},
            credibility=0.5,
            resonance=1.2,
            centroid_n=0,
        )
        session.add(event)
        session.flush()

        article = Article(
            url="https://example.com/web-test",
            source="Тест",
            title="Пожар в тестовом городе",
            lead="Тестовый лид",
            body="Тестовое тело",
            published_at=datetime(2026, 11, 26, 10, tzinfo=UTC),
            content_hash=hashlib.sha256(b"web-test").hexdigest(),
        )
        session.add(article)
        session.flush()

        session.add(
            ArticleMention(
                article_id=article.id,
                event_id=event.id,
                role=ArticleRole.INCIDENT,
            )
        )
        session.flush()

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            client = TestClient(app)
            index = client.get("/")
            detail = client.get(f"/events/{event.id}")
        finally:
            app.dependency_overrides.clear()

    assert index.status_code == 200
    assert "Пожар в тестовом городе" in index.text
    assert detail.status_code == 200
    assert "Пожар в тестовом городе" in detail.text
    assert "Тестовый лид" in detail.text
