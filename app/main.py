from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.analytics import flow_data, source_health_list
from app.collection import (
    collection_is_running,
    load_settings,
    next_run_at,
    run_collection_once,
    selected_feed_names,
)
from app.config import settings as app_settings
from app.db import get_session
from app.ingest.feeds import FEEDS
from app.models import Article, ArticleMention, ArticleRole, Event, EventKind, HazardClass
from app.pipeline.geo import geo_label
from app.scheduler import scheduler_loop

BASE_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop_event = asyncio.Event()
    task: asyncio.Task | None = None
    if app_settings.scheduler_enabled:
        task = asyncio.create_task(scheduler_loop(stop_event))
    try:
        yield
    finally:
        if task is not None:
            stop_event.set()
            await task


app = FastAPI(title="NewsFlow Analyzer", version="0.1.0", lifespan=lifespan)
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
COLLECTION_STATUS_LABELS = {
    "success": "Успешно",
    "partial": "Частично",
    "error": "Ошибка",
    "running": "Выполняется",
    "busy": "Уже выполняется",
}
SOURCE_ARTICLE_LIMIT = 30
DEFAULT_PAGE_SIZE = 20
PAGE_SIZE_OPTIONS = (10, 20, 50, 100)
DEFAULT_ACTIVITY_DAYS = 14
ACTIVITY_DAY_OPTIONS = (7, 14, 30, 90)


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
    severity_summary=severity_summary,
    class_options=[(item.value, CLASS_LABELS[item.value]) for item in HazardClass],
    kind_options=[(item.value, KIND_LABELS[item.value]) for item in EventKind],
    role_options=[(item.value, ROLE_LABELS[item.value]) for item in ArticleRole],
    sort_options=list(SORT_LABELS.items()),
    page_size_options=list(PAGE_SIZE_OPTIONS),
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


@dataclass
class EventRow:
    event: Event
    article_count: int


def _page_items(page: int, pages: int, window: int = 2) -> list[int | None]:
    if pages <= 1:
        return [1]
    visible = {1, pages}
    visible.update(range(max(2, page - window), min(pages - 1, page + window) + 1))
    items: list[int | None] = []
    previous = 0
    for number in sorted(visible):
        if previous and number - previous > 1:
            items.append(None)
        items.append(number)
        previous = number
    return items


def _event_conditions(
    *,
    hazard_class: str | None,
    kind: str | None,
    q: str | None,
    review: bool = False,
) -> list:
    conditions = []
    if hazard_class == "none":
        conditions.append(Event.hazard_class.is_(None))
    elif hazard_class:
        conditions.append(Event.hazard_class == hazard_class)
    if kind:
        conditions.append(Event.kind == kind)
    if review:
        conditions.append(Event.needs_review.is_(True))
    if q:
        conditions.append(Event.title.ilike(f"%{q}%"))
    return conditions


def _event_count(session: Session, conditions: list) -> int:
    return session.scalar(select(func.count()).select_from(Event).where(*conditions)) or 0


def _event_cards(
    session: Session,
    *,
    hazard_class: str | None = None,
    kind: str | None = None,
    q: str | None = None,
    review: bool = False,
    sort: str = "resonance",
    limit: int = 100,
    offset: int = 0,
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
        .where(*_event_conditions(hazard_class=hazard_class, kind=kind, q=q, review=review))
        .group_by(Event.id)
        .order_by(*order_by)
        .offset(offset)
        .limit(limit)
    )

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


def _article_rows(
    session: Session,
    conditions: list,
    *,
    limit: int,
    offset: int = 0,
) -> list[ArticleRow]:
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
        .limit(limit)
    ).all()
    return [ArticleRow(article=row[0], event_id=row[1], event_title=row[2]) for row in rows]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/flow", response_class=HTMLResponse)
def flow_page(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    days: int | None = None,
) -> HTMLResponse:
    selected_days = days if days in ACTIVITY_DAY_OPTIONS else DEFAULT_ACTIVITY_DAYS
    context = flow_data(session, days=selected_days)
    context["days"] = selected_days
    context["day_options"] = ACTIVITY_DAY_OPTIONS
    return templates.TemplateResponse(request=request, name="flow.html", context=context)


