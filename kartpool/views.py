from django.db import DatabaseError, connection
from django.db.migrations.executor import MigrationExecutor
from django.http import JsonResponse
from django.views.decorators.cache import never_cache

_migrations_done = False


def migrations_pending():
    """True while `migrate` (run by entrypoint.sh) has not finished yet.
    Once everything is applied the answer is cached for the process lifetime."""
    global _migrations_done
    if _migrations_done:
        return False
    executor = MigrationExecutor(connection)
    pending = bool(executor.migration_plan(executor.loader.graph.leaf_nodes()))
    _migrations_done = not pending
    return pending


@never_cache
def healthz(request):
    """Liveness: the web process is up. Never touches the database, so Koyeb's
    health check does not restart the app just because the database is asleep."""
    return JsonResponse({'app': 'up'})


@never_cache
def readyz(request):
    """Readiness: the app *and* the database answer, and migrations are applied.
    Polled by the waking page before it reloads."""
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        if migrations_pending():
            return JsonResponse({'app': 'up', 'db': 'up', 'migrations': 'pending'}, status=503)
    except DatabaseError:
        connection.close()
        return JsonResponse({'app': 'up', 'db': 'down'}, status=503)
    return JsonResponse({'app': 'up', 'db': 'up'})
