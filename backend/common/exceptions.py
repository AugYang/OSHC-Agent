import logging

from django.http import JsonResponse
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)


def error(status, details=None):
    return {"error": {"status": status, "details": details}}


def handle_exception(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        logger.error("Unhandled API exception: %s", type(exc).__name__)
        return Response(error(500, "Internal server error"), status=500)
    response.data = error(response.status_code, response.data)
    return response


def not_found(request, exception):
    return JsonResponse(error(404, "Not found"), status=404)


def server_error(request):
    return JsonResponse(error(500, "Internal server error"), status=500)
