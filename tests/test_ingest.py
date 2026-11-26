from __future__ import annotations

from pathlib import Path

from sqlalchemy import Connection, func, select
from sqlalchemy.orm import Session

from app.ingest.feeds import Feed
from app.ingest.normalize import content_hash, make_lead
from app.ingest.rss import ParsedArticle, parse_feed
from app.ingest.service import persist_articles
from app.ingest.simhash import simhash
from app.models import Article

FIXTURE = Path(__file__).parent / "fixtures" / "sample_feed.xml"
TEST_FEED = Feed(name="test", url="https://example.com/rss", source="Тест", kind="media")


def _parsed(url: str, title: str, body: str) -> ParsedArticle:
    return ParsedArticle(
        url=url,
        source="Тест",
        title=title,
        lead=make_lead(body),
        body=body,
        published_at=None,
        content_hash=content_hash(title, body),
        simhash=simhash(f"{title}\n{body}"),
    )


def test_parse_feed() -> None:
    articles = parse_feed(FIXTURE.read_bytes(), TEST_FEED)

    assert len(articles) == 3
    first = articles[0]
    assert first.title == "Пожар в Челябинске"
    assert first.url == "https://example.com/news/1"
    assert "загорелся склад" in first.body
    assert first.published_at is not None
    assert first.published_at.tzinfo is not None
    assert len(first.content_hash) == 64
    assert articles[2].body == "В Миассе загорелся склад. Погибших нет."


def test_persist_exact_duplicate(connection: Connection) -> None:
    article = _parsed("https://example.com/a", "Пожар", "Тело статьи")

    with Session(bind=connection) as session:
        first = persist_articles(session, [article])
        second = persist_articles(session, [article])
        count = session.execute(select(func.count()).select_from(Article)).scalar_one()

    assert first.inserted == 1
    assert second.exact_duplicates == 1
    assert count == 1


def test_persist_url_duplicate(connection: Connection) -> None:
    first = _parsed("https://example.com/a", "Пожар", "Текст 1")
    second = _parsed("https://example.com/a", "Пожар", "Текст 2")

    with Session(bind=connection) as session:
        persist_articles(session, [first])
        stats = persist_articles(session, [second])

    assert stats.url_duplicates == 1


def test_persist_near_duplicate_sets_duplicate_of(connection: Connection) -> None:
    canonical = _parsed("https://example.com/a", "Пожар", "Тело статьи")
    near = _parsed("https://example.com/b", "Пожар", "Тело статьи.")

    with Session(bind=connection) as session:
        persist_articles(session, [canonical])
        stats = persist_articles(session, [near])
        row = session.execute(select(Article).where(Article.url == near.url)).scalar_one()

    assert stats.near_duplicates == 1
    assert row.duplicate_of is not None
