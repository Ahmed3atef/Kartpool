FROM python:3.12-slim-bookworm

# Runtime libraries required by GeoDjango (GDAL pulls in GEOS and PROJ).
RUN apt-get update && apt-get install -y --no-install-recommends \
    gdal-bin \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Install uv for dependency management
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

# Dependencies first, so code changes don't reinstall them
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .

# Collect static files at build time instead of on every (cold) start.
RUN SECRET_KEY=build-only-not-secret DEBUG=False python manage.py collectstatic --noinput

RUN chmod +x entrypoint.sh
EXPOSE 8000
# On every start/deploy: run migrations (waiting for the database), then gunicorn.
CMD ["./entrypoint.sh"]
