# syntax=docker/dockerfile:1

FROM node:24-bookworm-slim AS web
WORKDIR /app/src/web
COPY src/web/package.json src/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY src/web/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HUB_LIBRARY_ROOT=/data \
    HUB_HOST=0.0.0.0 \
    HUB_PORT=8742 \
    HUB_ALLOW_NON_LOOPBACK=1 \
    HUB_WEB_DIST=/app/src/web/dist \
    HUB_VPS_HOST=vps.local \
    HUB_SSH_USER=pedro

WORKDIR /app
COPY pyproject.toml ./
COPY src/homelab_atlas ./src/homelab_atlas
COPY --from=web /app/src/web/dist ./src/web/dist
RUN pip install --no-cache-dir .

RUN useradd --create-home --uid 10001 atlas \
    && mkdir -p /data \
    && chown -R atlas:atlas /data /app
USER atlas

EXPOSE 8742
HEALTHCHECK --interval=15s --timeout=4s --start-period=15s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8742/api/v1/health', timeout=3)" || exit 1

CMD ["sh", "-c", "homelab-atlas --library-root /data migrate && homelab-atlas --library-root /data seed && homelab-atlas --library-root /data serve"]
