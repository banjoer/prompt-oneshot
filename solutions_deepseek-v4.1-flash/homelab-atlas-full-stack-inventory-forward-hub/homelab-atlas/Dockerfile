# syntax=docker/dockerfile:1

FROM node:24-alpine AS web
WORKDIR /build
COPY src/web/package.json src/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY src/web/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HUB_LIBRARY_ROOT=/data \
    HUB_HOST=0.0.0.0 \
    HUB_ALLOW_ANY_BIND=1 \
    HUB_PORT=8742 \
    HUB_WEB_DIST=/app/src/web/dist
WORKDIR /app
COPY pyproject.toml ./
COPY src/homelab_atlas ./src/homelab_atlas
RUN pip install --no-cache-dir . \
    && groupadd --system atlas \
    && useradd --system --gid atlas --home-dir /app --shell /usr/sbin/nologin atlas \
    && mkdir -p /data \
    && chown -R atlas:atlas /app /data
COPY --from=web /build/dist ./src/web/dist
USER atlas
EXPOSE 8742
HEALTHCHECK --interval=15s --timeout=3s --start-period=25s --retries=4 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8742/api/v1/health', timeout=2).read()" || exit 1
CMD ["sh", "-c", "homelab-atlas migrate && homelab-atlas seed && homelab-atlas serve"]
