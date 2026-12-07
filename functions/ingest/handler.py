"""ingest: the front door. API Gateway -> validate -> publish one event to SNS.

The blog sends {"type": "post.published", "post": {...}}. This function adds
the envelope (event_id, schema_version, occurred_at), checks it with the same
parser the consumers use, and publishes it with a `type` message attribute.
Answers: 202 accepted, 400 invalid request, 502 SNS publish failed.
"""
import base64
import json
import logging
import os
from datetime import datetime, timezone

from shared.events import MalformedEvent, parse_event

TOPIC_ARN = os.environ.get("TOPIC_ARN", "")
BLOG_ORIGIN = os.environ.get("BLOG_ORIGIN", "https://blog.lalitbagga.com")
ALLOWED_TYPES = ("post.published",)
MAX_BODY_BYTES = 16 * 1024
# Only these post fields are forwarded; anything else the caller sends is dropped.
OPTIONAL_POST_FIELDS = ("summary", "tags", "content_url")

logger = logging.getLogger()
logger.setLevel(logging.INFO)

_sns = None


def get_sns():
    global _sns
    if _sns is None:
        import boto3

        _sns = boto3.client("sns")
    return _sns


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _response(status, payload):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload),
    }


def _read_body(request):
    body = request.get("body") or ""
    if request.get("isBase64Encoded"):
        try:
            body = base64.b64decode(body).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as exc:
            raise MalformedEvent("body is not valid base64 text") from exc
    if len(body.encode("utf-8")) > MAX_BODY_BYTES:
        raise MalformedEvent("body too large")
    return body


def build_event(body):
    """Turn the caller's JSON into the full event (contract: plan section 7)."""
    try:
        data = json.loads(body)
    except (TypeError, ValueError) as exc:
        raise MalformedEvent("body is not valid JSON") from exc
    if not isinstance(data, dict):
        raise MalformedEvent("body is not a JSON object")

    event_type = data.get("type")
    if event_type not in ALLOWED_TYPES:
        raise MalformedEvent("unsupported type")

    post = data.get("post")
    if not isinstance(post, dict):
        raise MalformedEvent("missing field: post")

    slug = post.get("slug")
    revision = post.get("revision", 1)
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise MalformedEvent("revision must be a positive integer")

    event_post = {
        "slug": slug,
        "revision": revision,
        "title": post.get("title"),
        "url": post.get("url"),
    }
    for field in OPTIONAL_POST_FIELDS:
        if field in post:
            event_post[field] = post[field]

    event = {
        "event_id": "%s:%s:%d" % (event_type, slug, revision),
        "type": event_type,
        "schema_version": 1,
        "occurred_at": _now(),
        "post": event_post,
    }

    # Same validation the consumers apply, so a bad event never enters SNS.
    parse_event(json.dumps(event))

    # The push tap-link points at this URL: it must stay on the blog.
    if not event_post["url"].startswith(BLOG_ORIGIN + "/"):
        raise MalformedEvent("url must be on %s" % BLOG_ORIGIN)
    return event


def handler(request, context):
    try:
        event = build_event(_read_body(request))
    except MalformedEvent as exc:
        logger.info(json.dumps(dict(message="rejected", reason=str(exc))))
        return _response(400, {"error": str(exc)})

    try:
        get_sns().publish(
            TopicArn=TOPIC_ARN,
            Message=json.dumps(event),
            MessageAttributes={
                "type": {"DataType": "String", "StringValue": event["type"]}
            },
        )
    except Exception as exc:
        # Type only: never log the request or AWS error text.
        logger.error(json.dumps(dict(message="publish failed", error=type(exc).__name__)))
        return _response(502, {"error": "publish failed"})

    logger.info(json.dumps(dict(message="published", event_id=event["event_id"])))
    return _response(202, {"event_id": event["event_id"]})
