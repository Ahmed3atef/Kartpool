from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache


@never_cache
def healthz(request):
    """Liveness: the web process is up. Never touches the database, so Koyeb's
    health check does not restart the app just because the database is asleep."""
    return JsonResponse({'app': 'up'})


@never_cache
def readyz(request):
    """Readiness: the app *and* the database answer. Polled by the waking page."""
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
    except DatabaseError:
        connection.close()
        return JsonResponse({'app': 'up', 'db': 'down'}, status=503)
    return JsonResponse({'app': 'up', 'db': 'up'})
