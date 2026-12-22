"""Log only routing metadata, never request bodies, URLs or identity fields."""
import json
import logging
import time
from uuid import UUID, uuid4

logger = logging.getLogger("oshc.api")
CATEGORIES = {
    400: "validation", 401: "authentication", 403: "permission", 404: "not_found",
    405: "method", 409: "conflict", 429: "rate_limit", 503: "unavailable",
}


def observe_request(get_response):
    def middleware(request):
        started = time.perf_counter()
        try:
            request.request_id = UUID(request.headers.get("X-Request-ID", "")).hex
        except ValueError:
            request.request_id = uuid4().hex
        response = get_response(request)
        response["X-Request-ID"] = request.request_id
        code = response.status_code
        route = request.resolver_match.view_name if request.resolver_match else "unmatched"
        category = CATEGORIES.get(code, "server" if code >= 500 else "other" if code >= 400 else "ok")
        if code == 409 and route.startswith("appointment-"):
            category = "appointment_conflict"
        logger.info(json.dumps({
            "event": "api", "request_id": request.request_id, "route": route,
            "method": request.method, "status": code, "category": category,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }))
        return response

    return middleware
