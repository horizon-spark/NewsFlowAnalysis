# NewsFlow Analyzer

веб-приложение для семантического анализа русскоязычных новостных потоков
об опасных явлениях. Прототип v0: RSS → фильтр релевантности → эмбеддинги →
кластеризация публикаций в события → визуализация результата.

> Текущее состояние, ключевые решения и следующие шаги — в `HANDOFF.md`.
> Отчёт по практике хранится вне репозитория:
> `/home/horizon-spark/OpenCodeFolder/CourseWork/PracticeReport/practice_report.md`.

## Что уже работает

- ingest RSS с дедупликацией (`content_hash` + SimHash);
- словарный анализ: релевантность, роль, класс, гео, severity;
- эмбеддинги `paraphrase-multilingual-MiniLM-L12-v2` (384d, L2);
- guard-кластеризация: класс + гео + окно дат + косинус;
- события, связи статья–событие, `credibility`, `resonance`, `needs_review`;
- UI на Jinja2: обзор пайплайна, список событий, карточка, очередь ревью,
  диагностика статей;
- воронка обработки, распределения по классам/ролям/источникам, поток по дням;
- ручная правка класса в ревью и CSV-экспорт событий/статей;
- 66 тестов, миграции Alembic, спецификация `docs/pipeline.md`.

## Требования

