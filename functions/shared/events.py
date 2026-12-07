"""Parse and validate a blog event (contract in blog-events-plan.md section 7).

Consumers ignore unknown fields, so only the fields we actually use are checked.
"""
import json


class MalformedEvent(Exception):
    """The message is not a valid blog event. Retrying will not fix it."""


def _require_text(obj, field):
    value = obj.get(field)
    if not isinstance(value, str) or not value.strip():
        raise MalformedEvent("missing or empty field: %s" % field)
    return value


def parse_event(body):
    try:
        event = json.loads(body)
    except (TypeError, ValueError) as exc:
        raise MalformedEvent("body is not valid JSON") from exc

    if not isinstance(event, dict):
        raise MalformedEvent("body is not a JSON object")

    _require_text(event, "event_id")
    _require_text(event, "type")

    post = event.get("post")
    if not isinstance(post, dict):
        raise MalformedEvent("missing field: post")
    for field in ("slug", "title", "url"):
        _require_text(post, field)

    return event
