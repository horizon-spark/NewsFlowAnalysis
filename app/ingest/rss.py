from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import feedparser
import httpx

from app.ingest.feeds import Feed
from app.ingest.normalize import content_hash, make_lead, strip_html
from app.ingest.simhash import simhash

# ТАСС блокирует UA с ботоподобным суффиксом (403), поэтому представляемся браузером.
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
_ACCEPT = "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"


@dataclass(frozen=True)
class ParsedArticle:
    url: str
    source: str
    title: str
    lead: str
    body: str
    published_at: datetime | None
    content_hash: str
    simhash: int


def fetch_feed(
    feed: Feed, *, limit: int | None = None, timeout: float = 20.0
) -> list[ParsedArticle]:
    headers = {"User-Agent": USER_AGENT, "Accept": _ACCEPT}
    with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers) as client:
        response = client.get(feed.url)
        response.raise_for_status()
    return parse_feed(response.content, feed, limit=limit)


def parse_feed(content: bytes, feed: Feed, *, limit: int | None = None) -> list[ParsedArticle]:
    parsed = feedparser.parse(content)
    articles: list[ParsedArticle] = []

    for entry in parsed.entries[:limit]:
        url = str(entry.get("link") or "").strip()
        title = strip_html(entry.get("title"))
        if not url.startswith(("http://", "https://")) or not title:
            continue

        body = _entry_body(entry) or title
        articles.append(
            ParsedArticle(
                url=url,
                source=feed.source,
                title=title,
                lead=make_lead(body),
                body=body,
                published_at=_entry_datetime(entry),
                content_hash=content_hash(title, body),
                simhash=simhash(f"{title}\n{body}"),
            )
        )

    return articles


def _entry_body(entry) -> str:
    content = entry.get("content")
    if content:
        return strip_html(content[0].get("value"))
    body = entry.get("summary") or entry.get("description") or entry.get("yandex_full-text")
    return strip_html(body)


def _entry_datetime(entry) -> datetime | None:
    value = entry.get("published_parsed") or entry.get("updated_parsed")
    if not value:
        return None
    return datetime(*value[:6], tzinfo=UTC)
