FROM --platform=$BUILDPLATFORM node:22-alpine@sha256:1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a AS frontend
WORKDIR /build
COPY web/package.json web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY web/index.html web/vite.config.ts web/tsconfig*.json ./
COPY web/src/ ./src/
RUN npm run build

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS runtime
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src:/app \
    OGE_JIANGXIA_LIVE_ENABLED=0 OGE_LOCAL_MODEL_PIPELINE_DISABLED=1 OGE_AUTH_CACHE_DIR=/var/lib/oge-auth
WORKDIR /app

# Rasterio's manylinux wheel still links to libexpat on the slim image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*
COPY deployment/review/requirements.lock /tmp/requirements.lock
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --timeout 60 --retries 5 --no-cache-dir --only-binary=:all: --require-hashes -r /tmp/requirements.lock \
    && rm /tmp/requirements.lock \
    && groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --no-create-home --home-dir /nonexistent app

COPY src/ ./src/
COPY alembic.ini ./
COPY migrations/ ./migrations/
COPY data/reference/agronomy/ ./data/reference/agronomy/
COPY data/boundaries/yuelai/v1/ ./data/boundaries/yuelai/v1/
COPY data/catalog/yuelai_boundary_registry.json ./data/catalog/
COPY data/catalog/yuelai_spatial_workspace_manifest.json ./data/catalog/
COPY data/derived/spatial-workspace/yuelai-v1/ ./data/derived/spatial-workspace/yuelai-v1/
COPY tools/seed_yuelai_reference_area.py ./tools/
COPY deployment/review/*.py deployment/review/entrypoint.sh deployment/review/*-verified-snapshots.json ./deployment/review/
RUN sed -i 's/\r$//' /app/deployment/review/entrypoint.sh
RUN mkdir -p /var/lib/oge-auth && chown 10001:10001 /var/lib/oge-auth && chmod 700 /var/lib/oge-auth
RUN chown -R 10001:10001 /app/data/derived/spatial-workspace/yuelai-v1
COPY --from=frontend /build/dist ./static/
USER 10001:10001
RUN python -c "import deployment.review.web"
ARG OGE_SOURCE_REVISION=unknown
ARG OGE_APP_VERSION=0.2.0-workspace
LABEL org.opencontainers.image.source="https://github.com/Jin3133/OGE-RICE" \
      org.opencontainers.image.revision=$OGE_SOURCE_REVISION \
      org.opencontainers.image.version=$OGE_APP_VERSION
EXPOSE 80
HEALTHCHECK --interval=15s --timeout=4s --start-period=20s --retries=5 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1/readyz', timeout=2).close()"]
ENTRYPOINT ["sh", "/app/deployment/review/entrypoint.sh"]
CMD ["uvicorn","deployment.review.web:app","--host","0.0.0.0","--port","80","--workers","1"]
