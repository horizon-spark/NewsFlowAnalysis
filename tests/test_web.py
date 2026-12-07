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
    OtherReason,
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


def _seed_event(session: Session, *, needs_review: bool = False) -> tuple[Event, Article]:
    event = Event(
        kind=EventKind.INCIDENT,
        hazard_class=HazardClass.TECHNOGENIC,
        status=EventStatus.OPEN,
        title="Авария на теплотрассе",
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
        title="Авария на теплотрассе",
        lead="Без тепла остались жители микрорайона",
        body="Тестовое тело",
        published_at=datetime(2026, 11, 26, 12, tzinfo=UTC),
        content_hash=hashlib.sha256(f"seed-{event.id}".encode()).hexdigest(),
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


def test_overview_and_csv_exports(connection: Connection) -> None:
    with Session(bind=connection) as session:
        event, article = _seed_event(session)

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            client = TestClient(app)
            overview = client.get("/overview")
            events_csv = client.get("/export/events.csv")
            articles_csv = client.get("/export/articles.csv")
        finally:
            app.dependency_overrides.clear()

    assert overview.status_code == 200
    assert "Обзор пайплайна" in overview.text
    assert "Авария на теплотрассе" in overview.text
    assert events_csv.status_code == 200
    assert "id;kind;hazard_class" in events_csv.text
    assert "Авария на теплотрассе" in events_csv.text
    assert articles_csv.status_code == 200
    assert article.title in articles_csv.text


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
        finally:
            app.dependency_overrides.clear()

    assert relevant_page.status_code == 200
    assert article.title in relevant_page.text
    assert irrelevant.title not in relevant_page.text
    assert f"/events/{event.id}" in relevant_page.text
    assert irrelevant_page.status_code == 200
    assert irrelevant.title in irrelevant_page.text


def test_review_changes_class_and_closes_queue(connection: Connection) -> None:
    with Session(bind=connection) as session:
        event, _ = _seed_event(session, needs_review=True)

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            client = TestClient(app)
            response = client.post(
                f"/events/{event.id}/review",
                data={"hazard_class": "fire", "action": "approve"},
                follow_redirects=False,
            )
        finally:
            app.dependency_overrides.clear()

        session.expire_all()
        updated = session.get(Event, event.id)

    assert response.status_code == 303
    assert updated is not None
    assert updated.hazard_class == HazardClass.FIRE
    assert updated.other_reason is None
    assert updated.needs_review is False


def test_review_other_sets_low_confidence_reason(connection: Connection) -> None:
    with Session(bind=connection) as session:
        event, _ = _seed_event(session, needs_review=True)

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            client = TestClient(app)
            response = client.post(
                f"/events/{event.id}/review",
                data={"hazard_class": "other", "action": "save"},
                follow_redirects=False,
            )
        finally:
            app.dependency_overrides.clear()

        session.expire_all()
        updated = session.get(Event, event.id)

    assert response.status_code == 303
    assert updated is not None
    assert updated.hazard_class == HazardClass.OTHER
    assert updated.other_reason == OtherReason.LOW_CONFIDENCE
    assert updated.needs_review is True


def test_review_rejects_other_class_for_warning(connection: Connection) -> None:
    with Session(bind=connection) as session:
        event = Event(
            kind=EventKind.WARNING,
            hazard_class=None,
            status=EventStatus.OPEN,
            title="Прогноз ЧС",
            occurred_at=datetime(2026, 11, 26, 12, tzinfo=UTC),
            credibility=0.5,
            resonance=1.0,
            centroid_n=0,
        )
        session.add(event)
        session.flush()

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            client = TestClient(app)
            response = client.post(
                f"/events/{event.id}/review",
                data={"hazard_class": "other", "action": "save"},
                follow_redirects=False,
            )
        finally:
            app.dependency_overrides.clear()

    assert response.status_code == 400
