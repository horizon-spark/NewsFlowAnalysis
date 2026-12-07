from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, Engine, create_engine, text

# В тестах не запускаем фоновый планировщик: он работал бы с public-схемой.
os.environ["SCHEDULER_ENABLED"] = "false"

from app.config import settings
from app.models import Base

TEST_DATABASE_URL = settings.database_url


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    admin = create_engine(TEST_DATABASE_URL, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        admin.dispose()
        pytest.skip(f"PostgreSQL недоступен ({exc}); запустите `docker compose up -d db`")

    schema = f"test_{uuid.uuid4().hex[:8]}"
    with admin.connect() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))

    test_engine = create_engine(
        TEST_DATABASE_URL,
        connect_args={"options": f"-csearch_path={schema},public"},
    )
    try:
        # checkfirst=True увидел бы таблицы public через search_path и не создал
        # изолированные таблицы в тестовой схеме — тесты писали бы в public.
        Base.metadata.create_all(test_engine, checkfirst=False)
        yield test_engine
    finally:
        test_engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def connection(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()
