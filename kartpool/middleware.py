import logging

from django.db import InterfaceError, OperationalError, ProgrammingError
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)

RETRY_AFTER_SECONDS = 5

# Postgres error codes for a table/column that does not exist yet. Right after
# a deploy, until `migrate` finishes, new code can hit these: show the waiting
# page instead of a 500.
SCHEMA_NOT_READY_CODES = {'42P01', '42703'}


def is_schema_not_ready(exception):
    if not isinstance(exception, ProgrammingError):
        return False
    return getattr(exception.__cause__, 'pgcode', None) in SCHEMA_NOT_READY_CODES


def wants_json(request):
    return (
        request.path.startswith('/api/')
        or 'application/json' in request.headers.get('Accept', '')
    )


class DatabaseWakeupMiddleware:
    """Turn "database unreachable" errors into a friendly 503 that auto-retries.

    Koyeb's free Postgres scales to zero when idle and takes a while to come
    back. Without this, the first visitors after a quiet period get a bare
    500 error. With it they get a page that waits and reloads itself as soon
    as the database answers again (see templates/waking.html and /readyz/).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if not (isinstance(exception, (OperationalError, InterfaceError))
                or is_schema_not_ready(exception)):
            return None

        logger.warning('Database unavailable, serving wake-up page: %s', exception)

        if wants_json(request):
            response = JsonResponse(
                {'status': 'waking', 'detail': 'The database is starting up, please retry shortly.'},
                status=503,
            )
        else:
            # Rendered without the request on purpose: context processors such
            # as auth would try to reach the database again.
            response = HttpResponse(render_to_string('waking.html'), status=503)

        response['Retry-After'] = str(RETRY_AFTER_SECONDS)
        response['Cache-Control'] = 'no-store'
        return response
