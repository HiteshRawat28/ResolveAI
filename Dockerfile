FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /workspace

COPY pyproject.toml ./
COPY apps/api ./apps/api
COPY apps/simulator ./apps/simulator
COPY packages ./packages
COPY alembic.ini ./
COPY migrations ./migrations
COPY tests ./tests

RUN python -m pip install --no-cache-dir --upgrade pip==26.0.1 \
    && python -m pip install --no-cache-dir ".[dev]"

RUN useradd --create-home --uid 10001 resolveai \
    && chown -R resolveai:resolveai /workspace

USER resolveai

CMD ["uvicorn", "resolveai_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
