"""notify consumer: SQS -> ntfy.sh push notification.

Reads a batch of SQS records (raw SNS delivery, so body = the event JSON),
skips events already handled, sends one push per new event, and returns only
the failed message ids so SQS retries just those (partial batch response).
"""
import json
import logging
import os
import urllib.request

from shared.events import parse_event
from shared.idempotency import IdempotencyStore

CONSUMER = "notify"
NTFY_URL = os.environ.get("NTFY_URL", "https://ntfy.sh")
TOPIC_PARAM = os.environ.get("NTFY_TOPIC_PARAM", "/blog-events/ntfy-topic")
TOKEN_PARAM = os.environ.get("NTFY_TOKEN_PARAM", "/blog-events/ntfy-token")
TABLE_NAME = os.environ.get("TABLE_NAME", "blog-events-processed")

logger = logging.getLogger()
logger.setLevel(logging.INFO)

_param_cache = {}
_store = None


def _log(message, **fields):
    logger.info(json.dumps(dict(message=message, consumer=CONSUMER, **fields)))


def get_param(name, required=True):
    """Read a SecureString from SSM once per warm container."""
    if name in _param_cache:
        return _param_cache[name]

    import boto3

    ssm = boto3.client("ssm")
    try:
        value = ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]
    except ssm.exceptions.ParameterNotFound:
        if required:
            raise
        value = None
    _param_cache[name] = value
    return value


def get_store():
    global _store
    if _store is None:
        import boto3

        _store = IdempotencyStore(boto3.resource("dynamodb").Table(TABLE_NAME))
    return _store


def send_push(event):
    """POST the notification as JSON (keeps non-ASCII titles intact)."""
    post = event["post"]
    payload = {
        "topic": get_param(TOPIC_PARAM),
        "title": "Published: %s" % post["title"],
        "message": post.get("summary") or post["url"],
        "click": post["url"],
        "tags": ["newspaper"],
    }
    headers = {"Content-Type": "application/json"}
    token = get_param(TOKEN_PARAM, required=False)
    if token:
        headers["Authorization"] = "Bearer %s" % token

    request = urllib.request.Request(
        NTFY_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    # urlopen raises HTTPError on non-2xx, which makes the message retry.
    with urllib.request.urlopen(request, timeout=5) as response:
        response.read()


def process(record, store):
    event = parse_event(record["body"])
    event_id = event["event_id"]

    if not store.start(CONSUMER, event_id):
        _log("skipped duplicate", event_id=event_id)
        return

    try:
        send_push(event)
    except Exception:
        store.release(CONSUMER, event_id)  # let the retry start immediately
        raise

    store.complete(CONSUMER, event_id)
    _log("push sent", event_id=event_id)


def handler(event, context):
    store = get_store()
    failures = []
    for record in event["Records"]:
        try:
            process(record, store)
        except Exception as exc:
            # Log the type only: messages and tokens must not leak into logs.
            logger.error(
                json.dumps(
                    dict(
                        message="record failed",
                        consumer=CONSUMER,
                        message_id=record.get("messageId"),
                        error=type(exc).__name__,
                    )
                )
            )
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
