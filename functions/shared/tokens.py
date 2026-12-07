"""Stateless signed tokens for subscribe links (plan decision D5).

A token is "<email>.<expiry>.<signature>" (email base64url-encoded). The
signature is an HMAC of purpose + email + expiry with a secret only the Lambda
knows, so:
  - nobody can forge a link for someone else's address,
  - a confirm link can't be used to unsubscribe (the purpose is signed in),
  - nothing is stored per token. expiry 0 means "never expires".
"""
import base64
import hashlib
import hmac
import time


class InvalidToken(Exception):
    """Malformed, forged, or for a different purpose."""


class ExpiredToken(InvalidToken):
    """Correctly signed, but past its expiry."""


def _b64(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(secret, purpose, email_part, expiry):
    message = ("%s|%s|%d" % (purpose, email_part, expiry)).encode("utf-8")
    return _b64(hmac.new(secret.encode("utf-8"), message, hashlib.sha256).digest())


def make_token(secret, purpose, email, ttl_seconds=None, now=time.time):
    expiry = 0 if ttl_seconds is None else int(now()) + ttl_seconds
    email_part = _b64(email.encode("utf-8"))
    return "%s.%d.%s" % (email_part, expiry, _sign(secret, purpose, email_part, expiry))


def read_token(secret, purpose, token, now=time.time):
    """Return the email the token was made for, or raise InvalidToken / ExpiredToken."""
    try:
        email_part, expiry_text, signature = token.split(".")
        expiry = int(expiry_text)
    except (AttributeError, ValueError):
        raise InvalidToken("malformed token")

    expected = _sign(secret, purpose, email_part, expiry)
    if not hmac.compare_digest(expected, signature):
        raise InvalidToken("bad signature")
    if expiry and int(now()) > expiry:
        raise ExpiredToken("token expired")
    try:
        return _unb64(email_part).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        raise InvalidToken("malformed token")
