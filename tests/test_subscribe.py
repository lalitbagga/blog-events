import importlib.util
import json
import os
import sys

import pytest

from shared.tokens import make_token

FUNCTIONS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "functions"))
SUBSCRIBE_DIR = os.path.join(FUNCTIONS, "subscribe")
sys.path.insert(0, SUBSCRIBE_DIR)  # the Lambda zip has emails.py next to handler.py

spec = importlib.util.spec_from_file_location(
    "subscribe_handler", os.path.join(SUBSCRIBE_DIR, "handler.py")
)
sub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sub)

SECRET = "test-secret"
NOW = 1_800_000_000


class FakeTable:
    def __init__(self):
        self.items = {}

    def get_item(self, Key, ConsistentRead=False):
        item = self.items.get(Key["email"])
        return {"Item": dict(item)} if item else {}

    def put_item(self, Item):
        self.items[Item["email"]] = dict(Item)


class FakeSes:
    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail

    def send_email(self, **kwargs):
        if self.fail:
            raise RuntimeError("secret ses detail")
        self.sent.append(kwargs)


@pytest.fixture
def env(monkeypatch):
    table, ses = FakeTable(), FakeSes()
    clock = {"now": NOW}
    monkeypatch.setattr(sub, "get_table", lambda: table)
    monkeypatch.setattr(sub, "get_ses", lambda: ses)
    monkeypatch.setattr(sub, "get_secret", lambda: SECRET)
    monkeypatch.setattr(sub, "_now", lambda: clock["now"])
    monkeypatch.setattr(sub, "FROM_ADDRESS", "Lalit <blog@lalitbagga.com>")
    monkeypatch.setattr(sub, "SITE_URL", "https://blog.lalitbagga.com")
    return table, ses, clock


def call(route, payload):
    body = payload if isinstance(payload, str) else json.dumps(payload)
    return sub.handler({"routeKey": route, "body": body}, None)


def signup(email):
    return call("POST /subscribers", {"email": email})


def confirm_token(email, ttl=3600):
    return make_token(SECRET, "confirm", email, ttl, lambda: NOW)


def unsub_token(email):
    return make_token(SECRET, "unsubscribe", email, None)


def test_signup_sends_confirm_email_and_stores_pending(env):
    table, ses, _ = env
    r = signup("  Reader@Example.COM ")
    assert r["statusCode"] == 202
    assert len(ses.sent) == 1
    mail = ses.sent[0]
    assert mail["Destination"]["ToAddresses"] == ["reader@example.com"]
    assert "https://blog.lalitbagga.com/subscribe/confirm?token=" in mail["Content"]["Simple"]["Body"]["Text"]["Data"]
    row = table.items["reader@example.com"]
    assert row["status"] == "pending"
    assert row["expires_at"] == NOW + sub.PENDING_TTL_SECONDS


def test_signup_link_in_email_is_a_working_confirm_token(env):
    table, ses, _ = env
    signup("a@b.co")
    text = ses.sent[0]["Content"]["Simple"]["Body"]["Text"]["Data"]
    token = text.split("token=")[1].split()[0]
    assert call("POST /subscribers/confirm", {"token": token})["statusCode"] == 200
    assert table.items["a@b.co"]["status"] == "confirmed"


@pytest.mark.parametrize("email", ["", "nope", "a@b", "a b@c.de", None, 5, "x" * 260 + "@a.co"])
def test_bad_email_gets_400_and_sends_nothing(env, email):
    table, ses, _ = env
    assert signup(email)["statusCode"] == 400
    assert ses.sent == [] and table.items == {}


def test_already_confirmed_gets_same_202_but_no_email(env):
    table, ses, _ = env
    table.items["a@b.co"] = {"email": "a@b.co", "status": "confirmed"}
    assert signup("a@b.co")["statusCode"] == 202
    assert ses.sent == []
    assert table.items["a@b.co"]["status"] == "confirmed"


def test_pending_is_not_emailed_again_within_ten_minutes(env):
    _, ses, clock = env
    signup("a@b.co")
    clock["now"] += 599
    signup("a@b.co")
    assert len(ses.sent) == 1
    clock["now"] += 2
    signup("a@b.co")
    assert len(ses.sent) == 2


