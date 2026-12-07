from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.ingest.feeds import FEEDS, Feed
from app.ingest.rss import fetch_feed
from app.ingest.service import IngestStats, persist_articles
from app.models import CollectionSettings

logger = logging.getLogger("app.collection")

_run_lock = threading.Lock()


@dataclass(frozen=True)
class CollectionRunResult:
    status: str
    message: str
    inserted: int = 0
    events: int = 0
    feeds_ok: int = 0
    feeds_total: int = 0


def load_settings(session: Session) -> CollectionSettings:
    settings = session.get(CollectionSettings, 1)
    if settings is None:
        settings = CollectionSettings(id=1)
        session.add(settings)
        session.commit()
        session.refresh(settings)
    return settings


def all_feed_names() -> set[str]:
    return {feed.name for feed in FEEDS}


def selected_feed_names(settings: CollectionSettings) -> set[str]:
    names = set(settings.feed_names or [])
    return names & all_feed_names() or all_feed_names()


def resolve_feeds(settings: CollectionSettings) -> list[Feed]:
    selected = selected_feed_names(settings)
    return [feed for feed in FEEDS if feed.name in selected]


def next_run_at(settings: CollectionSettings) -> datetime | None:
    if not settings.enabled:
        return None
    if settings.last_run_at is None:
        return datetime.now(UTC)
    return settings.last_run_at + timedelta(minutes=settings.interval_minutes)


def is_due(settings: CollectionSettings, *, now: datetime | None = None) -> bool:
    if not settings.enabled:
        return False
    if settings.last_run_at is None:
        return True
    moment = now or datetime.now(UTC)
    scheduled = settings.last_run_at + timedelta(minutes=settings.interval_minutes)
    return scheduled <= moment


def collection_is_running() -> bool:
    return _run_lock.locked()


def run_collection_once(*, trigger: str = "manual") -> CollectionRunResult:
    if not _run_lock.acquire(blocking=False):
        return CollectionRunResult(status="busy", message="Сбор уже выполняется")

    started_at = datetime.now(UTC)
    try:
        with SessionLocal() as session:
            settings = load_settings(session)
            settings.last_run_at = started_at
            settings.last_status = "running"
            settings.last_message = "Сбор запущен"
            session.commit()

            feeds = resolve_feeds(settings)
            total = IngestStats()
            errors: list[str] = []
            feeds_ok = 0

            for feed in feeds:
                try:
                    parsed = fetch_feed(feed, limit=settings.per_feed_limit)
                    stats = persist_articles(session, parsed)
                    session.commit()
                except Exception as exc:  # noqa: BLE001
                    session.rollback()
                    errors.append(f"{feed.name}: {exc}")
                    logger.exception("Не удалось обработать фид %s", feed.name)
                    continue
                feeds_ok += 1
                total.merge(stats)

            pipeline_stats = None
            if settings.run_pipeline:
                try:
                    # Импорт ленивый: UI должен работать и без установленного ML-extra.
                    from app.pipeline.run import run_pipeline

                    pipeline_stats = run_pipeline(session)
                except Exception as exc:  # noqa: BLE001
                    session.rollback()
                    errors.append(f"pipeline: {exc}")
                    logger.exception("Не удалось запустить пайплайн")

            if errors and feeds_ok == 0:
                status = "error"
            elif errors:
                status = "partial"
            else:
                status = "success"

            created = pipeline_stats.created if pipeline_stats is not None else 0
            message_parts = [
                f"фидов: {feeds_ok}/{len(feeds)}",
                f"новых статей: {total.inserted}",
                f"событий: {created}",
            ]
            if errors:
                message_parts.append(f"ошибок: {len(errors)}")
            message = "; ".join(message_parts)

            settings.last_finished_at = datetime.now(UTC)
            settings.last_status = status
            settings.last_message = message
            settings.last_inserted = total.inserted
            settings.last_events = created
            session.commit()

            logger.info("Сбор завершён (%s): %s", trigger, message)
            return CollectionRunResult(
                status=status,
                message=message,
                inserted=total.inserted,
                events=created,
                feeds_ok=feeds_ok,
                feeds_total=len(feeds),
            )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Сбор не удался")
        try:
            with SessionLocal() as session:
                settings = load_settings(session)
                settings.last_finished_at = datetime.now(UTC)
                settings.last_status = "error"
                settings.last_message = f"Сбор не удался: {exc}"
                session.commit()
        except Exception:  # noqa: BLE001
            logger.exception("Не удалось сохранить статус ошибки")
        return CollectionRunResult(status="error", message=f"Сбор не удался: {exc}")
    finally:
        _run_lock.release()
