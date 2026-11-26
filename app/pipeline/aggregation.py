from __future__ import annotations

import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Article, ArticleMention, ArticleRole, Event, EventKind
from app.pipeline.severity import severity_total


def source_org(source: str | None) -> str:
    """Организация-источник: МЧС федеральный и региональные — одна организация."""
    normalized = source or "unknown"
    if normalized.startswith("МЧС"):
        return "МЧС России"
    return normalized


def recompute_event(session: Session, event: Event) -> None:
    rows = session.execute(
        select(Article.source, ArticleMention.role, ArticleMention.is_primary)
        .join(Article, Article.id == ArticleMention.article_id)
        .where(ArticleMention.event_id == event.id)
    ).all()

    roles = {row.role for row in rows}
    primary_orgs = {source_org(row.source) for row in rows if row.is_primary}
    all_orgs = {source_org(row.source) for row in rows}
    orgs = primary_orgs if event.kind == EventKind.INCIDENT else all_orgs

    if any(role in (ArticleRole.INCIDENT, ArticleRole.UPDATE) for role in roles):
        event.kind = EventKind.INCIDENT
    elif any(role == ArticleRole.WARNING for role in roles):
        event.kind = EventKind.WARNING

    event.mixed_roles = any(
        role in (ArticleRole.INCIDENT, ArticleRole.UPDATE) for role in roles
    ) and any(
        role in (ArticleRole.WARNING, ArticleRole.ADVICE, ArticleRole.MENTION) for role in roles
    )
    event.confirmation_count = len(orgs)
    event.official_confirmed = any(org.startswith("МЧС") for org in orgs)

    official = 1.0 if event.official_confirmed else 0.0
    event.credibility = round(0.5 * min(1.0, len(orgs) / 3) + 0.5 * official, 3)

    if event.kind == EventKind.INCIDENT:
        volume = sum(1 for row in rows if row.is_primary)
    else:
        volume = len(rows)

    event.resonance = round(
        math.log1p(volume)
        + 0.5 * math.log1p(severity_total(event.severity))
        + 0.3 * math.log1p(len(orgs)),
        4,
    )
