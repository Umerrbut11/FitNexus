# syntax=docker/dockerfile:1

FROM python:3.13-slim AS base

# Prevent Python from writing .pyc files and buffering stdout/stderr —
# both matter for clean container logs.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System dependencies needed to build psycopg and other C-extension
# packages. Kept minimal deliberately — this is not a kitchen-sink image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        libpq-dev \
        curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements/ requirements/

ARG REQUIREMENTS_FILE=requirements/dev.txt
RUN pip install -r ${REQUIREMENTS_FILE}

COPY . .

RUN mkdir -p /app/logs /app/staticfiles /app/media

RUN chmod +x docker/entrypoint.sh

EXPOSE 8000

ENTRYPOINT ["docker/entrypoint.sh"]

# Default command runs the dev server; docker-compose.yml overrides
# this per-service (web/worker/beat) as needed. Production deployments
# override this to `gunicorn config.wsgi:application --bind 0.0.0.0:8000`.
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
