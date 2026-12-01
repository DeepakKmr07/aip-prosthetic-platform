# Multi-stage production Dockerfile for AiP (React + Vite + Three.js + FastAPI + SciPy)
# Copyright (c) 2026 Deepak Kumar

FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AIP_DATA_DIR=/app/data

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r ./backend/requirements.txt

COPY backend/app ./backend/app
COPY backend/pytest.ini ./backend/pytest.ini
COPY ai_prosthetic_socket_architecture_explorer.html ./ai_prosthetic_socket_architecture_explorer.html
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

RUN mkdir -p /app/data
WORKDIR /app/backend

EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
