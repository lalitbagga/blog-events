import base64
import importlib.util
import json
import os

import pytest

HERE = os.path.dirname(__file__)
PATH = os.path.abspath(os.path.join(HERE, "..", "functions", "ingest", "handler.py"))

# notify and ingest both have a handler.py, so load this one by file path.
spec = importlib.util.spec_from_file_location("ingest_handler", PATH)
ingest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ingest)

VALID = {
    "type": "post.published",
    "post": {
        "slug": "sns-sqs-fan-out",
        "title": "Building an SNS/SQS fan-out",
        "url": "https://blog.lalitbagga.com/posts/sns-sqs-fan-out",
        "summary": "One event, three consumers.",
        "tags": ["aws", "sqs"],
    },
}


class FakeSns:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def publish(self, **kwargs):
        if self.fail:
            raise RuntimeError("secret detail that must not be logged")
        self.calls.append(kwargs)


@pytest.fixture
def sns(monkeypatch):
    fake = FakeSns()
    monkeypatch.setattr(ingest, "get_sns", lambda: fake)
    monkeypatch.setattr(ingest, "TOPIC_ARN", "arn:aws:sns:ca-central-1:1:blog-events")
    monkeypatch.setattr(ingest, "_now", lambda: "2026-12-07T10:00:00Z")
    return fake


def request(payload, **extra):
    body = payload if isinstance(payload, str) else json.dumps(payload)
    return dict(body=body, **extra)


def test_valid_request_publishes_one_event_with_type_attribute(sns):
    response = ingest.handler(request(VALID), None)

    assert response["statusCode"] == 202
    assert json.loads(response["body"]) == {
        "event_id": "post.published:sns-sqs-fan-out:1"
    }
    assert len(sns.calls) == 1
    call = sns.calls[0]
    assert call["TopicArn"] == "arn:aws:sns:ca-central-1:1:blog-events"
    assert call["MessageAttributes"]["type"] == {
        "DataType": "String",
        "StringValue": "post.published",
    }
    event = json.loads(call["Message"])
    assert event["schema_version"] == 1
    assert event["occurred_at"] == "2026-12-07T10:00:00Z"
    assert event["post"]["revision"] == 1
    assert event["post"]["tags"] == ["aws", "sqs"]


def test_event_id_uses_the_revision(sns):
    payload = json.loads(json.dumps(VALID))
    payload["post"]["revision"] = 3

    response = ingest.handler(request(payload), None)

    assert json.loads(response["body"])["event_id"] == "post.published:sns-sqs-fan-out:3"


def test_base64_body_is_decoded(sns):
    encoded = base64.b64encode(json.dumps(VALID).encode()).decode()

    response = ingest.handler(dict(body=encoded, isBase64Encoded=True), None)

    assert response["statusCode"] == 202


def test_unknown_post_fields_are_not_forwarded(sns):
    payload = json.loads(json.dumps(VALID))
    payload["post"]["admin_notes"] = "do not leak"

    ingest.handler(request(payload), None)

    assert "admin_notes" not in json.loads(sns.calls[0]["Message"])["post"]


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        "[1, 2]",
        {"type": "post.deleted", "post": VALID["post"]},
        {"type": "post.published"},
        {"type": "post.published", "post": "a string"},
        {"type": "post.published", "post": dict(VALID["post"], title="")},
        {"type": "post.published", "post": dict(VALID["post"], slug=None)},
        {"type": "post.published", "post": dict(VALID["post"], revision=0)},
        {"type": "post.published", "post": dict(VALID["post"], revision="2")},
        {"type": "post.published", "post": dict(VALID["post"], revision=True)},
        {"type": "post.published", "post": dict(VALID["post"], url="https://evil.example/x")},
        {"type": "post.published", "post": dict(VALID["post"], url="https://blog.lalitbagga.com.evil.example/x")},
    ],
)
def test_invalid_requests_get_400_and_publish_nothing(sns, payload):
    response = ingest.handler(request(payload), None)

    assert response["statusCode"] == 400
    assert sns.calls == []


def test_oversized_body_is_rejected(sns):
    response = ingest.handler(request("x" * (ingest.MAX_BODY_BYTES + 1)), None)

    assert response["statusCode"] == 400
    assert sns.calls == []


def test_missing_body_is_rejected(sns):
    assert ingest.handler({}, None)["statusCode"] == 400


def test_sns_failure_returns_502_without_leaking_details(monkeypatch, caplog):
    monkeypatch.setattr(ingest, "get_sns", lambda: FakeSns(fail=True))

    response = ingest.handler(request(VALID), None)

    assert response["statusCode"] == 502
    assert "secret detail" not in response["body"]
    assert "secret detail" not in caplog.text
