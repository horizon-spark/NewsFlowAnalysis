# Handoff: NewsFlow Analyzer

**Дата:** 09.12.2026  
**Статус:** первая демо-версия зафиксирована: пайплайн + визуализация, данные в
локальной БД. Добавлена полная сборка через Docker Compose: PostgreSQL и
приложение поднимаются одной командой, миграции применяются при старте,
ML-зависимости уже внутри образа. Подготовлены презентация на 9 слайдов и
текст выступления на 5–7 минут.  
**Репозиторий:** `/home/horizon-spark/GitHub/NewsFlowAnalyzer`  
**Ветка:** `main`; последний закоммиченный коммит — `Make README launch
instructions current`, доработка Docker Compose пока в рабочем дереве.

## 1. Что это

Дипломный проект: веб-приложение для семантического анализа русскоязычных
новостных потоков об опасных явлениях. Уровень — бакалавриат, защита
предположительно июнь 2027.

Домен: пожары, геологические, гидрологические, метеорологические,
техногенные и химические/нефтяные инциденты. Система собирает RSS, отсекает
нерелевантное, определяет роль публикации и класс опасного явления, объединяет
публикации об одном событии и показывает результат в визуальном интерфейсе.

Ключевая идея диплома: **роль публикации принадлежит связи статья–событие**, а не
статье; резонанс события считается только по primary/update-связям и отделён от
достоверности (credibility).

## 2. Текущее состояние (проверено 09.12.2026)

| Компонент | Состояние |
|---|---|
| Python | 3.12.3 на хосте, закреплён в `.python-version` |
| uv | 0.11.6 |
| PostgreSQL | 16 + pgvector, Docker-контейнер `newsflow-db`, healthy, порт **5433** |
| Приложение в Docker | `newsflow-app`, healthy, порт **8000**, миграции при старте |
| Миграции | `0001`–`0004` (`alembic current` → `0004`) |
| Данные | локальный демо-прогон: **890 статей**, 93 релевантных, **67 событий**, 87 связей |
| Тесты | **72 passed** (`uv run --extra ml pytest`) |
| ML-extra | в образе и локально: `torch 2.15.0+cpu`, `sentence-transformers 6.3.0` |
| Модель | `paraphrase-multilingual-MiniLM-L12-v2`, 384d; в Docker — volume `hf_cache` |
| UI | Docker `http://127.0.0.1:8000` или локальный Uvicorn; страницы: поток, события, источники, статьи, автосбор |
| Git | доработка Docker Compose в рабочем дереве, не закоммичена |

Данные БД и `.env` в git **не входят**. На новой машине проект стартует с пустой
БД; демо-состояние воспроизводится командами ingest + pipeline.

## 3. Быстрый старт

Полный стек в Docker (приложение + БД, миграции автоматически):

```bash
cd /home/horizon-spark/GitHub/NewsFlowAnalyzer
cp .env.example .env
docker compose up -d --build --wait
curl http://127.0.0.1:8000/health
```

Заполнить демо-данными: открыть `http://127.0.0.1:8000/collection` и нажать
«Запустить сейчас» (по умолчанию все фиды + пайплайн) либо выполнить:

```bash
docker compose exec app python -m app.ingest --all --limit 50
docker compose exec app python -m app.pipeline --reset
```

Открыть `http://127.0.0.1:8000`.

Локальный режим разработки (в Docker только БД):

