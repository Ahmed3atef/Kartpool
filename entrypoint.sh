#!/bin/sh
# Container start (every Koyeb deploy):
#   1. Run database migrations, retrying while Koyeb's scaled-to-zero
#      Postgres wakes up (up to MIGRATE_WAIT seconds).
#   2. Start gunicorn.
# If the database is still unreachable after MIGRATE_WAIT, the web server
# starts anyway (it serves the "waking up" page) and migrations keep retrying
# in the background, so a sleeping database can never crash-loop the deploy.
set -u

MIGRATE_WAIT="${MIGRATE_WAIT:-90}"
RETRY_EVERY=5

run_migrations() {
    deadline=$(( $(date +%s) + $1 ))
    attempt=1
    until python manage.py migrate --noinput; do
        if [ "$(date +%s)" -ge "$deadline" ]; then
            echo "migrate: database still not ready after attempt $attempt" >&2
            return 1
        fi
        echo "migrate: database not ready (attempt $attempt), retrying in ${RETRY_EVERY}s" >&2
        attempt=$((attempt + 1))
        sleep "$RETRY_EVERY"
    done
    echo "migrate: done"
}

if ! run_migrations "$MIGRATE_WAIT"; then
    echo "migrate: starting the web server anyway; retrying migrations in the background" >&2
    ( run_migrations 1800 ) &
fi

exec gunicorn kartpool.wsgi:application \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers "${WEB_CONCURRENCY:-2}" \
    --timeout 60 \
    --access-logfile -