def test_unsubscribed_person_can_sign_up_again(env):
    table, ses, _ = env
    table.items["a@b.co"] = {"email": "a@b.co", "status": "unsubscribed", "created_at": 5}
    signup("a@b.co")
    assert len(ses.sent) == 1
    assert table.items["a@b.co"]["status"] == "pending"
    assert table.items["a@b.co"]["created_at"] == 5


def test_ses_failure_returns_502_without_leaking_and_allows_retry(env, caplog, monkeypatch):
    table, _, _ = env
    monkeypatch.setattr(sub, "get_ses", lambda: FakeSes(fail=True))
    r = signup("a@b.co")
    assert r["statusCode"] == 502
    assert "secret" not in r["body"] and "secret" not in caplog.text
    assert "a@b.co" not in caplog.text
    assert table.items == {}  # nothing recorded, so the retry is not blocked


def test_confirm_marks_confirmed_and_clears_ttl(env):
    table, _, _ = env
    table.items["a@b.co"] = {"email": "a@b.co", "status": "pending", "expires_at": 99, "created_at": 7}
    assert call("POST /subscribers/confirm", {"token": confirm_token("a@b.co")})["statusCode"] == 200
    row = table.items["a@b.co"]
    assert row["status"] == "confirmed" and "expires_at" not in row
    assert row["created_at"] == 7


def test_confirm_twice_keeps_first_confirmed_time(env):
    table, _, clock = env
    token = confirm_token("a@b.co")
    call("POST /subscribers/confirm", {"token": token})
    clock["now"] += 100
    call("POST /subscribers/confirm", {"token": token})
    assert table.items["a@b.co"]["confirmed_at"] == NOW


def test_expired_confirm_token_says_expired(env):
    _, _, clock = env
    token = confirm_token("a@b.co", ttl=60)
    clock["now"] += 61
    r = call("POST /subscribers/confirm", {"token": token})
    assert r["statusCode"] == 400 and json.loads(r["body"]) == {"error": "expired_token"}


def test_confirm_refuses_forged_and_wrong_purpose_tokens(env):
    table, _, _ = env
    for token in ["garbage", unsub_token("a@b.co"), make_token("other", "confirm", "a@b.co", 60, lambda: NOW)]:
        r = call("POST /subscribers/confirm", {"token": token})
        assert r["statusCode"] == 400 and json.loads(r["body"]) == {"error": "invalid_token"}
    assert table.items == {}


def test_old_confirm_link_cannot_resubscribe_someone_who_opted_out(env):
    table, _, _ = env
    table.items["a@b.co"] = {"email": "a@b.co", "status": "unsubscribed"}
    assert call("POST /subscribers/confirm", {"token": confirm_token("a@b.co")})["statusCode"] == 400
    assert table.items["a@b.co"]["status"] == "unsubscribed"


def test_unsubscribe_keeps_the_row_as_an_opt_out(env):
    table, _, _ = env
    table.items["a@b.co"] = {"email": "a@b.co", "status": "confirmed", "created_at": 3}
    assert call("POST /subscribers/unsubscribe", {"token": unsub_token("a@b.co")})["statusCode"] == 200
    row = table.items["a@b.co"]
    assert row["status"] == "unsubscribed" and row["created_at"] == 3


def test_unsubscribe_token_works_much_later(env):
    table, _, clock = env
    token = unsub_token("a@b.co")
    clock["now"] += 5 * 365 * 24 * 3600
    assert call("POST /subscribers/unsubscribe", {"token": token})["statusCode"] == 200


def test_confirm_token_cannot_unsubscribe(env):
    assert call("POST /subscribers/unsubscribe", {"token": confirm_token("a@b.co")})["statusCode"] == 400


def test_unknown_route_404_and_bad_bodies_400(env):
    assert sub.handler({"routeKey": "GET /subscribers"}, None)["statusCode"] == 404
    assert call("POST /subscribers", "not json")["statusCode"] == 400
    assert call("POST /subscribers", "[1]")["statusCode"] == 400
    assert call("POST /subscribers", "x" * (sub.MAX_BODY_BYTES + 1))["statusCode"] == 400
    assert sub.handler({"routeKey": "POST /subscribers"}, None)["statusCode"] == 400


def test_confirm_email_html_escapes_the_link():
    from emails import confirm_email

    _, _, html = confirm_email('https://x/y?a="><script>', "https://x")
    assert "<script>" not in html
