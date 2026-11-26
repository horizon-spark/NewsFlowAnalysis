from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Article
from app.pipeline.analysis import analyze
from app.pipeline.clustering import process_article
from app.pipeline.embeddings import encode

logger = logging.getLogger("app.pipeline")
PIPELINE_VERSION = "pipeline-0.1"


@dataclass
class PipelineStats:
    analyzed: int = 0
    relevant: int = 0
    irrelevant: int = 0
    created: int = 0
    linked: int = 0
    skipped: int = 0


def run_pipeline(
    session: Session,
    *,
    batch_size: int = 32,
    limit: int | None = None,
) -> PipelineStats:
    stats = PipelineStats()

    while True:
        if limit is not None:
            remaining = limit - stats.analyzed
            if remaining <= 0:
                break
            current_batch = min(batch_size, remaining)
        else:
            current_batch = batch_size

        articles = (
            session.execute(
                select(Article)
                .where(Article.processed_at.is_(None))
                .order_by(Article.id)
                .limit(current_batch)
            )
            .scalars()
            .all()
        )
        if not articles:
            break

        _process_batch(session, articles, stats)
        session.commit()
        logger.info(
            "batch: analyzed=%d relevant=%d created=%d linked=%d skipped=%d",
            stats.analyzed,
            stats.relevant,
            stats.created,
            stats.linked,
            stats.skipped,
        )

    return stats


def _process_batch(
    session: Session,
    articles: list[Article],
    stats: PipelineStats,
) -> None:
    analyses = [(article, analyze(article.title, article.body)) for article in articles]
    stats.analyzed += len(analyses)

    relevant = [(article, analysis) for article, analysis in analyses if analysis.is_relevant]
    stats.relevant += len(relevant)
    stats.irrelevant += len(analyses) - len(relevant)

    texts = [f"{article.title}\n{article.lead or ''}" for article, _ in relevant]
    vectors = encode(texts) if texts else []

    for (article, analysis), vector in zip(relevant, vectors, strict=True):
        result = process_article(session, article, analysis, vector)
        if result.created:
            stats.created += 1
        elif result.linked:
            stats.linked += 1
        else:
            stats.skipped += 1
        _mark_article(article, analysis, vector)

    for article, analysis in analyses:
        if not analysis.is_relevant:
            _mark_article(article, analysis, None)


def _mark_article(
    article: Article,
    analysis,
    vector: list[float] | None,
) -> None:
    article.is_relevant = analysis.is_relevant
    article.predicted_class = analysis.hazard_class.value if analysis.hazard_class else None
    article.predicted_role = analysis.role.value if analysis.role else None
    article.analysis = analysis.to_payload()
    article.analysis_version = PIPELINE_VERSION
    article.processed_at = datetime.now(UTC)

    if vector is None:
        article.embedding = None
        article.embedding_model = None
    else:
        article.embedding = vector
        article.embedding_model = settings.embedding_model
