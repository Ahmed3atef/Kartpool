import logging

from django.db import InterfaceError, OperationalError
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)

RETRY_AFTER_SECONDS = 5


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
        if not isinstance(exception, (OperationalError, InterfaceError)):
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