@app.get("/collection", response_class=HTMLResponse)
def collection_page(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    saved: str | None = None,
    started: str | None = None,
    error: str | None = None,
) -> HTMLResponse:
    collection = load_settings(session)
    scheduled = next_run_at(collection)
    if scheduled is not None and scheduled <= datetime.now(UTC):
        next_run_text = "при следующей проверке"
    else:
        next_run_text = format_dt(scheduled)

    context = {
        "collection": collection,
        "feeds": FEEDS,
        "selected_feeds": selected_feed_names(collection),
        "next_run_text": next_run_text,
        "running": collection_is_running(),
        "scheduler_enabled": app_settings.scheduler_enabled,
        "status_label": COLLECTION_STATUS_LABELS.get(
            collection.last_status or "", "Ещё не запускался"
        ),
        "saved": saved,
        "started": started,
        "error": error,
    }
    return templates.TemplateResponse(request=request, name="collection.html", context=context)


@app.post("/collection")
async def save_collection_settings(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> RedirectResponse:
    form = await request.form()
    try:
        interval_minutes = int(str(form.get("interval_minutes", "60")))
        per_feed_limit = int(str(form.get("per_feed_limit", "50")))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Интервал и лимит должны быть числами") from exc

    if not 1 <= interval_minutes <= 1440:
        raise HTTPException(status_code=400, detail="Интервал должен быть от 1 до 1440 минут")
    if not 1 <= per_feed_limit <= 200:
        raise HTTPException(status_code=400, detail="Лимит должен быть от 1 до 200 статей")

    known_feeds = {feed.name for feed in FEEDS}
    selected = [name for name in form.getlist("feed") if name in known_feeds]
    if not selected:
        raise HTTPException(status_code=400, detail="Выберите хотя бы один источник")

    collection = load_settings(session)
    collection.enabled = form.get("enabled") == "on"
    collection.interval_minutes = interval_minutes
    collection.per_feed_limit = per_feed_limit
    collection.run_pipeline = form.get("run_pipeline") == "on"
    collection.feed_names = [] if set(selected) == known_feeds else selected
    session.commit()
    return RedirectResponse(url="/collection?saved=1", status_code=303)


@app.post("/collection/run")
def run_collection_now(background_tasks: BackgroundTasks) -> RedirectResponse:
    if collection_is_running():
        return RedirectResponse(url="/collection?error=Сбор уже выполняется", status_code=303)
    background_tasks.add_task(run_collection_once, trigger="manual")
    return RedirectResponse(url="/collection?started=1", status_code=303)


@app.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    hazard_class: str | None = None,
    kind: str | None = None,
    q: str | None = None,
    review: str | None = None,
    sort: str = "resonance",
    page: int = 1,
    per_page: int | None = None,
) -> HTMLResponse:
    valid_classes = {item.value for item in HazardClass} | {"none"}
    valid_kinds = {item.value for item in EventKind}
    selected_class = hazard_class if hazard_class in valid_classes else None
    selected_kind = kind if kind in valid_kinds else None
    selected_review = review == "yes"
    selected_sort = sort if sort in SORT_LABELS else "resonance"
    selected_per_page = per_page if per_page in PAGE_SIZE_OPTIONS else DEFAULT_PAGE_SIZE

    conditions = _event_conditions(
        hazard_class=selected_class,
        kind=selected_kind,
        q=q,
        review=selected_review,
    )
    total = _event_count(session, conditions)
    review_total = session.scalar(
        select(func.count()).select_from(Event).where(Event.needs_review.is_(True))
    ) or 0
    pages = max((total + selected_per_page - 1) // selected_per_page, 1)
    current_page = min(max(page, 1), pages)
    offset = (current_page - 1) * selected_per_page

    cards = _event_cards(
        session,
        hazard_class=selected_class,
        kind=selected_kind,
        q=q,
        review=selected_review,
        sort=selected_sort,
        limit=selected_per_page,
        offset=offset,
    )
    context = {
        "cards": cards,
        "hazard_class": selected_class,
        "kind": selected_kind,
        "q": q or "",
        "review": selected_review,
        "review_total": int(review_total),
        "sort": selected_sort,
        "total": total,
        "page": current_page,
        "pages": pages,
        "per_page": selected_per_page,
        "page_items": _page_items(current_page, pages),
        "filter_count": sum(
            [
                bool(selected_class),
                bool(selected_kind),
                bool(q),
                selected_review,
                selected_sort != "resonance",
            ]
        ),
    }
    return templates.TemplateResponse(request=request, name="index.html", context=context)


@app.get("/review")
def review_queue() -> RedirectResponse:
    return RedirectResponse(url="/?review=yes", status_code=307)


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
    }
    return templates.TemplateResponse(request=request, name="event.html", context=context)