```bash
docker compose up -d --wait db
uv sync --extra ml
uv run --extra ml pytest
uv run alembic check
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Если Docker Hub зависает на pull:

```bash
docker pull mirror.gcr.io/pgvector/pgvector:pg16
docker tag mirror.gcr.io/pgvector/pgvector:pg16 pgvector/pgvector:pg16
docker compose up -d --wait db
```

Первый запуск пайплайна в контейнере скачивает модель в volume `hf_cache`
(~470 МБ). Образ приложения с torch занимает около 3,8 ГБ. Подробная установка
на другой машине, включая вариант без Docker, — в `README.md`.

## 4. Что реализовано

| Слой | Где | Статус |
|---|---|---|
| Схема БД, enum'ы, CHECK, HNSW | `migrations/0001–0004`, `app/models` | готово |
| RSS-ingest, нормализация, SimHash-дедуп | `app/ingest` | готово |
| Словарный анализ: релевантность/роль/класс/гео/severity | `app/pipeline/analysis.py`, `geo.py`, `severity.py` | v0 |
| Эмбеддинги MiniLM 384d | `app/pipeline/embeddings.py` | готово |
| Guard-кластеризация и события | `app/pipeline/clustering.py` | v0 |
| Агрегаты `kind/credibility/resonance` | `app/pipeline/aggregation.py` | v0 |
| CLI пайплайна | `app/pipeline/__main__.py`, `run.py` | готово |
| Агрегаты для обзора | `app/analytics.py` | готово |
| UI: поток данных, события, источники, статьи, автосбор | `app/main.py`, `app/templates`, `app/static` | готово |
| Ревью: бейдж `needs_review` и фильтр «Ревью» | `app/main.py`, `index.html`, `base.html` | готово |
| Визуальная тема (Guardian-inspired) | `app/static/style.css`, `app/templates/base.html` | v1 |
| Docker Compose: БД + приложение | `Dockerfile`, `docker-compose.yml`, `docker/entrypoint.sh` | готово |
| Тесты | `tests` | 72 passed |

Текущий демо-результат: **67 событий**, из них 4 `warning` (дневные прогнозы
МЧС и сводки «На контроле», по 5–8 публикаций) и 63 `incident`. Большинство
инцидентов в пуле — синглтоны: независимых публикаций об одном пожаре или
происшествии пока мало. Это ограничение пула, а не алгоритма. 45 событий
помечены `needs_review`; в UI они видны бейджем и фильтром «Ревью», но ручной
правки класса и действий подтверждения пока нет.

## 5. Ключевые решения

Не менять без причины и без миграции:

1. **Одна БД** PostgreSQL + pgvector; отдельный векторный сервис не нужен.
2. **Роль на связи** `article_mentions`, а не в `articles`.
3. **`is_primary` — generated column**; в INSERT её писать нельзя.
4. **Релевантность до создания события**: мусор не порождает `events`.
5. **`other_reason` с CHECK**; инвариант «`other_reason` заполнен ⟺ класс `other`»
   держится схемой, а не соглашениями.
6. **`centroid_sum` — сумма L2-векторов**, не среднее; косинус pgvector нормирует.
7. **Credibility отдельно от resonance**: заметность ≠ доверие.
8. **Две рамки данных**: естественный поток (ТАСС/РИА/Интерфакс/74.ru/v1.ru)
   для prevalence/precision и официальный обогащённый (МЧС) для positives,
   ролей и credibility. Смешивать в одну «удобную» выборку нельзя.
9. **Военное/криминальное/PR — вне области**, кроме опасных последствий
   (пожар, разлив, обрушение). Биолого-социальные ЧС — осознанно вне MVP;
   обоснование должно быть в главе 2.
10. **K=1** в v0: одна статья — одна связь. M:N и K=5 — шаг развития.
11. Пороги v0: косинус **0.78** (инцидент, известное гео), **0.85** (гео события
    неизвестно), **0.90** (warning без гео); окна **3 дня** для инцидентов,
    **7 дней** для предупреждений.
12. Модель 384d связана со схемой; смена размерности требует миграции
    векторных колонок и переиндексации.

## 6. Поток v0

```
RSS → articles (SimHash-дедуп)
  → анализ: relevant? role? class? geo? severity?
  → нерелевантно: processed_at, без события
  → advice/mention: processed_at, без события (в v0)
  → incident/update/warning:
      эмбеддинг title+lead → поиск кандидата (класс + гео + дата + косинус)
      → link к событию или новое событие
  → агрегаты события: kind, severity, credibility, resonance
  → UI
