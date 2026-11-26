from __future__ import annotations

import argparse
import logging

from sqlalchemy import delete, update

from app.db import SessionLocal
from app.models import Article, ArticleMention, Event
from app.pipeline.run import run_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="Сборка событий-кластеров из статей")
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="сколько статей обработать; 0 — все необработанные",
    )
    parser.add_argument("--batch-size", type=int, default=32, help="размер батча эмбеддингов")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="удалить события/связи и сбросить обработку статей",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    with SessionLocal() as session:
        if args.reset:
            session.execute(delete(ArticleMention))
            session.execute(delete(Event))
            session.execute(
                update(Article).values(
                    processed_at=None,
                    is_relevant=None,
                    predicted_class=None,
                    predicted_role=None,
                    analysis={},
                    analysis_version=None,
                    embedding=None,
                    embedding_model=None,
                )
            )
            session.commit()
            logging.info("Сброшено: события, связи и статусы обработки статей")

        limit = args.limit or None
        stats = run_pipeline(session, batch_size=args.batch_size, limit=limit)

    print(
        f"Обработано {stats.analyzed}: релевантных {stats.relevant}, "
        f"нерелевантных {stats.irrelevant}; событий создано {stats.created}, "
        f"привязано {stats.linked}, без события {stats.skipped}"
    )


if __name__ == "__main__":
    main()