@app.get("/sources", response_class=HTMLResponse)
def sources_page(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> HTMLResponse:
    context = {"sources": source_health_list(session)}
    return templates.TemplateResponse(request=request, name="sources.html", context=context)


@app.get("/sources/{source_name}", response_class=HTMLResponse)
def source_detail(
    source_name: str,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> HTMLResponse:
    source = next(
        (item for item in source_health_list(session) if item.source == source_name),
        None,
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Источник не найден")

    articles = _article_rows(
        session,
        [Article.source.is_(None)]
        if source_name == "неизвестен"
        else [Article.source == source_name],
        limit=SOURCE_ARTICLE_LIMIT,
    )
    source_condition = (
        Article.source.is_(None) if source_name == "неизвестен" else Article.source == source_name
    )
    event_rows = session.execute(
        select(Event, func.count(Article.id).label("article_count"))
        .join(ArticleMention, ArticleMention.event_id == Event.id)
        .join(Article, Article.id == ArticleMention.article_id)
        .where(source_condition)
        .group_by(Event.id)
        .order_by(Event.occurred_at.desc().nulls_last(), Event.id.desc())
        .limit(SOURCE_ARTICLE_LIMIT)
    ).all()
    events = [EventRow(event=row[0], article_count=int(row[1] or 0)) for row in event_rows]

    context = {
        "source": source,
        "articles": articles,
        "events": events,
    }
    return templates.TemplateResponse(request=request, name="source_detail.html", context=context)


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
    per_page: int | None = None,
) -> HTMLResponse:
    selected_relevance = relevant if relevant in {"all", "yes", "no", "new"} else "all"
    valid_roles = {item.value for item in ArticleRole}
    valid_classes = {item.value for item in HazardClass}
    selected_role = role if role in valid_roles else None
    selected_class = hazard_class if hazard_class in valid_classes else None
    selected_source = source or None
    selected_per_page = per_page if per_page in PAGE_SIZE_OPTIONS else DEFAULT_PAGE_SIZE

    conditions = _article_filters(
        relevant=selected_relevance,
        role=selected_role,
        hazard_class=selected_class,
        source=selected_source,
        q=q,
    )
    total = session.scalar(select(func.count()).select_from(Article).where(*conditions)) or 0
    pages = max((total + selected_per_page - 1) // selected_per_page, 1)
    current_page = min(max(page, 1), pages)
    offset = (current_page - 1) * selected_per_page

    items = _article_rows(session, conditions, limit=selected_per_page, offset=offset)
    sources = (
        session.execute(select(Article.source).distinct().order_by(Article.source)).scalars().all()
    )

    context = {
        "articles": items,
        "relevant": selected_relevance,
        "role": selected_role,
        "hazard_class": selected_class,
        "source": selected_source,
        "q": q or "",
        "sources": [item for item in sources if item],
        "total": total,
        "page": current_page,
        "pages": pages,
        "per_page": selected_per_page,
        "page_items": _page_items(current_page, pages),
        "filter_count": sum(
            [
                selected_relevance != "all",
                bool(selected_role),
                bool(selected_class),
                bool(selected_source),
                bool(q),
            ]
        ),
    }
    return templates.TemplateResponse(request=request, name="articles.html", context=context)
