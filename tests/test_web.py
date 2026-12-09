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


def _seed_event(
    session: Session, *, suffix: str = "", needs_review: bool = False
) -> tuple[Event, Article]:
    title = "Авария на теплотрассе" + suffix
    event = Event(
        kind=EventKind.INCIDENT,
        hazard_class=HazardClass.TECHNOGENIC,
        status=EventStatus.OPEN,
        title=title,
        geo="ru-ivanovo",
        occurred_at=datetime(2026, 11, 26, 12, tzinfo=UTC),
        severity={"affected": 4000},
        credibility=0.5,
        resonance=1.2,
        needs_review=needs_review,
        centroid_n=0,
    )
    session.add(event)
    session.flush()

    article = Article(
        url=f"https://example.com/seed-{event.id}",
        source="Тест",
        title=title,
        lead="Без тепла остались жители микрорайона",
        body="Тестовое тело",
        published_at=datetime(2026, 11, 26, 12, tzinfo=UTC),
        content_hash=hashlib.sha256(f"seed-{event.id}-{suffix}".encode()).hexdigest(),
        processed_at=datetime(2026, 11, 26, 12, tzinfo=UTC),
        is_relevant=True,
        predicted_role="incident",
        predicted_class="technogenic",
        analysis={"score": 0.7, "reasons": ["role:incident", "class:technogenic"]},
    )
    session.add(article)
    session.flush()
    session.add(ArticleMention(article_id=article.id, event_id=event.id, role=ArticleRole.INCIDENT))
    session.flush()
    return event, article


def test_index_and_event_detail(connection: Connection) -> None:
    with Session(bind=connection) as session:
        event, _ = _seed_event(session)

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
    assert "Авария на теплотрассе" in index.text
    assert "Ревью" in index.text
    assert detail.status_code == 200
    assert "Авария на теплотрассе" in detail.text
    assert "Без тепла остались жители микрорайона" in detail.text
    assert "Сохранить класс" not in detail.text


def test_review_filter_and_badge(connection: Connection) -> None:
    with Session(bind=connection) as session:
        normal, _ = _seed_event(session, suffix=" обычная")
        reviewed, _ = _seed_event(session, suffix=" проверяемая", needs_review=True)

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            client = TestClient(app)
            all_events = client.get("/")
            review_events = client.get("/?review=yes")
            redirect = client.get("/review", follow_redirects=False)
        finally:
            app.dependency_overrides.clear()

    assert all_events.status_code == 200
    assert normal.title in all_events.text
    assert reviewed.title in all_events.text
    assert "badge-review" in all_events.text
    assert "Требуют проверки:" in all_events.text

    assert review_events.status_code == 200
    assert reviewed.title in review_events.text
    assert normal.title not in review_events.text

    assert redirect.status_code == 307
    assert redirect.headers["location"] == "/?review=yes"


def test_flow_page(connection: Connection) -> None:
    with Session(bind=connection) as session:
        _seed_event(session)

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            response = TestClient(app).get("/flow")
        finally:
            app.dependency_overrides.clear()

    assert response.status_code == 200
    assert "Поток данных" in response.text
    assert "Собрано из RSS" in response.text
    assert "Событий-кластеров" in response.text
    assert "Активность по дням" in response.text
    assert "Обработанные статьи" in response.text
    assert "Созданные события" in response.text
    assert "7 дн." in response.text
    assert "Авария на теплотрассе" not in response.text


def test_sources_page_and_source_detail(connection: Connection) -> None:
    with Session(bind=connection) as session:
        event, article = _seed_event(session)

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            client = TestClient(app)
            sources = client.get("/sources")
            detail = client.get("/sources/Тест")
        finally:
            app.dependency_overrides.clear()

    assert sources.status_code == 200
    assert "Тест" in sources.text
    assert "В норме" in sources.text

    assert detail.status_code == 200
    assert article.title in detail.text
    assert f"/events/{event.id}" in detail.text
    assert "События источника" in detail.text


def test_articles_filter_and_event_link(connection: Connection) -> None:
    with Session(bind=connection) as session:
        event, article = _seed_event(session)
        irrelevant = Article(
            url="https://example.com/irrelevant",
            source="Тест",
            title="Спортивный матч завершился победой хозяев",
            body="Тестовое тело",
            published_at=datetime(2026, 11, 25, 12, tzinfo=UTC),
            content_hash=hashlib.sha256(b"irrelevant").hexdigest(),
            is_relevant=False,
            analysis={"reasons": ["domain_out_of_scope"]},
        )
        session.add(irrelevant)
        session.flush()

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            client = TestClient(app)
            relevant_page = client.get("/articles?relevant=yes")
            irrelevant_page = client.get("/articles?relevant=no")
            source_page = client.get("/articles?source=Тест")
        finally:
            app.dependency_overrides.clear()

    assert relevant_page.status_code == 200
    assert "Все статьи" in relevant_page.text
    assert article.title in relevant_page.text
    assert irrelevant.title not in relevant_page.text
    assert f"/events/{event.id}" in relevant_page.text
    assert irrelevant_page.status_code == 200
    assert irrelevant.title in irrelevant_page.text
    assert source_page.status_code == 200
    assert article.title in source_page.text


def test_removed_pages_are_not_available(connection: Connection) -> None:
    def override():
        with Session(bind=connection) as session:
            yield session

    app.dependency_overrides[get_session] = override
    try:
        client = TestClient(app)
        review = client.get("/review", follow_redirects=False)
        assert review.status_code == 307
        assert review.headers["location"] == "/?review=yes"
        assert client.get("/overview").status_code == 404
        assert client.get("/export/events.csv").status_code == 404
        assert client.get("/export/articles.csv").status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_events_and_articles_pagination(connection: Connection) -> None:
    with Session(bind=connection) as session:
        for index in range(1, 12):
            _seed_event(session, suffix=f" №{index:02d}")

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            client = TestClient(app)
            events_first = client.get("/?per_page=10")
            events_second = client.get("/?per_page=10&page=2")
            articles_first = client.get("/articles?per_page=10")
            articles_second = client.get("/articles?per_page=10&page=2")
        finally:
            app.dependency_overrides.clear()

    assert events_first.status_code == 200
    assert "№11" in events_first.text
    assert "№01" not in events_first.text
    assert events_second.status_code == 200
    assert "№01" in events_second.text
    assert "№11" not in events_second.text

    assert articles_first.status_code == 200
    assert "№11" in articles_first.text
    assert "№01" not in articles_first.text
    assert articles_second.status_code == 200
    assert "№01" in articles_second.text
    assert "№11" not in articles_second.text
