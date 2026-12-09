#!/bin/sh
set -eu

# Ждём БД: контейнер может стартовать раньше, чем PostgreSQL начнёт принимать
# соединения, особенно после перезапуска docker compose.
python - <<'PY'
import os
import sys
import time

from sqlalchemy import create_engine, text

url = os.environ.get("DATABASE_URL")
if not url:
    print("DATABASE_URL не задан", file=sys.stderr)
    sys.exit(1)

last_error: Exception | None = None
for attempt in range(1, 61):
    try:
        engine = create_engine(url, pool_pre_ping=True)
        with engine.connect() as connection:
            connection.execute(text("select 1"))
        print("База данных готова")
        break
    except Exception as exc:  # noqa: BLE001
        last_error = exc
        print(f"Ожидание базы данных ({attempt}/60): {exc}", file=sys.stderr)
        time.sleep(2)
else:
    print(f"База данных не стала доступна: {last_error}", file=sys.stderr)
    sys.exit(1)
PY

# Миграции идемпотентны: при каждом старте доводим схему до head.
alembic upgrade head

# Позволяет запускать разовые команды:
#   docker compose run --rm app python -m app.pipeline --reset
exec "$@"
