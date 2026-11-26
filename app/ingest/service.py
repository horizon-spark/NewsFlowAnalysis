from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.ingest.rss import ParsedArticle
from app.ingest.simhash import MASK64, from_signed_64, to_signed_64
from app.models import Article

PIPELINE_VERSION = "ingest-0.1.0"


@dataclass
class IngestStats:
    fetched: int = 0
    inserted: int = 0
    exact_duplicates: int = 0
    url_duplicates: int = 0
    near_duplicates: int = 0

    def merge(self, other: IngestStats) -> None:
        self.fetched += other.fetched
        self.inserted += other.inserted
        self.exact_duplicates += other.exact_duplicates
        self.url_duplicates += other.url_duplicates
        self.near_duplicates += other.near_duplicates


def persist_articles(
    session: Session,
    articles: Sequence[ParsedArticle],
    *,
    pipeline_version: str = PIPELINE_VERSION,
    duplicate_window_days: int = 7,
    max_hamming: int = 3,
    candidate_limit: int = 2000,
) -> IngestStats:
    """Сохраняет статьи, помечая точные и near-дубликаты.

    Точный дубль (тот же content_hash) не сохраняется. Near-дубль сохраняется
    с duplicate_of, чтобы не потерять охват источника при расчёте резонанса.
    """
    stats = IngestStats(fetched=len(articles))
    cutoff = datetime.now(UTC) - timedelta(days=duplicate_window_days)

    candidates = session.execute(
        select(Article.id, Article.simhash)
        .where(
            Article.simhash.is_not(None),
            Article.created_at >= cutoff,
            Article.duplicate_of.is_(None),
        )
        .order_by(Article.created_at.desc())
        .limit(candidate_limit)
    ).all()
    known: list[tuple[int, int]] = [
        (row.id, from_signed_64(row.simhash)) for row in candidates if row.simhash is not None
    ]

    for article in articles:
        if _find_by(session, Article.content_hash, article.content_hash) is not None:
            stats.exact_duplicates += 1
            continue

        if _find_by(session, Article.url, article.url) is not None:
            stats.url_duplicates += 1
            continue

        value = article.simhash & MASK64
        duplicate_of: int | None = None
        best_distance = max_hamming + 1
        for candidate_id, candidate_hash in known:
            distance = (value ^ candidate_hash).bit_count()
            if distance < best_distance:
                best_distance = distance
                duplicate_of = candidate_id

        if duplicate_of is not None:
            stats.near_duplicates += 1

        inserted_id = session.execute(
            pg_insert(Article)
            .values(
                url=article.url,
                source=article.source,
                title=article.title,
                lead=article.lead,
                body=article.body,
                published_at=article.published_at,
                content_hash=article.content_hash,
                simhash=to_signed_64(value),
                duplicate_of=duplicate_of,
                pipeline_version=pipeline_version,
            )
            .on_conflict_do_nothing()
            .returning(Article.id)
        ).scalar_one_or_none()

        if inserted_id is None:
            stats.exact_duplicates += 1
            continue

        stats.inserted += 1
        if duplicate_of is None:
            known.append((inserted_id, value))

    return stats


def _find_by(session: Session, column, value: str) -> int | None:
    return session.execute(select(Article.id).where(column == value)).scalar_one_or_none()
