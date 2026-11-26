from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import Article, ArticleMention, Event, EventKind, HazardClass
from app.pipeline.geo import geo_label

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="NewsFlow Analyzer", version="0.1.0")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")

CLASS_LABELS = {
    "fire": "Пожар",
    "geological": "Геологическое",
    "hydrological": "Гидрологическое",
    "meteorological": "Метеорологическое",
    "technogenic": "Техногенное",
    "chemical_oil": "Химическое / нефть",
    "other": "Другое",
}
KIND_LABELS = {
    "incident": "Инцидент",
    "warning": "Предупреждение",
    "background": "Фон",
}
ROLE_LABELS = {
    "incident": "Инцидент",
    "update": "Развитие",
    "warning": "Предупреждение",
    "advice": "Памятка",
    "mention": "Упоминание",
}


def _enum_value(value) -> str | None:
    if value is None:
        return None
    return value.value if hasattr(value, "value") else str(value)


def class_label(value) -> str:
    key = _enum_value(value)
    return CLASS_LABELS.get(key, key or "—")


def kind_label(value) -> str:
    key = _enum_value(value)
    return KIND_LABELS.get(key, key or "—")


def role_label(value) -> str:
    key = _enum_value(value)
    return ROLE_LABELS.get(key, key or "—")


def format_dt(value: datetime | None) -> str:
    if value is None:
        return "—"
    return value.strftime("%d.%m.%Y %H:%M")


def _fmt_int(value) -> str:
    return f"{int(value):,}".replace(",", " ")


def severity_summary(severity: dict | None) -> str:
    if not severity:
        return ""

    parts: list[str] = []
    if deaths := severity.get("deaths"):
        parts.append(f"погибших: {_fmt_int(deaths)}")
    if injured := severity.get("injured"):
        parts.append(f"пострадавших: {_fmt_int(injured)}")
    if evacuated := severity.get("evacuated"):
        parts.append(f"эвакуировано: {_fmt_int(evacuated)}")
    if missing := severity.get("missing"):
        parts.append(f"пропавших: {_fmt_int(missing)}")
    if affected := severity.get("affected"):
        parts.append(f"без света/воды: {_fmt_int(affected)}")
    if area_ha := severity.get("area_ha"):
        parts.append(f"площадь: {area_ha} га")
    if area_m2 := severity.get("area_m2"):
        parts.append(f"площадь: {_fmt_int(area_m2)} м²")
    return ", ".join(parts)


templates.env.globals.update(
    class_label=class_label,
    kind_label=kind_label,
    role_label=role_label,
    geo_label=geo_label,
    format_dt=format_dt,
    severity_summary=severity_summary,
)


@dataclass
class EventCard:
    event: Event
    primary_count: int
    mention_count: int
    source_count: int


@dataclass
class MentionCard:
    mention: ArticleMention
    article: Article


def _stats(session: Session) -> dict[str, int]:
    return {
        "articles": session.scalar(select(func.count()).select_from(Article)) or 0,
        "relevant": session.scalar(
            select(func.count()).select_from(Article).where(Article.is_relevant.is_(True))
        )
        or 0,
        "events": session.scalar(select(func.count()).select_from(Event)) or 0,
        "review": session.scalar(
            select(func.count()).select_from(Event).where(Event.needs_review.is_(True))
        )
        or 0,
    }