```

Контракт подробно: `docs/pipeline.md`.

## 7. Ограничения и техдолг

- Словарный baseline, не ML-каскад: ложные срабатывания и пропуски не измерены.
- Аннотации и gold-сета пока нет; P/R не считались.
- Гео — газетир, не NER; падежи покрыты частично (например, «Кривом Роге» —
  отдельный алиас).
- Severity — regex; таблицы и сложные формулировки МЧС не разбираются.
- `credibility`/`resonance` — провизорные эвристики, веса не калиброваны.
- Нет реестра `sources`: МЧС федеральный и региональный группируются по префиксу.
- Нет K=5/M:N-связывания, нет планировщика/фонового запуска.
- Нет full-text fetch для медиа: у них только RSS-сводки.
- Нет авторизации; UI — локальный прототип.
- Нет `related_events`; связанные события (шторм и его последствия) пока
  остаются разными кластерами.
- Данные БД локальные, без бэкапов.

## 8. Что дальше (приоритеты)

1. **Разметка 100 статей + гайдлайны** — критический путь. Без неё нельзя
   утверждать качество фильтра и калибровать пороги.
2. **Оценка словаря**: precision/recall релевантности и ролей, confusion matrix,
   bootstrap CI; правка правил по ошибкам.
3. **Основной сет 300**: все официальные + все keyword-хиты + случайная часть;
   active learning для следующих батчей.
4. **ML-каскад и NER-слоты**: zero-shot/логрег на эмбеддингах, NER для гео,
   сравнение с словарём.
5. **Реестр `sources`** и независимость подтверждений; credibility как отдельная
   ось.
6. **Оценка кластеризации**: BCubed, sweep по порогу; для многостатейных
   инцидентов нужен более длинный поток.
7. **UI**: ручная правка роли/класса, слияние событий, действия в ревью,
   аутентификация при выносе наружу.
8. **Глава 1**: 1.1 уже есть (`docs/referat_1_1_predmetnaya_oblast.md`);
   написать 1.2 (методы и системы), 1.3 (постановка задачи и требования),
   1.4 (выводы). Использовать числа прототипа.
9. **Отчёт по практике**: вынесен из репозитория в
   `/home/horizon-spark/OpenCodeFolder/CourseWork/PracticeReport/`; при изменениях
   обновлять там цифры и скриншоты.

## 9. План разметки

Пилот 100:

- 30 официальных (все МЧС),
- 20 general keyword-хитов,
- 50 случайных general.

Поля CSV: `article_id, source, published_at, title, lead, frame, sample_reason,
relevant, role, hazard_class, other_reason, severity_*, notes`.

- `frame` = `natural` / `official`; `sample_reason` = `random` / `keyword`.
- `event_key` на пилоте **не размечать** — это отдельный дорогой проход.
- 2 аннотатора, 10–15% перекрытия, κ/α.
- Метрики: precision на natural, recall на enriched, BCubed для кластеризации,
  bootstrap CI; не смешивать рамки без весов.

## 10. Подводные камни

- **ТАСС** отдаёт 403 на UA с ботоподобным суффиксом; в коде браузерный UA,
  не «улучшать» обратно.
- **Docker Hub** может зависать на pull; использовать `mirror.gcr.io`.
- **`uv sync` без `--extra ml` удаляет torch**; для пайплайна —
  `uv sync --extra ml` или `uv run --extra ml`.
- **Hugging Face** может быть медленным; `HF_ENDPOINT=https://hf-mirror.com`.
- **Изоляция тестов**: `create_all(checkfirst=False)` в `tests/conftest.py`
  обязателен; иначе тесты пишут в `public` и «съедают» sequence.
- **`is_primary`** — generated; не писать в INSERT.
- **`--reset`** удаляет события/связи и сбрасывает обработку статей. Не запускать
  без подтверждения.
