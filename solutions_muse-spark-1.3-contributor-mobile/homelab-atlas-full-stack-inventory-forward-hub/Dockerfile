# syntax=docker/dockerfile:1

# ---- SPA build -------------------------------------------------------------
FROM node:24-slim AS web
WORKDIR /build
COPY src/web/package.json src/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY src/web/ ./
RUN npm run build

# ---- Python runtime --------------------------------------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HUB_LIBRARY_ROOT=/data \
    HUB_HOST=0.0.0.0 \
    HUB_ALLOW_CONTAINER_BIND=1 \
    HUB_PORT=8742 \
    HUB_WEB_DIST=/app/src/web/dist

WORKDIR /app
COPY pyproject.toml ./
COPY src/homelab_atlas ./src/homelab_atlas
RUN pip install --no-cache-dir .

COPY --from=web /build/dist ./src/web/dist

RUN useradd --system --uid 10001 --home-dir /data --shell /usr/sbin/nologin atlas \
    && mkdir -p /data \
    && chown -R atlas:atlas /data /app

USER atlas
EXPOSE 8742

HEALTHCHECK --interval=20s --timeout=5s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8742/api/v1/health', timeout=3).read()"

# migrate + seed-if-empty + serve, as required by the container contract.
CMD ["sh", "-lc", "homelab-atlas migrate && homelab-atlas seed && homelab-atlas serve"]
