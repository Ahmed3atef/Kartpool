#!/bin/sh
# Start the web server right away and run migrations in the background.
#
# Koyeb's free Postgres scales to zero and can take a while to wake up. If
# migrations ran first (and failed), the container would exit and crash-loop.
# Instead the app starts immediately and serves the "waking up" page until the
# database answers, while migrations retry until they succeed.
set -u

(
    attempt=1
    until python manage.py migrate --noinput; do
        if [ "$attempt" -ge 30 ]; then
            echo "migrate: giving up after $attempt attempts" >&2
            exit 1
        fi
        echo "migrate: database not ready (attempt $attempt), retrying in 5s" >&2
        attempt=$((attempt + 1))
        sleep 5
    done
) &

exec gunicorn kartpool.wsgi:application \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers "${WEB_CONCURRENCY:-2}" \
    --timeout 60 \
    --access-logfile -
