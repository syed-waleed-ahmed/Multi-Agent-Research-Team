# syntax=docker/dockerfile:1.7
# Single image that serves both the website and its API.
# Works on any container host; the reference free deployment is Render Free.

# ---------------------------------------------------------------------------
# Stage 1 — build the React frontend into static files
# ---------------------------------------------------------------------------
FROM node:22-alpine AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------------------
# Stage 2 — Python runtime
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/app/.venv/bin:$PATH \
    HOME=/home/app \
    FRONTEND_DIST=/app/frontend/dist \
    DATABASE_URL=sqlite:////app/data/research.db \
    EPHEMERAL_DISK=true \
    HOST=0.0.0.0 \
    PORT=8000

RUN useradd --create-home --home-dir /home/app --uid 10001 app
WORKDIR /app

# The versions of uv.lock, hashes checked: the ones CI has tested, not those of the day the
# image is built. Compiled here because the app's user cannot write to the folder later.
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN --mount=from=ghcr.io/astral-sh/uv:0.14.0,source=/uv,target=/usr/local/bin/uv \
    UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1 UV_COMPILE_BYTECODE=1 \
    uv sync --frozen --no-editable --extra web

COPY --from=frontend /build/frontend/dist ./frontend/dist
RUN mkdir -p /app/data && chown -R app:app /app/data

USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT', '8000'), timeout=4)" || exit 1

CMD ["research-team-web"]
