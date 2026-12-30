# Production image: one container that serves the API, the WebSocket and the
# built frontend from the same origin. docker-compose.yml uses the dev
# Dockerfiles in backend/ and frontend/ instead.
FROM node:20-alpine AS frontend
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev
COPY backend/app ./app
COPY backend/init_db.sql ./
COPY --from=frontend /frontend/dist ./static

RUN useradd --system app
USER app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PORT=8000
EXPOSE 8000

# The schema script is idempotent, so running it on every start is safe.
CMD ["sh", "-c", "python -m app.init_db && exec uvicorn app.main:app --host 0.0.0.0 --port $PORT --ws-max-size 65536"]
