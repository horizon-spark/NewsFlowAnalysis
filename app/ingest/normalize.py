from __future__ import annotations

import hashlib
import html
import re

_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")


def strip_html(value: str | None) -> str:
    if not value:
        return ""
    text = html.unescape(value)
    text = _TAG_RE.sub(" ", text)
    return _SPACE_RE.sub(" ", text).strip()


def make_lead(body: str, limit: int = 300) -> str:
    text = strip_html(body)
    if len(text) <= limit:
        return text

    head = text[:limit]
    boundary = max(head.rfind(". "), head.rfind("! "), head.rfind("? "))
    if boundary >= limit // 2:
        return head[: boundary + 1].strip()
    return head.rsplit(" ", 1)[0].strip()


def content_hash(title: str, body: str) -> str:
    payload = f"{strip_html(title)}\n{strip_html(body)}".strip()
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
