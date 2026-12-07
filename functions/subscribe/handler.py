"""subscribe: the mailing-list door. API Gateway -> this Lambda -> DynamoDB + SES.

Called only by the blog server (SigV4-signed, no public write endpoint):
  POST /subscribers              {"email": "..."}   -> 202, sends a confirm email
  POST /subscribers/confirm      {"token": "..."}   -> 200 confirmed
  POST /subscribers/unsubscribe  {"token": "..."}   -> 200 unsubscribed
Errors: 400 invalid input or token, 502 SES/DynamoDB failed.

Privacy rule: /subscribers always answers the same 202, whether the address is
new, pending or already subscribed, so nobody can probe who is on the list.
"""
import base64
import json
import logging
import os
import re
import time

from emails import confirm_email
from shared.tokens import ExpiredToken, InvalidToken, make_token, read_token

TABLE_NAME = os.environ.get("TABLE_NAME", "")
SECRET_PARAM = os.environ.get("SECRET_PARAM", "")
FROM_ADDRESS = os.environ.get("FROM_ADDRESS", "")
SITE_URL = os.environ.get("SITE_URL", "https://blog.lalitbagga.com").rstrip("/")

MAX_BODY_BYTES = 4 * 1024
CONFIRM_TTL_SECONDS = 48 * 3600
PENDING_TTL_SECONDS = 7 * 24 * 3600  # unconfirmed signups delete themselves
RESEND_AFTER_SECONDS = 10 * 60  # at most one confirm email per address per 10 min
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

logger = logging.getLogger()
logger.setLevel(logging.INFO)

_table = None
_ses = None
_secret = None


def get_table():
    global _table
    if _table is None:
        import boto3

        _table = boto3.resource("dynamodb").Table(TABLE_NAME)
    return _table


def get_ses():
    global _ses
    if _ses is None:
        import boto3

        _ses = boto3.client("sesv2")
    return _ses


def get_secret():
    global _secret
    if _secret is None:
        import boto3

        response = boto3.client("ssm").get_parameter(Name=SECRET_PARAM, WithDecryption=True)
        _secret = response["Parameter"]["Value"]
    return _secret


def _now():
    return time.time()


class BadRequest(Exception):
    pass


def _response(status, payload):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload),
    }


def _read_json(request):
    body = request.get("body") or ""
    if request.get("isBase64Encoded"):
        try:
            body = base64.b64decode(body).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as exc:
            raise BadRequest("invalid_body") from exc
    if len(body.encode("utf-8")) > MAX_BODY_BYTES:
        raise BadRequest("invalid_body")
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise BadRequest("invalid_body") from exc
    if not isinstance(data, dict):
        raise BadRequest("invalid_body")
    return data


def _clean_email(value):
    if not isinstance(value, str):
        raise BadRequest("invalid_email")
    email = value.strip().lower()
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise BadRequest("invalid_email")
    return email


def _token_error(exc):
    return BadRequest("expired_token" if isinstance(exc, ExpiredToken) else "invalid_token")


def request_subscription(data):
    email = _clean_email(data.get("email"))
    now = int(_now())
    table = get_table()

    item = table.get_item(Key={"email": email}, ConsistentRead=True).get("Item")
    if item and item.get("status") == "confirmed":
        return  # already subscribed: say nothing, send nothing
    if (
        item
        and item.get("status") == "pending"
        and now - int(item.get("last_sent_at", 0)) < RESEND_AFTER_SECONDS
    ):
        return  # a confirm email went out a moment ago

    token = make_token(get_secret(), "confirm", email, CONFIRM_TTL_SECONDS, _now)
    url = "%s/subscribe/confirm?token=%s" % (SITE_URL, token)
    subject, text, html = confirm_email(url, SITE_URL)

    # Send first, record second: a failed send leaves no "already emailed" mark
    # that would block the reader's retry.
    get_ses().send_email(
        FromEmailAddress=FROM_ADDRESS,
        Destination={"ToAddresses": [email]},
        Content={
            "Simple": {
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {
                    "Text": {"Data": text, "Charset": "UTF-8"},
                    "Html": {"Data": html, "Charset": "UTF-8"},
                },
            }
        },
    )
    table.put_item(
        Item={
            "email": email,
            "status": "pending",
            "created_at": int(item["created_at"]) if item and "created_at" in item else now,
            "last_sent_at": now,
            "expires_at": now + PENDING_TTL_SECONDS,
        }
    )


def confirm(data):
    token = data.get("token")
    try:
        email = read_token(get_secret(), "confirm", token, _now)
    except InvalidToken as exc:
        raise _token_error(exc)

    table = get_table()
    item = table.get_item(Key={"email": email}, ConsistentRead=True).get("Item")
    if item and item.get("status") == "unsubscribed":
        # They opted out after asking. Only a fresh signup can bring them back.
        raise BadRequest("invalid_token")
    now = int(_now())
    table.put_item(
        Item={
            "email": email,
            "status": "confirmed",
            "created_at": int(item["created_at"]) if item and "created_at" in item else now,
            "confirmed_at": int(item["confirmed_at"]) if item and "confirmed_at" in item else now,
            # no expires_at: confirmed rows stay
        }
    )


def unsubscribe(data):
    token = data.get("token")
    try:
        email = read_token(get_secret(), "unsubscribe", token, _now)
    except InvalidToken as exc:
        raise _token_error(exc)

    table = get_table()
    item = table.get_item(Key={"email": email}, ConsistentRead=True).get("Item") or {}
    now = int(_now())
    # Keep the row (never lose the opt-out), only change its status.
    table.put_item(
        Item={
            "email": email,
            "status": "unsubscribed",
            "created_at": int(item.get("created_at", now)),
            "unsubscribed_at": now,
        }
    )


ROUTES = {
    "POST /subscribers": (request_subscription, 202, {"status": "ok"}),
    "POST /subscribers/confirm": (confirm, 200, {"status": "confirmed"}),
    "POST /subscribers/unsubscribe": (unsubscribe, 200, {"status": "unsubscribed"}),
}


def handler(request, context):
    route = ROUTES.get(request.get("routeKey", ""))
    if route is None:
        return _response(404, {"error": "not_found"})
    action, status, payload = route

    try:
        action(_read_json(request))
    except BadRequest as exc:
        logger.info(json.dumps(dict(message="rejected", reason=str(exc))))
        return _response(400, {"error": str(exc)})
    except Exception as exc:
        # Type only: never log emails, tokens or AWS error text.
        logger.error(json.dumps(dict(message="failed", error=type(exc).__name__)))
        return _response(502, {"error": "try_again"})

    logger.info(json.dumps(dict(message="ok", route=request.get("routeKey"))))
    return _response(status, payload)
