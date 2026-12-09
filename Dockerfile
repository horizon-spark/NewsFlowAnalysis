# syntax=docker/dockerfile:1

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    HF_HOME=/home/newsflow/.cache/huggingface \
    PATH="/opt/venv/bin:$PATH"

# libgomp нужен torch; остальные пакеты ставятся wheels-колёсами.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv==0.11.6

WORKDIR /app

# Сначала только зависимости: слой кешируется, пока не изменился uv.lock.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra ml --no-install-project

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app

RUN useradd --create-home --uid 1000 newsflow \
    && mkdir -p "$HF_HOME" \
    && chown -R newsflow:newsflow /app "$HF_HOME"

COPY --chmod=755 docker/entrypoint.sh /usr/local/bin/newsflow-entrypoint

USER newsflow

EXPOSE 8000

ENTRYPOINT ["newsflow-entrypoint"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
