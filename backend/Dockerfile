# syntax=docker/dockerfile:1
# KPR Agent99 AI - backend image (API, Celery worker and Celery beat share it).
#   docker build -t kpr-backend .              -> runtime image (default, last stage)
#   docker build --target test -t kpr-test .   -> image that runs the pytest suite
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN useradd --create-home --uid 10001 app
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY scripts ./scripts
RUN sed -i 's/\r$//' scripts/*.sh && chmod +x scripts/*.sh

# ---- test: the full pytest suite (SQLite, mock provider, no network) ----
FROM base AS test
COPY requirements-dev.txt pytest.ini ./
RUN pip install -r requirements-dev.txt
COPY tests ./tests
RUN chown -R app:app /app
USER app
CMD ["python", "-m", "pytest"]

# ---- runtime ----
FROM base AS runtime
RUN chown -R app:app /app
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD python -c "import os,sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', '8000'), timeout=3).status == 200 else 1)"
CMD ["./scripts/start-api.sh"]
