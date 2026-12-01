FROM node:24-alpine AS web-build
WORKDIR /build
COPY web/package*.json ./
RUN npm ci
COPY web/index.html web/tsconfig*.json web/vite.config.ts ./
COPY web/src/ ./src/
RUN npm run build

FROM nginx:alpine AS web
COPY deployment/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=web-build /build/dist /usr/share/nginx/html

FROM python:3.12-slim AS api
WORKDIR /app
COPY README.md pyproject.toml alembic.ini ./
COPY src/ src/
COPY migrations/ migrations/
COPY configs/ configs/
COPY tools/ tools/
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -e .
RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*
COPY data/reference/agronomy/ data/reference/agronomy/
CMD ["uvicorn", "oge_main.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
