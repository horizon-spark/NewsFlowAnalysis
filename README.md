# NewsFlow Analyzer

Веб-приложение для семантического анализа русскоязычных новостных потоков об опасных явлениях.

## Стек

- Python 3.12, FastAPI, SQLAlchemy 2.0 (sync), Alembic
- PostgreSQL 16 + pgvector
- pytest, ruff

## Запуск

```bash
docker compose up -d db
cp .env.example .env
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

PostgreSQL слушает `localhost:5433`, чтобы не конфликтовать с локальным кластером на 5432.

## Ingest

```bash
uv run python -m app.ingest --all --limit 50
uv run python -m app.ingest --feed tass --limit 20
```

Живые фиды: ТАСС, РИА Новости, Интерфакс, 74.ru, v1.ru.
Официальные: МЧС России (новости и оперативная информация), МЧС Челябинской области,
МЧС Волгоградской области — их RSS отдаёт полный текст в `yandex:full-text`.
Оперативная информация МЧС — это прогнозы и сводки, то есть `warning`/`background`,
а не отдельные инциденты.
Общие фиды дают естественный поток для prevalence/precision, МЧС — обогащённый
поток для positives, ролей, классов и credibility; смешивать их в одну выборку нельзя.

Повторный запуск идемпотентен: точные дубли отсекаются по `content_hash`,
near-дубли сохраняются с `duplicate_of`, чтобы не терять охват источника.

## Пайплайн и UI

Эмбеддинги вынесены в extra, чтобы базовый веб-слой не тянул torch:

```bash
uv sync --extra ml
uv run python -m app.pipeline --reset   # пересобрать события с нуля
uv run python -m app.pipeline           # обработать новые статьи
uv run uvicorn app.main:app --reload
```

Страницы:

- `/` — список событий, фильтры по классу/типу, поиск;
- `/events/{id}` — карточка события и все публикации;
- `/review` — очередь `needs_review`;
- `/articles` — диагностика статей: релевантность, роль, класс, причины.

Спецификация v0 зафиксирована в `docs/pipeline.md`.
`uv sync` без `--extra ml` удаляет torch/sentence-transformers —
перед запуском пайплайна ставьте extra снова.

## Тесты

```bash
uv run pytest
```

Тесты схемы требуют запущенной БД; без неё они пропускаются.

## Структура

- `app/models` — события, статьи и связи статья–событие
- `app/ingest` — RSS, нормализация, SimHash-дедупликация
- `app/pipeline` — словарный анализ, эмбеддинги, кластеризация, агрегаты события
- `app/templates`, `app/static` — минимальный UI на Jinja2
- `migrations` — Alembic; `0001` создаёт схему и CHECK-инварианты, `0002` добавляет credibility, `0003` — диагностику статей
- `docs/pipeline.md` — контракт pipeline v0
- `tests` — ограничения схемы, анализ, кластеризация, UI и health-check
