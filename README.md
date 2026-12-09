# NewsFlow Analyzer

Веб-приложение для семантического анализа русскоязычных новостных потоков
об опасных явлениях. Прототип v0: RSS → фильтр релевантности → эмбеддинги →
кластеризация публикаций в события → визуализация результата.

> Текущее состояние, ключевые решения и следующие шаги — в `HANDOFF.md`.
> Презентация и текст выступления — в `docs/presentation/`.
> Отчёт по практике в репозиторий не входит.

## Что уже работает

- ingest RSS с дедупликацией (`content_hash` + SimHash);
- словарный анализ: релевантность, роль, класс, гео, severity;
- эмбеддинги `paraphrase-multilingual-MiniLM-L12-v2` (384d, L2);
- guard-кластеризация: класс + гео + окно дат + косинус;
- события, связи статья–событие, `credibility`, `resonance`, `needs_review`;
- страница «Поток данных»: воронка обработки и активность по дням;
- события и карточка события;
- источники: здоровье фидов, статьи и связанные события;
- страница «Все статьи»: диагностика релевантности, роли и класса;
- настраиваемая пагинация на событиях и статьях;
- автоматический сбор RSS по расписанию с запуском пайплайна;
- полная сборка и запуск через Docker Compose: БД + приложение, миграции при
  старте, ML-зависимости внутри образа;
- 72 теста, миграции Alembic `0001–0004`, спецификация `docs/pipeline.md`.

## Требования

