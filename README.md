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

## Тесты

```bash
uv run pytest
```

Тесты схемы требуют запущенной БД; без неё они пропускаются.

## Структура

- `app/models` — события, статьи и связи статья–событие
- `migrations` — Alembic; `0001` создаёт схему и CHECK-инварианты, `0002` добавляет credibility
- `tests` — проверки ограничений и health-check