def _event_cards(
    session: Session,
    *,
    hazard_class: str | None = None,
    kind: str | None = None,
    review: bool = False,
    q: str | None = None,
    limit: int = 100,
) -> list[EventCard]:
    primary_count = func.count(ArticleMention.article_id).filter(ArticleMention.is_primary)
    mention_count = func.count(ArticleMention.article_id)
    source_count = func.count(distinct(Article.source))

    stmt = (
        select(Event, primary_count, mention_count, source_count)
        .outerjoin(ArticleMention, ArticleMention.event_id == Event.id)
        .outerjoin(Article, Article.id == ArticleMention.article_id)
        .group_by(Event.id)
        .order_by(Event.resonance.desc(), Event.occurred_at.desc().nulls_last(), Event.id.desc())
        .limit(limit)
    )
    if hazard_class:
        stmt = stmt.where(Event.hazard_class == hazard_class)
    if kind:
        stmt = stmt.where(Event.kind == kind)
    if review:
        stmt = stmt.where(Event.needs_review.is_(True))
    if q:
        stmt = stmt.where(Event.title.ilike(f"%{q}%"))

    rows = session.execute(stmt).all()
    return [
        EventCard(
            event=row[0],
            primary_count=int(row[1] or 0),
            mention_count=int(row[2] or 0),
            source_count=int(row[3] or 0),
        )
        for row in rows
    ]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    hazard_class: str | None = None,
    kind: str | None = None,
    review: bool = False,
    q: str | None = None,
) -> HTMLResponse:
    valid_classes = {item.value for item in HazardClass}
    valid_kinds = {item.value for item in EventKind}
    selected_class = hazard_class if hazard_class in valid_classes else None
    selected_kind = kind if kind in valid_kinds else None

    cards = _event_cards(
        session,
        hazard_class=selected_class,
        kind=selected_kind,
        review=review,
        q=q,
    )
    context = {
        "cards": cards,
        "stats": _stats(session),
        "hazard_class": selected_class,
        "kind": selected_kind,
        "review": review,
        "q": q or "",
        "class_options": [(item.value, CLASS_LABELS[item.value]) for item in HazardClass],
        "kind_options": [(item.value, KIND_LABELS[item.value]) for item in EventKind],
    }
    return templates.TemplateResponse(request=request, name="index.html", context=context)


@app.get("/events/{event_id}", response_class=HTMLResponse)
def event_detail(
    event_id: int,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> HTMLResponse:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Событие не найдено")

    rows = session.execute(
        select(ArticleMention, Article)
        .join(Article, Article.id == ArticleMention.article_id)
        .where(ArticleMention.event_id == event_id)
        .order_by(Article.published_at.asc().nulls_first(), Article.id.asc())
    ).all()
    mentions = [MentionCard(mention=row[0], article=row[1]) for row in rows]
    source_count = len({row[1].source for row in rows if row[1].source})

    context = {
        "event": event,
        "mentions": mentions,
        "source_count": source_count,
    }
    return templates.TemplateResponse(request=request, name="event.html", context=context)


@app.get("/review", response_class=HTMLResponse)
def review_queue(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> HTMLResponse:
    cards = _event_cards(session, review=True)
    context = {"cards": cards, "stats": _stats(session)}
    return templates.TemplateResponse(request=request, name="review.html", context=context)


@app.post("/events/{event_id}/review")
def mark_reviewed(
    event_id: int,
    session: Annotated[Session, Depends(get_session)],
) -> RedirectResponse:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Событие не найдено")
    event.needs_review = False
    session.commit()
    return RedirectResponse(url="/review", status_code=303)


@app.get("/articles", response_class=HTMLResponse)
def articles_page(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    relevant: str | None = None,
    q: str | None = None,
) -> HTMLResponse:
    selected = relevant if relevant in {"all", "yes", "no"} else "all"
    stmt = (
        select(Article)
        .order_by(Article.published_at.desc().nulls_last(), Article.id.desc())
        .limit(100)
    )
    if selected == "yes":
        stmt = stmt.where(Article.is_relevant.is_(True))
    elif selected == "no":
        stmt = stmt.where(Article.is_relevant.is_(False))
    if q:
        stmt = stmt.where(Article.title.ilike(f"%{q}%"))

    items = session.execute(stmt).scalars().all()
    context = {
        "articles": items,
        "relevant": selected,
        "q": q or "",
        "stats": _stats(session),
    }
    return templates.TemplateResponse(request=request, name="articles.html", context=context)
