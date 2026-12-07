from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import Connection
from sqlalchemy.orm import Session

from app.collection import is_due
from app.db import get_session
from app.main import app
from app.models import CollectionSettings


def test_collection_page_renders(connection: Connection) -> None:
    with Session(bind=connection) as session:

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            response = TestClient(app).get("/collection")
        finally:
            app.dependency_overrides.clear()

    assert response.status_code == 200
    assert "Автоматический сбор" in response.text
    assert "Запустить сейчас" in response.text


def test_collection_settings_can_be_saved(connection: Connection) -> None:
    with Session(bind=connection) as session:

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            response = TestClient(app).post(
                "/collection",
                data={
                    "enabled": "on",
                    "interval_minutes": "15",
                    "per_feed_limit": "10",
                    "run_pipeline": "on",
                    "feed": ["tass", "ria"],
                },
                follow_redirects=False,
            )
        finally:
            app.dependency_overrides.clear()

        session.expire_all()
        saved = session.get(CollectionSettings, 1)

    assert response.status_code == 303
    assert response.headers["location"] == "/collection?saved=1"
    assert saved is not None
    assert saved.enabled is True
    assert saved.interval_minutes == 15
    assert saved.per_feed_limit == 10
    assert saved.run_pipeline is True
    assert saved.feed_names == ["tass", "ria"]


def test_collection_requires_at_least_one_feed(connection: Connection) -> None:
    with Session(bind=connection) as session:

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            response = TestClient(app).post(
                "/collection",
                data={
                    "interval_minutes": "60",
                    "per_feed_limit": "50",
                },
                follow_redirects=False,
            )
        finally:
            app.dependency_overrides.clear()

    assert response.status_code == 400


def test_run_now_schedules_background_task(connection: Connection, monkeypatch) -> None:
    calls: list[str] = []

    def fake_run(**kwargs):
        calls.append(kwargs.get("trigger", ""))

    monkeypatch.setattr("app.main.run_collection_once", fake_run)

    with Session(bind=connection) as session:

        def override():
            yield session

        app.dependency_overrides[get_session] = override
        try:
            response = TestClient(app).post("/collection/run", follow_redirects=False)
        finally:
            app.dependency_overrides.clear()

    assert response.status_code == 303
    assert response.headers["location"] == "/collection?started=1"
    assert calls == ["manual"]


def test_is_due_respects_enabled_flag_and_interval() -> None:
    now = datetime(2026, 12, 7, 12, tzinfo=UTC)
    disabled = CollectionSettings(enabled=False, last_run_at=None)
    never_run = CollectionSettings(enabled=True, last_run_at=None)
    recent = CollectionSettings(
        enabled=True,
        interval_minutes=60,
        last_run_at=now - timedelta(minutes=10),
    )
    due = CollectionSettings(
        enabled=True,
        interval_minutes=60,
        last_run_at=now - timedelta(minutes=61),
    )

    assert is_due(disabled, now=now) is False
    assert is_due(never_run, now=now) is True
    assert is_due(recent, now=now) is False
    assert is_due(due, now=now) is True
