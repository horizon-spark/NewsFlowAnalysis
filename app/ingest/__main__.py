from __future__ import annotations

import argparse
import logging

from app.db import SessionLocal
from app.ingest.feeds import FEEDS
from app.ingest.rss import fetch_feed
from app.ingest.service import IngestStats, persist_articles

logger = logging.getLogger("app.ingest")


def main() -> None:
    parser = argparse.ArgumentParser(description="Загрузка RSS-лент в таблицу articles")
    parser.add_argument(
        "--feed",
        action="append",
        metavar="NAME",
        help="имя фида, можно указать несколько раз",
    )
    parser.add_argument("--limit", type=int, default=50, help="максимум записей на фид")
    parser.add_argument("--all", action="store_true", help="обработать все фиды")
    args = parser.parse_args()

    known_names = {feed.name for feed in FEEDS}
    requested = set(args.feed or ())
    unknown = requested - known_names
    if unknown:
        parser.error(f"неизвестный фид: {', '.join(sorted(unknown))}")

    selected = [feed for feed in FEEDS if args.all or not args.feed or feed.name in requested]
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    total = IngestStats()
    with SessionLocal() as session:
        for feed in selected:
            logger.info("Загружаю %s (%s)", feed.name, feed.url)
            try:
                parsed = fetch_feed(feed, limit=args.limit)
            except Exception:
                logger.exception("Не удалось загрузить %s", feed.name)
                continue

            stats = persist_articles(session, parsed)
            session.commit()
            total.merge(stats)
            logger.info(
                "%s: получено %d, новых %d, точных дублей %d, URL-дублей %d, near-дублей %d",
                feed.name,
                stats.fetched,
                stats.inserted,
                stats.exact_duplicates,
                stats.url_duplicates,
                stats.near_duplicates,
            )

    print(
        f"Итого: получено {total.fetched}, новых {total.inserted}, "
        f"точных дублей {total.exact_duplicates}, URL-дублей {total.url_duplicates}, "
        f"near-дублей {total.near_duplicates}"
    )


if __name__ == "__main__":
    main()
