import json
import os

import pytest

import handler
from shared.idempotency import InProgress

SAMPLE = os.path.join(os.path.dirname(__file__), "..", "events", "sample.json")


def sample_body(**overrides):
    with open(SAMPLE) as f:
        event = json.load(f)
    event.update(overrides)
    return json.dumps(event)


def record(body, message_id="m1"):
    return {"messageId": message_id, "body": body}


class FakeStore:
    """In-memory stand-in for IdempotencyStore."""

    def __init__(self):
        self.done = set()
        self.in_progress = set()
        self.released = []

    def start(self, consumer, event_id):
        if event_id in self.done:
            return False
        if event_id in self.in_progress:
            raise InProgress(event_id)
        self.in_progress.add(event_id)
        return True

    def complete(self, consumer, event_id):
        self.in_progress.discard(event_id)
        self.done.add(event_id)

    def release(self, consumer, event_id):
        self.in_progress.discard(event_id)
        self.released.append(event_id)


@pytest.fixture
def store(monkeypatch):
    fake = FakeStore()
    monkeypatch.setattr(handler, "get_store", lambda: fake)
    return fake


@pytest.fixture
def pushes(monkeypatch):
    sent = []
    monkeypatch.setattr(handler, "send_push", lambda event: sent.append(event))
    return sent


def test_valid_event_sends_one_push(store, pushes):
    result = handler.handler({"Records": [record(sample_body())]}, None)

    assert result == {"batchItemFailures": []}
    assert len(pushes) == 1
    assert "post.published:sns-sqs-fan-out:1" in store.done


def test_duplicate_event_sends_only_one_push(store, pushes):
    body = sample_body()
    handler.handler({"Records": [record(body, "m1"), record(body, "m2")]}, None)

    assert len(pushes) == 1


def test_malformed_json_is_reported_as_failure(store, pushes):
    result = handler.handler({"Records": [record("not json")]}, None)

    assert result == {"batchItemFailures": [{"itemIdentifier": "m1"}]}
    assert pushes == []


def test_poison_event_is_reported_as_failure(store, pushes):
    poison = os.path.join(os.path.dirname(__file__), "..", "events", "poison.json")
    with open(poison) as f:
        body = f.read()

    result = handler.handler({"Records": [record(body)]}, None)

    assert result == {"batchItemFailures": [{"itemIdentifier": "m1"}]}


def test_ntfy_down_fails_only_that_message_and_releases_the_lease(store, monkeypatch):
    def boom(event):
        raise OSError("ntfy unreachable")

    monkeypatch.setattr(handler, "send_push", boom)

    result = handler.handler({"Records": [record(sample_body())]}, None)

    assert result == {"batchItemFailures": [{"itemIdentifier": "m1"}]}
    assert store.released == ["post.published:sns-sqs-fan-out:1"]
    assert store.done == set()  # not marked done, so the retry will try again


def test_one_bad_message_does_not_block_the_good_ones(store, pushes):
    good = sample_body()
    result = handler.handler(
        {"Records": [record("not json", "bad"), record(good, "good")]}, None
    )

    assert result == {"batchItemFailures": [{"itemIdentifier": "bad"}]}
    assert len(pushes) == 1


def test_event_still_in_progress_is_retried(store, pushes):
    store.in_progress.add("post.published:sns-sqs-fan-out:1")

    result = handler.handler({"Records": [record(sample_body())]}, None)

    assert result == {"batchItemFailures": [{"itemIdentifier": "m1"}]}
    assert pushes == []


def test_send_push_builds_the_ntfy_request(monkeypatch):
    params = {"/blog-events/ntfy-topic": "secret-topic", "/blog-events/ntfy-token": None}
    monkeypatch.setattr(handler, "get_param", lambda name, required=True: params[name])

    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b"{}"

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(handler.urllib.request, "urlopen", fake_urlopen)

    handler.send_push(json.loads(sample_body()))

    request = captured["request"]
    payload = json.loads(request.data)
    assert request.full_url == "https://ntfy.sh"
    assert payload["topic"] == "secret-topic"
    assert payload["click"] == "https://blog.lalitbagga.com/posts/sns-sqs-fan-out"
    assert "Authorization" not in request.headers
    assert captured["timeout"] == 5
