from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.analytics import dashboard
from app.db import get_session
from app.models import (
    Article,
    ArticleMention,
    ArticleRole,
    Event,
    EventKind,
    HazardClass,
    OtherReason,
)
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
    "none": "Без класса",
}
KIND_LABELS = {
    "incident": "Инцидент",
    "warning": "Предупреждение",
    "background": "Фон",
    "none": "Без типа",
}
ROLE_LABELS = {
    "incident": "Инцидент",
    "update": "Развитие",
    "warning": "Предупреждение",
    "advice": "Памятка",
    "mention": "Упоминание",
    "none": "Без роли",
}
OTHER_REASON_LABELS = {
    "out_of_scope": "Вне области",
    "low_confidence": "Низкая уверенность",
    "unclassified_ml": "Класс не определён",
}
SORT_LABELS = {
    "resonance": "По резонансу",
    "date": "По дате",
    "credibility": "По доверию",
    "mentions": "По числу публикаций",
}
ARTICLE_PAGE_SIZE = 40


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


def other_reason_label(value) -> str:
    key = _enum_value(value)
    return OTHER_REASON_LABELS.get(key, key or "—")


def format_dt(value: datetime | None) -> str:
    if value is None:
        return "—"
    return value.strftime("%d.%m.%Y %H:%M")


def format_date(value: datetime | None) -> str:
    if value is None:
        return "—"
    return value.strftime("%d.%m.%Y")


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
    other_reason_label=other_reason_label,
    geo_label=geo_label,
    format_dt=format_dt,
    format_date=format_date,
    severity_summary=severity_summary,
    class_options=[(item.value, CLASS_LABELS[item.value]) for item in HazardClass],
    kind_options=[(item.value, KIND_LABELS[item.value]) for item in EventKind],
    role_options=[(item.value, ROLE_LABELS[item.value]) for item in ArticleRole],
    sort_options=list(SORT_LABELS.items()),
)


@dataclass
class EventCard:
    event: Event
    primary_count: int
    mention_count: int
    source_count: int
    lead: str | None = None


@dataclass
class MentionCard:
    mention: ArticleMention
    article: Article


@dataclass
class ArticleRow:
    article: Article
    event_id: int | None = None
    event_title: str | None = None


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
    sort: str = "resonance",
    limit: int = 100,
) -> list[EventCard]:
    primary_count = func.count(ArticleMention.article_id).filter(ArticleMention.is_primary)
    mention_count = func.count(ArticleMention.article_id)
    source_count = func.count(distinct(Article.source))
    first_lead = (
        select(Article.lead)
        .join(ArticleMention, ArticleMention.article_id == Article.id)
        .where(ArticleMention.event_id == Event.id)
        .order_by(Article.published_at.asc().nulls_last(), Article.id.asc())
        .limit(1)
        .correlate(Event)
        .scalar_subquery()
    )

    if sort == "date":
        order_by = [Event.occurred_at.desc().nulls_last(), Event.id.desc()]
    elif sort == "credibility":
        order_by = [Event.credibility.desc(), Event.resonance.desc(), Event.id.desc()]
    elif sort == "mentions":
        order_by = [primary_count.desc(), Event.resonance.desc(), Event.id.desc()]
    else:
        order_by = [
            Event.resonance.desc(),
            Event.occurred_at.desc().nulls_last(),
            Event.id.desc(),
        ]

    stmt = (
        select(Event, primary_count, mention_count, source_count, first_lead.label("lead"))
        .outerjoin(ArticleMention, ArticleMention.event_id == Event.id)
        .outerjoin(Article, Article.id == ArticleMention.article_id)
        .group_by(Event.id)
        .order_by(*order_by)
        .limit(limit)
    )
    if hazard_class == "none":
        stmt = stmt.where(Event.hazard_class.is_(None))
    elif hazard_class:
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
            lead=row[4],
        )
        for row in rows
    ]


