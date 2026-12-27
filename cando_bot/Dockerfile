FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml requirements.txt README.md ./
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
COPY scripts ./scripts
COPY data ./data

RUN python -m pip install --upgrade pip && python -m pip install .

# Apply schema migrations before starting the Telegram long-polling process.
CMD ["sh", "-c", "alembic upgrade head && python -m app.main"]
