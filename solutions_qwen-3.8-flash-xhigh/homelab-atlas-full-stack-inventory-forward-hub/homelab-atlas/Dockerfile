# syntax=docker/dockerfile:1

FROM node:24-alpine AS web
WORKDIR /build/web
COPY src/web/package.json ./
RUN npm install --no-audit --no-fund
COPY src/web/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HUB_LIBRARY_ROOT=/data
WORKDIR /app
COPY pyproject.toml ./
COPY src/homelab_atlas ./src/homelab_atlas
RUN pip install --no-cache-dir .
COPY --from=web /build/web/dist ./src/web/dist
RUN groupadd --gid 10001 atlas \
    && useradd --uid 10001 --gid atlas --create-home atlas \
    && mkdir -p /data \
    && chown -R atlas:atlas /data /app
USER atlas
EXPOSE 8742
HEALTHCHECK --interval=15s --timeout=4s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8742/api/v1/health', timeout=3)"
CMD ["sh", "-c", "homelab-atlas migrate --library-root /data && homelab-atlas seed --library-root /data && homelab-atlas serve --library-root /data --web-dist /app/src/web/dist"]
