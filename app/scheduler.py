from __future__ import annotations

import asyncio
import logging

from app.collection import collection_is_running, is_due, load_settings, run_collection_once
from app.db import SessionLocal

logger = logging.getLogger("app.scheduler")

POLL_SECONDS = 15


def scheduler_tick() -> None:
    with SessionLocal() as session:
        settings = load_settings(session)
        if not settings.enabled:
            return
        if collection_is_running():
            return
        if is_due(settings):
            run_collection_once(trigger="schedule")


async def scheduler_loop(stop_event: asyncio.Event) -> None:
    logger.info("Планировщик автоматического сбора запущен")
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(scheduler_tick)
        except Exception:  # noqa: BLE001
            logger.exception("Ошибка планировщика сбора")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=POLL_SECONDS)
        except TimeoutError:
            pass
    logger.info("Планировщик автоматического сбора остановлен")
