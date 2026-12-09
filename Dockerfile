# syntax=docker/dockerfile:1

# ---- 1. Build the SPA -------------------------------------------------------
FROM node:24-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2. Python runtime ----------------------------------------------------------
FROM python:3.11-slim AS runtime
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv UV_COMPILE_BYTECODE=1 \
    PATH=/opt/venv/bin:$PATH \
    SENTINEL_STATIC_DIR=/app/static SENTINEL_DATA_DIR=/app/data/runtime \
    PORT=8000
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY sentinel/ ./sentinel/
# Runtime inputs only: dev scenarios. Held-out scenarios and all labels stay out of the image.
COPY data/scenarios/dev/ ./data/scenarios/dev/
COPY --from=web /web/dist ./static
RUN useradd --create-home --uid 10001 app && mkdir -p /app/data/runtime && chown -R app /app/data
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import os,urllib.request;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/health')"
CMD ["sh", "-c", "exec uvicorn sentinel.api.main:app --host 0.0.0.0 --port ${PORT} --workers 1"]
