# One container: the FastAPI backend serves the built React frontend.
# Works on Hugging Face Spaces (Docker), Render, Railway, Fly.io or any VPS.

FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    UV_SYSTEM_PYTHON=1 \
    FRONTEND_DIST=/app/frontend/dist \
    DB_PATH=/app/data/proofline.db \
    PORT=7860
RUN pip install --no-cache-dir uv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv export --frozen --no-dev --no-hashes -o requirements.txt && uv pip install -r requirements.txt
COPY backend/ ./
COPY --from=web /web/dist /app/frontend/dist
RUN mkdir -p /app/data && useradd -m -u 1000 app && chown -R app /app
USER app
EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
