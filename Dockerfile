# Wirewise: one container serves the API and the built Maker Desk page.
#   docker build -t wirewise .
#   docker run -p 8000:8000 --env-file .env -v wirewise-data:/data wirewise
# Run ONE process with ONE worker: paused plans (spec questions, parts approval) live in this process's
# memory, so a second worker or a second instance would not find them on resume.

FROM node:22-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    # Parts the part finder learns are kept on the /data volume, so a redeploy does not lose them.
    WIREWISE_LEARNED_DIR=/data/learned \
    # Behind a hosting platform's proxy: take the visitor's address from X-Forwarded-For, so the rate
    # limit counts visitors, not the proxy. Set it to the proxy's address if the container is reachable
    # directly. Catalog edits never trust it (they need CATALOG_EDIT_TOKEN on a server).
    FORWARDED_ALLOW_IPS=* \
    PORT=8000
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ app/
COPY catalog/ catalog/
COPY static/ static/
COPY frontend/public/ frontend/public/
COPY --from=frontend /src/frontend/dist/ frontend/dist/
RUN useradd --create-home --uid 10001 wirewise && mkdir -p /data/learned && chown -R wirewise /data
USER wirewise
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/health', timeout=4)"
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"$PORT\" --workers 1 --proxy-headers"]