- Linux, macOS или Windows с WSL2;
- Docker + Docker Compose v2 — для рекомендуемого запуска всего стека;
- Python **3.12** (закреплён в `.python-version`) и
  [uv](https://docs.astral.sh/uv/) — только для локального режима разработки;
- Git;
- ~8–10 ГБ свободного места (Docker-образ с torch + модель эмбеддингов + БД);
- 8 ГБ RAM минимум, 16 ГБ комфортно;
- доступ в интернет для RSS-фидов, Docker Hub и Hugging Face.

Проверка:

```bash
python3 --version
uv --version
docker --version
docker compose version
git --version
```

Если `uv` не установлен (нужен только для локального режима):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

## Быстрый старт через Docker Compose

Рекомендуемый путь: PostgreSQL и само приложение собираются и запускаются
одной командой. Docker-образ уже содержит ML-зависимости, поэтому ingest,
пайплайн и автосбор работают без установки Python на хост.

```bash
git clone <URL-репозитория> NewsFlowAnalyzer
cd NewsFlowAnalyzer

cp .env.example .env
docker compose up -d --build --wait
```

Открыть `http://127.0.0.1:8000`.

Что происходит при старте:

- поднимается PostgreSQL 16 + pgvector (`db`);
- собирается образ приложения из `Dockerfile` (`app`);
- приложение ждёт готовности БД, применяет `alembic upgrade head` и запускает
  Uvicorn на `0.0.0.0:8000`;
- модель эмбеддингов при первом запуске пайплайна скачивается в volume
  `hf_cache`, поэтому переживает перезапуски и пересборки контейнера.

Проверка живости и состояния:

```bash
curl http://127.0.0.1:8000/health
docker compose ps
docker compose logs -f app
```

Заполнить демонстрационными данными можно двумя способами.

Через UI: откройте `http://127.0.0.1:8000/collection` и нажмите
«Запустить сейчас». По умолчанию выбраны все фиды и включён запуск пайплайна
после загрузки.

Через CLI:

```bash
docker compose exec app python -m app.ingest --all --limit 50
docker compose exec app python -m app.pipeline --reset
```

Разовые команды можно выполнять и в отдельном контейнере:

```bash
docker compose run --rm app python -m app.pipeline --reset
```

Остановка:

```bash
docker compose down          # остановить, данные сохранить
docker compose down -v       # удалить БД и кеш модели
```

После изменения кода или зависимостей:

```bash
docker compose up -d --build --wait
```

Если порт `8000` занят:

```bash
APP_PORT=8010 docker compose up -d --build
```

Внутри compose приложение подключается к БД по адресу `db:5432`, а не
`localhost:5433`: это задаётся переменной `DATABASE_URL` в
`docker-compose.yml`. Порт `5433` нужен только для доступа к БД с хоста.

> `.env` нужен compose для подстановки переменных и локального запуска, но в
> Docker-образ не копируется. В контейнере действуют переменные из
> `docker-compose.yml`.

## Локальный запуск без контейнера приложения

Этот вариант удобен для разработки: Python и `uv` работают на хосте, а
PostgreSQL остаётся в Docker.

```bash
git clone <URL-репозитория> NewsFlowAnalyzer
cd NewsFlowAnalyzer

cp .env.example .env

docker compose up -d --wait db

# Базовые зависимости + ML для пайплайна и автосбора
uv sync --extra ml

uv run --extra ml alembic upgrade head

uv run --extra ml python -m app.ingest --all --limit 50
uv run --extra ml python -m app.pipeline --reset

uv run --extra ml uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Открыть `http://127.0.0.1:8000`.

Проверка живости:

```bash
curl http://127.0.0.1:8000/health
```

Если папка скопирована без git, команда `git clone` не нужна — просто перейдите
в каталог проекта. База и события в git не входят: на новой машине проект
стартует с пустой БД.

Если нужен только UI без пайплайна и автосбора:

```bash
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

В этом режиме ingest и пайплайн запускаются вручную, а шаг пайплайна в
автосборе завершится ошибкой без ML-extra.

## Подробно

### 1. Переменные окружения

```bash
cp .env.example .env
```

Содержимое `.env.example`:

```dotenv
DATABASE_URL=postgresql+psycopg://newsflow:newsflow@localhost:5433/newsflow
EMBEDDING_MODEL=paraphrase-multilingual-MiniLM-L12-v2
EMBEDDING_DIM=384
SCHEDULER_ENABLED=true
APP_PORT=8000
```

- PostgreSQL в `docker-compose.yml` проброшен на **5433**, чтобы не конфликтовать
  с локальным кластером на 5432.
- Если 5433 занят, поменяйте порт в `docker-compose.yml` и в `DATABASE_URL`.
- `.env` не коммитится; `.env.example` — шаблон.
- Логин/пароль `newsflow/newsflow` — только для локальной разработки.
- `SCHEDULER_ENABLED=false` полностью отключает встроенный планировщик
  автосбора. Ручной запуск со страницы «Автосбор» при этом остаётся доступен.
- `APP_PORT` задаёт внешний порт приложения в Docker Compose (по умолчанию
  `8000`); на локальный Uvicorn он не влияет.

### 2. PostgreSQL + pgvector

Если приложение тоже запускается в Docker, отдельно поднимать БД не нужно:

```bash
docker compose up -d --build --wait
docker compose ps
```

Если нужен только PostgreSQL (локальный запуск приложения):

```bash
docker compose up -d --wait db
docker compose ps
```

Ожидаемое состояние: контейнер `newsflow-db` со статусом `healthy`; при полном
запуске — ещё `newsflow-app` со статусом `healthy` и порт `8000`.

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

Полный набор для ingest, пайплайна, тестов и автосбора:

```bash
uv sync --extra ml
```

Это базовые зависимости (FastAPI, SQLAlchemy, Alembic, psycopg, ingest,
pytest, ruff) плюс `torch` и `sentence-transformers` для эмбеддингов.
Виртуальное окружение создаётся в `.venv`, версия Python берётся из
`.python-version` (3.12). Если интерпретатора нет:

```bash
uv python install 3.12
```

`torch` ставится из CPU-индекса PyTorch (без CUDA), это настроено в
`pyproject.toml`; GPU не требуется.

> Важно: `uv sync` **без** `--extra ml` удаляет torch и sentence-transformers.
> Для пайплайна и автосбора используйте `uv sync --extra ml` и запускайте
> команды через `uv run --extra ml ...`.

### 4. Миграции

```bash
uv run --extra ml alembic upgrade head
uv run --extra ml alembic current
uv run --extra ml alembic check
```

Миграции:

- `0001` — схема, enum'ы, CHECK-инварианты, HNSW-индексы;
- `0002` — `credibility`, `confirmation_count`, `official_confirmed`;
- `0003` — диагностика статей (`processed_at`, `is_relevant`, `analysis`);
- `0004` — настройки автоматического сбора (`collection_settings`).

`alembic current` должен показывать `0004 (head)`.

Проверить, что модели и миграции не разъехались:

```bash
uv run --extra ml alembic check   # ожидается "No new upgrade operations detected"
```

Откатить всё (уничтожит данные):

```bash
uv run --extra ml alembic downgrade base
```

### 5. Ingest

```bash
uv run --extra ml python -m app.ingest --all --limit 50
uv run --extra ml python -m app.ingest --feed tass --limit 20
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
uv run --extra ml python -m app.pipeline --reset
```

`--reset` удаляет события/связи и сбрасывает обработку статей — удобно для
чистой пересборки. Без `--reset` обрабатываются только новые статьи.
`--limit N` ограничивает число статей, `--batch-size` — размер батча.

При первом запуске скачивается модель `paraphrase-multilingual-MiniLM-L12-v2`
(~470 МБ) в `~/.cache/huggingface` (в Docker — в volume `hf_cache`).
Если Hugging Face медленный, локально:

```bash
HF_ENDPOINT=https://hf-mirror.com uv run --extra ml python -m app.pipeline --reset
```

В Docker endpoint передаётся через переменную окружения:

```bash
HF_ENDPOINT=https://hf-mirror.com docker compose up -d --build
docker compose exec app python -m app.pipeline --reset
```

Модель и её размерность (384) связаны со схемой БД. Смена модели на другую
размерность требует миграции векторных колонок и переиндексации.

Пример вывода (числа зависят от содержимого RSS):

```text
Обработано N: релевантных R, нерелевантных I;
событий создано C, привязано L, без события S
```

### 7. Автоматический сбор

Страница: `http://127.0.0.1:8000/collection`.

На странице можно:

- включить или отключить автосбор;
- задать общий интервал в минутах;
- выбрать источники;
- задать лимит статей на фид;
- включить запуск пайплайна после загрузки;
- посмотреть статус последнего запуска;
- запустить сбор вручную кнопкой «Запустить сейчас».

Настройки хранятся в таблице `collection_settings`. Встроенный планировщик:

- запускается вместе с UI-сервером;
- проверяет расписание каждые 15 секунд;
- выполняет выбранные фиды и, при необходимости, пайплайн;
- не допускает одновременного ручного и автоматического запуска;
- работает только пока запущен один экземпляр приложения.

По умолчанию автосбор выключен. Для шага пайплайна нужен ML-extra, поэтому
UI-сервер лучше запускать так:

```bash
uv run --extra ml uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 8. UI

В Docker Compose UI уже запущен:

```bash
docker compose up -d --build
```

Локально без контейнера приложения:

```bash
uv run --extra ml uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Для доступа с другой машины:

```bash
uv run --extra ml uvicorn app.main:app --host 0.0.0.0 --port 8000
```

В Docker приложение уже слушает `0.0.0.0:8000`; доступ с другой машины
определяется пробросом порта `APP_PORT` в `docker-compose.yml`.

Страницы:

- `/flow` — поток данных: воронка, обработанные статьи и созданные события
  по дням, интервал 7/14/30/90 дней;
- `/` — события: фильтры, сортировка, пагинация;
- `/events/{id}` — карточка события и публикации;
- `/sources` — здоровье источников;
- `/sources/{source}` — статьи и события выбранного источника;
- `/articles` — все статьи: диагностика, фильтры, пагинация;
- `/collection` — настройки автоматического сбора;
- `/health` — проверка живости;
- `/docs` — OpenAPI (FastAPI).

Пагинация на событиях и статьях настраивается через `per_page`:
`10`, `20`, `50` или `100`. Фильтры и сортировка сохраняются в ссылках.

Аутентификации нет: это локальный прототип, не выставляйте его в интернет.

### 9. Тесты и линтер

```bash
uv run --extra ml pytest
uv run ruff check .
uv run ruff format .
```

Тесты схемы, кластеризации и UI требуют запущенной БД. Если PostgreSQL
недоступен, они **пропускаются**, а не падают; смотрите строку `skipped`.
Для полного прогона сначала поднимите БД и примените миграции.

## Структура

```text
Dockerfile             образ приложения (Python 3.12 + ML-extra)
docker-compose.yml     PostgreSQL + приложение
docker/entrypoint.sh   ожидание БД, миграции, запуск команды
.dockerignore          исключения из контекста сборки
app/
  main.py            FastAPI + Jinja2-страницы
  analytics.py       агрегаты для «Потока данных» и источников
  collection.py      ручной и автоматический сбор RSS + пайплайн
  scheduler.py       фоновый планировщик автосбора
  config.py          настройки из .env
  db.py              engine и сессии
  models/            Event, Article, ArticleMention, CollectionSettings
  ingest/            RSS, нормализация, SimHash, запись статей
  pipeline/          анализ, гео, severity, эмбеддинги, кластеризация
  templates/         base, flow, index, event, sources, articles, collection
  static/style.css   CSS
migrations/          Alembic (0001–0004)
tests/               схема, анализ, кластеризация, web, автосбор
docs/pipeline.md     контракт pipeline v0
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

**`port is already allocated` / 5433 или 8000 занят**
Для БД поменяйте `5433:5432` в `docker-compose.yml` и порт в `DATABASE_URL`.
Для приложения задайте другой внешний порт:
`APP_PORT=8010 docker compose up -d --build`.

**Сборка Docker-образа занимает много места**
Образ содержит torch и sentence-transformers, поэтому занимает около 3,8 ГБ.
Для сборки и кеша модели рекомендуется не меньше 8–10 ГБ свободного места.
Модель хранится в отдельном volume `hf_cache` и не пересчитывается при
перезапуске.

**Контейнер `app` не становится `healthy`**
Посмотрите логи: `docker compose logs app`. Чаще всего это недоступная БД,
неприменённая миграция или занятый порт. Проверьте `docker compose ps` и
`curl http://127.0.0.1:8000/health`.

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

**`relation "collection_settings" does not exist`**
Не применены миграции. Выполните:

```bash
uv run alembic upgrade head
```

**`ModuleNotFoundError: sentence_transformers`**
Не установлен extra: `uv sync --extra ml` (и запускайте через
`uv run --extra ml ...`).

**`uv sync` удалил torch после установки extra**
Это ожидаемо: extra не входит в базовый sync. Повторите
`uv sync --extra ml` или используйте `uv run --extra ml`.

**Падает скачивание модели с Hugging Face**
Локально:
`HF_ENDPOINT=https://hf-mirror.com uv run --extra ml python -m app.pipeline --reset`.
В Docker:
`HF_ENDPOINT=https://hf-mirror.com docker compose up -d --build`, затем
`docker compose exec app python -m app.pipeline --reset`.
Модель кешируется в `hf_cache`, повторный запуск быстрее.

**`alembic` жалуется на существующий тип/enum**
База в промежуточном состоянии. Посмотрите `alembic current`; для чистой
пересборки (уничтожит данные) — `alembic downgrade base && alembic upgrade head`.

**UI пустой**
Сначала ingest, затем pipeline. Проверьте:

```bash
uv run --extra ml python -m app.ingest --all --limit 20
uv run --extra ml python -m app.pipeline
```

**Автосбор не срабатывает**
Проверьте, что:

- автосбор включён на странице `/collection`;
- `SCHEDULER_ENABLED` не равен `false`;
- UI-сервер запущен и не остановлен;
- запущен только один экземпляр приложения;
- интервал уже истёк (планировщик проверяет расписание каждые 15 секунд).

**Автосбор завершается ошибкой на шаге пайплайна**
Запустите UI-сервер с ML-extra:

```bash
uv run --extra ml uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Медленно на CPU**
Это нормально для первого прогона: загрузка модели и батчи. После загрузки
модели обработка идёт заметно быстрее; GPU не требуется.

## Ограничения прототипа

- Словарный baseline, не ML-каскад: возможны ложные срабатывания и пропуски.
- Военные действия и теракты вне области, кроме опасных последствий
  (пожар/разлив/обрушение).
- Гео — газетир, не NER; severity — regex.
- `credibility` и `resonance` — провизорные эвристики, веса не калиброваны.
- K=1: одна статья — одна связь; M:N и K=5 — шаг развития.
- МЧС федеральный и региональный считаются одной организацией.
- `needs_review` показывается бейджем и фильтром «Ревью», но ручной правки
  класса и действий «подтвердить/отклонить» в UI пока нет.
- Автосбор работает внутри UI-процесса: нет внешнего cron, ретраев и backoff.
- В текущем пуле мало многостатейных инцидентов; кластеризация демонстрируется
  на сериях предупреждений МЧС.
- Аутентификации нет.

## Воспроизводимость

- Python закреплён в `.python-version` (3.12);
- зависимости — `uv.lock`;
- Docker-образ собирается из `Dockerfile` и `uv.lock`;
- схема — миграции Alembic, голова `0004`; в контейнере применяются при старте;
- тексты статей хранятся в БД, эмбеддинги можно пересчитать;
- настройки автосбора хранятся в БД;
- версия анализа — `analysis_version = "pipeline-0.1"`.

Данные БД и `.env` в репозиторий не входят.