- **Не смешивать** natural и official выборки в одной метрике.
- **МЧС региональные** дублируют федеральные; это не независимое подтверждение.
- **Военная/криминальная/PR** повестка отсекается правилами; при правках легко
  сломать precision.
- **UI без авторизации**; не выставлять в интернет.

## 11. Полезные команды

```bash
# Docker: полный стек
docker compose up -d --build
docker compose ps
docker compose logs -f app
docker compose down
docker compose down -v          # удалит БД и кеш модели

# Docker: команды внутри приложения
docker compose exec app python -m app.ingest --all --limit 50
docker compose exec app python -m app.pipeline --reset
docker compose exec app alembic current
docker compose run --rm app python -m app.pipeline --reset

# БД
docker compose up -d --wait db
psql "postgresql://newsflow:newsflow@localhost:5433/newsflow"

# Миграции (локально)
uv run alembic upgrade head
uv run alembic current
uv run alembic check

# Ingest (локально)
uv run python -m app.ingest --all --limit 50
uv run python -m app.ingest --feed tass --limit 20

# Пайплайн (локально)
uv run --extra ml python -m app.pipeline --reset
uv run --extra ml python -m app.pipeline

# UI (локально)
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000

# Тесты/линтер
uv run --extra ml pytest
uv run ruff check .
uv run ruff format .
```

## 12. Где что лежит

```
Dockerfile             образ приложения с ML-extra
docker-compose.yml     PostgreSQL + приложение
docker/entrypoint.sh   ожидание БД, миграции, запуск
app/main.py            FastAPI + Jinja2
app/analytics.py       агрегаты для обзора пайплайна
app/models/            Event, Article, ArticleMention, enum'ы
app/ingest/            RSS, нормализация, SimHash, запись
app/pipeline/          анализ, гео, severity, эмбеддинги, кластеризация
app/templates/         base, flow, index, event, sources, source_detail,
                       articles, collection, _macros
app/static/style.css   CSS (Guardian-inspired тема)
migrations/            0001–0004
tests/                 72 теста
docs/pipeline.md       контракт pipeline v0
docs/presentation/     PPTX/PDF, текст выступления, скриншоты, сборка слайдов
docs/referat_1_1...md  черновик главы 1.1
README.md              установка на другой машине
```

Отчёт по практике и скриншоты лежат вне репозитория:
`/home/horizon-spark/OpenCodeFolder/CourseWork/PracticeReport/`.

## 13. Последние коммиты

Текущий коммит — `Restyle UI with an editorial theme and freeze the v0 demo`
(визуальная доработка: редакционная тема, тёплая палитра, наборные заголовки).

```
7c8be14 Split activity charts and add interval selection
6063a5e Show daily processing and event activity on data flow page
dfa831a Add configurable pagination to events and articles
792bf14 Compact UI with help dialogs and collapsible filters
81e7e88 Add automatic collection scheduler and settings page
96afb06 Split pipeline and sources into dedicated pages
123fdbe Add pipeline overview, review edits, and CSV export
31690b1 Remove abstracts
fba34ac Add project handoff
8b6fc7f Add cross-machine setup instructions
67dbde1 Add pipeline v0, minimal UI, and integration tests
b97d041 Add MCHS operational RSS feed
dd17ff1 Add official MCHS RSS feeds with full-text parsing
1287384 Add RSS ingest with SimHash deduplication
c0aad24 Isolate schema tests from public schema
357e375 Add credibility metric to events
96cd73a Add thesis chapter 1.1 materials
1ea51ae Add project skeleton and initial schema
```

## 14. Definition of done для следующего этапа

- 100 статей размечены, гайдлайны зафиксированы, IAA посчитан.
- Есть P/R словарного фильтра и ролей с CI; пороги откалиброваны.
- Основной сет 300 размечен; зафиксирован gold-сет.
- Решение по credibility и bio-social зафиксировано в тексте главы 2.
- UI стабилен; пайплайн воспроизводится с чистой БД.
- Глава 1 (1.2–1.4) написана и согласована с архитектурой.