def _event_class_options(event: Event) -> list[tuple[str, str]]:
    options = [(item.value, CLASS_LABELS[item.value]) for item in HazardClass]
    if event.hazard_class is None:
        options.insert(0, ("", "Без класса"))
    return options


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/overview", response_class=HTMLResponse)
def overview(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> HTMLResponse:
    data = dashboard(session)
    data["top_events"] = _event_cards(session, limit=6)
    data["stats"] = _stats(session)
    return templates.TemplateResponse(request=request, name="overview.html", context=data)


@app.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    hazard_class: str | None = None,
    kind: str | None = None,
    review: bool = False,
    q: str | None = None,
    sort: str = "resonance",
) -> HTMLResponse:
    valid_classes = {item.value for item in HazardClass} | {"none"}
    valid_kinds = {item.value for item in EventKind}
    selected_class = hazard_class if hazard_class in valid_classes else None
    selected_kind = kind if kind in valid_kinds else None
    selected_sort = sort if sort in SORT_LABELS else "resonance"

    cards = _event_cards(
        session,
        hazard_class=selected_class,
        kind=selected_kind,
        review=review,
        q=q,
        sort=selected_sort,
    )
    context = {
        "cards": cards,
        "stats": _stats(session),
        "hazard_class": selected_class,
        "kind": selected_kind,
        "review": review,
        "q": q or "",
        "sort": selected_sort,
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

    source_rows = session.execute(
        select(Article.source, func.count(Article.id))
        .join(ArticleMention, ArticleMention.article_id == Article.id)
        .where(ArticleMention.event_id == event_id)
        .group_by(Article.source)
        .order_by(func.count(Article.id).desc())
    ).all()

    primary = next(
        (
            item
            for item in mentions
            if _enum_value(item.mention.role) in {"incident", "update", "warning"}
        ),
        mentions[0] if mentions else None,
    )
    primary_analysis = primary.article.analysis if primary and primary.article.analysis else {}
    reasons = primary_analysis.get("reasons", []) if isinstance(primary_analysis, dict) else []

    context = {
        "event": event,
        "mentions": mentions,
        "source_count": source_count,
        "sources": [(name or "неизвестен", int(count)) for name, count in source_rows],
        "primary": primary,
        "reasons": reasons,
        "class_options": _event_class_options(event),
    }
    return templates.TemplateResponse(request=request, name="event.html", context=context)


@app.get("/review", response_class=HTMLResponse)
def review_queue(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> HTMLResponse:
    cards = _event_cards(session, review=True, sort="date")
    context = {
        "cards": cards,
        "stats": _stats(session),
        "class_options": [(item.value, CLASS_LABELS[item.value]) for item in HazardClass],
    }
    return templates.TemplateResponse(request=request, name="review.html", context=context)


@app.post("/events/{event_id}/review")
async def update_event_review(
    event_id: int,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> RedirectResponse:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Событие не найдено")

    form = await request.form()
    raw_class = str(form.get("hazard_class", "")).strip()
    action = str(form.get("action", "save"))
    if raw_class:
        try:
            selected = HazardClass(raw_class)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Неизвестный класс") from exc
    else:
        selected = event.hazard_class

    if selected is None and event.kind == EventKind.INCIDENT:
        raise HTTPException(status_code=400, detail="Инцидент должен иметь класс")
    if selected == HazardClass.OTHER and event.kind != EventKind.INCIDENT:
        raise HTTPException(status_code=400, detail="Класс «Другое» допустим только для инцидента")

    event.hazard_class = selected
    event.other_reason = OtherReason.LOW_CONFIDENCE if selected == HazardClass.OTHER else None
    if action == "approve":
        event.needs_review = False
    session.commit()

    target = request.headers.get("referer") or f"/events/{event_id}"
    return RedirectResponse(url=target, status_code=303)


def _article_filters(
    *,
    relevant: str,
    role: str | None,
    hazard_class: str | None,
    source: str | None,
    q: str | None,
) -> list:
    conditions = []
    if relevant == "yes":
        conditions.append(Article.is_relevant.is_(True))
    elif relevant == "no":
        conditions.append(Article.is_relevant.is_(False))
    elif relevant == "new":
        conditions.append(Article.processed_at.is_(None))
    if role:
        conditions.append(Article.predicted_role == role)
    if hazard_class:
        conditions.append(Article.predicted_class == hazard_class)
    if source:
        conditions.append(Article.source == source)
    if q:
        conditions.append(Article.title.ilike(f"%{q}%"))
    return conditions


@app.get("/articles", response_class=HTMLResponse)
def articles_page(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    relevant: str | None = None,
    role: str | None = None,
    hazard_class: str | None = None,
    source: str | None = None,
    q: str | None = None,
    page: int = 1,
) -> HTMLResponse:
    selected_relevance = relevant if relevant in {"all", "yes", "no", "new"} else "all"
    valid_roles = {item.value for item in ArticleRole}
    valid_classes = {item.value for item in HazardClass}
    selected_role = role if role in valid_roles else None
    selected_class = hazard_class if hazard_class in valid_classes else None
    selected_source = source or None
    current_page = max(page, 1)

    conditions = _article_filters(
        relevant=selected_relevance,
        role=selected_role,
        hazard_class=selected_class,
        source=selected_source,
        q=q,
    )
    total = session.scalar(select(func.count()).select_from(Article).where(*conditions)) or 0
    pages = max((total + ARTICLE_PAGE_SIZE - 1) // ARTICLE_PAGE_SIZE, 1)
    current_page = min(current_page, pages)
    offset = (current_page - 1) * ARTICLE_PAGE_SIZE

    mention_event_id = (
        select(ArticleMention.event_id)
        .where(ArticleMention.article_id == Article.id)
        .limit(1)
        .correlate(Article)
        .scalar_subquery()
    )
    mention_event_title = (
        select(Event.title)
        .join(ArticleMention, ArticleMention.event_id == Event.id)
        .where(ArticleMention.article_id == Article.id)
        .limit(1)
        .correlate(Article)
        .scalar_subquery()
    )

    rows = session.execute(
        select(
            Article,
            mention_event_id.label("event_id"),
            mention_event_title.label("event_title"),
        )
        .where(*conditions)
        .order_by(Article.published_at.desc().nulls_last(), Article.id.desc())
        .offset(offset)
        .limit(ARTICLE_PAGE_SIZE)
    ).all()
    items = [ArticleRow(article=row[0], event_id=row[1], event_title=row[2]) for row in rows]

    sources = (
        session.execute(select(Article.source).distinct().order_by(Article.source)).scalars().all()
    )

    filter_query = {
        "relevant": selected_relevance,
        "role": selected_role or "",
        "hazard_class": selected_class or "",
        "source": selected_source or "",
        "q": q or "",
    }
    context = {
        "articles": items,
        "relevant": selected_relevance,
        "role": selected_role,
        "hazard_class": selected_class,
        "source": selected_source,
        "q": q or "",
        "sources": [item for item in sources if item],
        "stats": _stats(session),
        "total": total,
        "page": current_page,
        "pages": pages,
        "page_size": ARTICLE_PAGE_SIZE,
        "export_query": urlencode({**filter_query, "page": ""}),
    }
    return templates.TemplateResponse(request=request, name="articles.html", context=context)


def _csv_response(rows: list[list], header: list[str], filename: str) -> Response:
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer, delimiter=";", lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/export/events.csv")
def export_events(session: Annotated[Session, Depends(get_session)]) -> Response:
    cards = _event_cards(session, limit=10000)
    rows = [
        [
            card.event.id,
            _enum_value(card.event.kind) or "",
            _enum_value(card.event.hazard_class) or "",
            _enum_value(card.event.other_reason) or "",
            card.event.title or "",
            card.event.geo or "",
            card.event.occurred_at.isoformat() if card.event.occurred_at else "",
            card.primary_count,
            card.mention_count,
            card.source_count,
            card.event.credibility,
            card.event.resonance,
            "да" if card.event.official_confirmed else "нет",
            "да" if card.event.needs_review else "нет",
            severity_summary(card.event.severity),
        ]
        for card in cards
    ]
    header = [
        "id",
        "kind",
        "hazard_class",
        "other_reason",
        "title",
        "geo",
        "occurred_at",
        "primary_count",
        "mention_count",
        "source_count",
        "credibility",
        "resonance",
        "official_confirmed",
        "needs_review",
        "severity",
    ]
    return _csv_response(rows, header, "events.csv")


@app.get("/export/articles.csv")
def export_articles(
    session: Annotated[Session, Depends(get_session)],
    relevant: str | None = None,
    role: str | None = None,
    hazard_class: str | None = None,
    source: str | None = None,
    q: str | None = None,
) -> Response:
    selected_relevance = relevant if relevant in {"all", "yes", "no", "new"} else "all"
    valid_roles = {item.value for item in ArticleRole}
    valid_classes = {item.value for item in HazardClass}
    conditions = _article_filters(
        relevant=selected_relevance,
        role=role if role in valid_roles else None,
        hazard_class=hazard_class if hazard_class in valid_classes else None,
        source=source or None,
        q=q,
    )
    articles = (
        session.execute(
            select(Article)
            .where(*conditions)
            .order_by(Article.published_at.desc().nulls_last(), Article.id.desc())
        )
        .scalars()
        .all()
    )

    rows = []
    for article in articles:
        analysis = article.analysis if isinstance(article.analysis, dict) else {}
        rows.append(
            [
                article.id,
                article.source or "",
                article.published_at.isoformat() if article.published_at else "",
                article.title,
                "да" if article.is_relevant else "нет" if article.is_relevant is False else "",
                article.predicted_role or "",
                article.predicted_class or "",
                analysis.get("geo") or "",
                analysis.get("score") or "",
                ", ".join(analysis.get("reasons", [])),
                article.url,
            ]
        )
    header = [
        "id",
        "source",
        "published_at",
        "title",
        "relevant",
        "role",
        "hazard_class",
        "geo",
        "score",
        "reasons",
        "url",
    ]
    return _csv_response(rows, header, "articles.csv")