- Linux, macOS или Windows с WSL2;
- Python **3.12** (закреплён в `.python-version`);
- [uv](https://docs.astral.sh/uv/) — менеджер зависимостей;
- Docker + Docker Compose v2 (рекомендуемый путь для PostgreSQL);
- Git;
- ~5 ГБ свободного места (torch CPU + модель эмбеддингов + БД);
- 8 ГБ RAM минимум, 16 ГБ комфортно.

Проверка:

```bash
python3 --version
uv --version
docker --version
docker compose version
git --version
```

Если `uv` не установлен:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

## Быстрый старт

```bash
git clone <URL-репозитория> NewsFlowAnalyzer
cd NewsFlowAnalyzer

cp .env.example .env

docker compose up -d --wait db

uv sync
uv run alembic upgrade head

uv run python -m app.ingest --all --limit 50
uv sync --extra ml
uv run --extra ml python -m app.pipeline --reset

uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Открыть `http://127.0.0.1:8000`.

Если папка скопирована без git, команда `git clone` не нужна — просто перейдите
в каталог проекта. База и события в git не входят: на новой машине проект
стартует с пустой БД.

## Подробно

### 1. Переменные окружения

```bash
cp .env.example .env
```

Содержимое `.env`:

```dotenv
DATABASE_URL=postgresql+psycopg://newsflow:newsflow@localhost:5433/newsflow
EMBEDDING_MODEL=paraphrase-multilingual-MiniLM-L12-v2
EMBEDDING_DIM=384
```

- PostgreSQL в `docker-compose.yml` проброшен на **5433**, чтобы не конфликтовать
  с локальным кластером на 5432.
- Если 5433 занят, поменяйте порт в `docker-compose.yml` и в `DATABASE_URL`.
- `.env` не коммитится; `.env.example` — шаблон.
- Логин/пароль `newsflow/newsflow` — только для локальной разработки.

### 2. PostgreSQL + pgvector

Рекомендуемый путь:

```bash
docker compose up -d --wait db
docker compose ps
```

Ожидаемое состояние: контейнер `newsflow-db` со статусом `healthy`.

Если Docker Hub недоступен или зависает на pull (типично для РФ), возьмите
образ с зеркала и поставьте локальный тег:

```bash
docker pull mirror.gcr.io/pgvector/pgvector:pg16
docker tag mirror.gcr.io/pgvector/pgvector:pg16 pgvector/pgvector:pg16
docker compose up -d --wait db
```

Если `--wait` не поддерживается вашей версией Compose:

```bash
docker compose up -d db
docker compose ps        # дождитесь healthy
```

Права на Docker:

```bash
sudo usermod -aG docker "$USER"
```

После этого нужен повторный вход (или перезапуск терминала/IDE).
Временный вариант без группы — запускать compose через `sudo`;
приложение подключается по TCP, поэтому это работает:

```bash
sudo docker compose up -d --wait db
```

Остановить БД:

```bash
docker compose down
```

Удалить БД вместе с данными (осторожно):

```bash
docker compose down -v
```

#### Вариант без Docker

Нужен PostgreSQL 16 и установленное расширение pgvector:

```bash
sudo apt install postgresql-16 postgresql-16-pgvector
sudo -u postgres psql -c "CREATE DATABASE newsflow;"
sudo -u postgres psql -d newsflow -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

Создайте пользователя и выдайте права либо используйте своего. Затем
поправьте `DATABASE_URL` в `.env`. Миграция `0001` тоже выполняет
`CREATE EXTENSION IF NOT EXISTS vector`, но у пользователя должно быть
право на создание расширения (в Docker-образе оно есть).

### 3. Python-зависимости

```bash
uv sync
```

Это базовый набор: FastAPI, SQLAlchemy, Alembic, psycopg, ingest, тесты, ruff.
Виртуальное окружение создаётся в `.venv`, версия Python берётся из
`.python-version` (3.12). Если интерпретатора нет:

```bash
uv python install 3.12
```

Для пайплайна нужны эмбеддинги (torch + sentence-transformers):

```bash
uv sync --extra ml
```

`torch` ставится из CPU-индекса PyTorch (без CUDA), это настроено в
`pyproject.toml`; GPU не требуется.

> Важно: `uv sync` **без** `--extra ml` удаляет torch и sentence-transformers.
> Перед запуском пайплайна ставьте extra снова. Надёжнее запускать пайплайн
> через `uv run --extra ml ...`.

### 4. Миграции

```bash
uv run alembic upgrade head
uv run alembic current
uv run alembic check
```

- `0001` — схема, enum'ы, CHECK-инварианты, HNSW-индексы;
- `0002` — `credibility`, `confirmation_count`, `official_confirmed`;
- `0003` — диагностика статей (`processed_at`, `is_relevant`, `analysis`).

Проверить, что модели и миграции не разъехались:

```bash
uv run alembic check   # ожидается "No new upgrade operations detected"
```

Откатить всё (уничтожит данные):

```bash
uv run alembic downgrade base
```

### 5. Ingest

```bash
uv run python -m app.ingest --all --limit 50
uv run python -m app.ingest --feed tass --limit 20
```

Фиды:

- общие: ТАСС, РИА Новости, Интерфакс, 74.ru, v1.ru;
- официальные: МЧС России (новости и оперативная информация),
  МЧС Челябинской области, МЧС Волгоградской области.

МЧС отдаёт полный текст в `yandex:full-text`; у остальных RSS — заголовок
и краткое описание. Повторный запуск идемпотентен: точные дубли
отсекаются по `content_hash`, near-дубли сохраняются с `duplicate_of`.

Проверить, что легло:

```bash
psql "postgresql://newsflow:newsflow@localhost:5433/newsflow" \
  -c "select source, count(*) from articles group by source order by 2 desc;"
```

### 6. Пайплайн

```bash
uv sync --extra ml
uv run --extra ml python -m app.pipeline --reset
```

`--reset` удаляет события/связи и сбрасывает обработку статей — удобно для
чистой пересборки. Без `--reset` обрабатываются только новые статьи.
`--limit N` ограничивает число статей, `--batch-size` — размер батча.

При первом запуске скачивается модель `paraphrase-multilingual-MiniLM-L12-v2`
(~470 МБ) в `~/.cache/huggingface`. Если Hugging Face медленный:

```bash
HF_ENDPOINT=https://hf-mirror.com uv run --extra ml python -m app.pipeline --reset
```

Модель и её размерность (384) связаны со схемой БД. Смена модели на другую
размерность требует миграции векторных колонок и переиндексации.

Ожидаемый вывод (на текущем демо-пуле):

```
Обработано 382: релевантных 31, нерелевантных 351;
событий создано 19, привязано 8, без события 4
```

### 7. UI

```bash
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Для доступа с другой машины:

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Страницы:

- `/overview` — обзор пайплайна: воронка, классы, роли, источники, поток по дням;
- `/` — события, фильтры по классу/типу, поиск, сортировка;
- `/events/{id}` — карточка события, публикации, источники, правка класса;
- `/review` — очередь `needs_review` с исправлением класса;
- `/articles` — диагностика: релевантность, роль, класс, причины, пагинация;
- `/export/events.csv`, `/export/articles.csv` — выгрузка для разметки/отчёта;
- `/health` — проверка живости;
- `/docs` — OpenAPI (FastAPI).

Аутентификации нет: это локальный прототип, не выставляйте его в интернет.

### 8. Тесты и линтер

```bash
uv run pytest
uv run ruff check .
uv run ruff format .
```

Тесты схемы, кластеризации и UI требуют запущенной БД. Если PostgreSQL
недоступен, они **пропускаются**, а не падают; смотрите строку `skipped`.
Для полного прогона сначала поднимите БД и примените миграции.

## Структура

```
app/
  main.py            FastAPI + Jinja2-страницы
  analytics.py       агрегаты для обзора пайплайна
  config.py          настройки из .env
  db.py              engine и сессии
  models/            Event, Article, ArticleMention, enum'ы
  ingest/            RSS, нормализация, SimHash, запись статей
  pipeline/          анализ, гео, severity, эмбеддинги, кластеризация
  templates/         base, overview, index, event, review, articles
  static/style.css   CSS
migrations/          Alembic (0001–0003)
tests/               схема, анализ, кластеризация, web, export
docs/
  pipeline.md        контракт pipeline v0
  referat_1_1_...md  черновик главы 1.1
```

## Диагностика

**`permission denied ... docker.sock`**
Пользователь не в группе `docker`. `sudo usermod -aG docker "$USER"`,
затем повторный вход. Либо `sudo docker compose ...`.

**Docker Hub зависает на `Pulling from pgvector/pgvector`**
Используйте зеркало:

```bash
docker pull mirror.gcr.io/pgvector/pgvector:pg16
docker tag mirror.gcr.io/pgvector/pgvector:pg16 pgvector/pgvector:pg16
```

**`port is already allocated` / 5433 занят**
Поменяйте `5433:5432` в `docker-compose.yml` и порт в `DATABASE_URL`.

**`connection refused` / `psycopg.OperationalError`**
БД не запущена, не тот порт или неверные креды. Проверьте:

```bash
docker compose ps
psql "postgresql://newsflow:newsflow@localhost:5433/newsflow" -c "select 1;"
```

**`extension "vector" is not available`**
Образ не pgvector или расширение не установлено. Используйте
`pgvector/pgvector:pg16` либо `postgresql-16-pgvector` и
`CREATE EXTENSION vector;`.

**`ModuleNotFoundError: sentence_transformers`**
Не установлен extra: `uv sync --extra ml` (и запускайте через
`uv run --extra ml ...`).

**`uv sync` удалил torch после установки extra**
Это ожидаемо: extra не входит в базовый sync. Повторите
`uv sync --extra ml` или используйте `uv run --extra ml`.

**Падает скачивание модели с Hugging Face**
`HF_ENDPOINT=https://hf-mirror.com uv run --extra ml python -m app.pipeline --reset`.
Модель кешируется, повторный запуск быстрее.

**`alembic` жалуется на существующий тип/enum**
База в промежуточном состоянии. Посмотрите `alembic current`; для чистой
пересборки (уничтожит данные) — `alembic downgrade base && alembic upgrade head`.

**UI пустой**
Сначала ingest, затем pipeline. Проверьте:

```bash
uv run python -m app.ingest --all --limit 20
uv run --extra ml python -m app.pipeline
```

**Медленно на CPU**
Это нормально для первого прогона: загрузка модели и батчи. 382 статьи
обрабатываются меньше минуты после загрузки модели; инференс идёт на CPU.

## Ограничения прототипа

- Словарный baseline, не ML-каскад: возможны ложные срабатывания и пропуски.
- Военные действия и теракты вне области, кроме опасных последствий
  (пожар/разлив/обрушение).
- Гео — газетир, не NER; severity — regex.
- `credibility` и `resonance` — провизорные эвристики, веса не калиброваны.
- K=1: одна статья — одна связь; M:N и K=5 — шаг развития.
- МЧС федеральный и региональный считаются одной организацией.
- В текущем пуле мало многостатейных инцидентов; кластеризация демонстрируется
  на сериях предупреждений МЧС.

## Воспроизводимость

- Python закреплён в `.python-version` (3.12);
- зависимости — `uv.lock`;
- схема — миграции Alembic;
- тексты статей хранятся в БД, эмбеддинги можно пересчитать;
- версия анализа — `analysis_version = "pipeline-0.1"`.

Данные БД и `.env` в репозиторий не входят.
