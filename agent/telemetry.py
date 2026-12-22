"""Metadata-only tracing. Never serialize prompts, arguments or result bodies."""
import json
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter
from uuid import uuid4

from utils.logger_handler import logger

request_id = ContextVar("request_id", default=None)


@contextmanager
def trace():
    token = request_id.set(uuid4().hex)
    try:
        yield
    finally:
        request_id.reset(token)


@contextmanager
def timed(event, name):
    fields = {"request_id": request_id.get() or uuid4().hex, "event": event, "name": name}
    start = perf_counter()
    try:
        yield fields
    except Exception as exc:
        fields["error"] = type(exc).__name__
        raise
    finally:
        fields["duration_ms"] = round(1000 * (perf_counter() - start), 2)
        logger.info("%s", json.dumps(fields))


def record_usage(fields, message):
    usage = getattr(message, "usage_metadata", None)
    if not usage:
        usage = getattr(message, "response_metadata", {}).get("token_usage") or {}
    for key, alias in (("input_tokens", "prompt_tokens"), ("output_tokens", "completion_tokens"),
                       ("total_tokens", "total_tokens")):
        value = usage.get(key, usage.get(alias))
        if isinstance(value, int):
            fields[key] = value


def invoke_model(model, messages, name):
    with timed("llm", name) as fields:
        message = model.invoke(messages)
        record_usage(fields, message)
        return message
