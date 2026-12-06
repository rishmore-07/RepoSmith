# syntax=docker/dockerfile:1

FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM docker:27-cli AS docker-cli

FROM python:3.13-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HARBOR_TELEMETRY=0

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system --add safe.directory '*'

# Docker CLI binary only (no daemon, no privileged container); daemon access requires explicit opt-in override
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker

RUN groupadd --system reposmith && useradd --system --gid reposmith --create-home reposmith

WORKDIR /app
COPY pyproject.toml README.md ./
COPY reposmith/ ./reposmith/
COPY backend/ ./backend/
RUN pip install --no-cache-dir . pytest

COPY --from=frontend-builder /build/frontend/dist ./frontend/dist
# Bake clean verified benchmark export snapshot so Demo & Read-Only Inspection work even without host mounts
COPY outputs/export ./outputs/export
COPY outputs/reposmith-track1-benchmark.zip ./outputs/reposmith-track1-benchmark.zip

RUN mkdir -p /app/outputs/runs /app/outputs/cache /app/workspaces \
    && chown -R reposmith:reposmith /app

USER reposmith

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "15"]
