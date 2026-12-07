import pytest
from botocore.exceptions import ClientError

from shared.idempotency import InProgress, IdempotencyStore, LEASE_SECONDS


class FakeTable:
    """Minimal DynamoDB table: put_item honours the 'new or expired lease' rule."""

    def __init__(self):
        self.items = {}

    def put_item(self, Item, ConditionExpression, ExpressionAttributeNames,
                 ExpressionAttributeValues):
        existing = self.items.get(Item["pk"])
        now = ExpressionAttributeValues[":now"]
        expired_lease = (
            existing is not None
            and existing["status"] == "in_progress"
            and existing["lease_until"] < now
        )
        if existing is not None and not expired_lease:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": "x"}},
                "PutItem",
            )
        self.items[Item["pk"]] = dict(Item)

    def get_item(self, Key, ConsistentRead):
        item = self.items.get(Key["pk"])
        return {"Item": item} if item else {}

    def update_item(self, Key, UpdateExpression, ExpressionAttributeNames,
                    ExpressionAttributeValues):
        item = self.items[Key["pk"]]
        item["status"] = ExpressionAttributeValues[":done"]
        item["expires_at"] = ExpressionAttributeValues[":exp"]
        item.pop("lease_until", None)

    def delete_item(self, Key):
        self.items.pop(Key["pk"], None)


class Clock:
    def __init__(self):
        self.now = 1_000_000

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(clock):
    return IdempotencyStore(FakeTable(), now=clock)


def test_first_start_returns_true(store):
    assert store.start("notify", "e1") is True


def test_done_event_is_skipped(store):
    store.start("notify", "e1")
    store.complete("notify", "e1")

    assert store.start("notify", "e1") is False


def test_live_lease_raises_in_progress(store):
    store.start("notify", "e1")

    with pytest.raises(InProgress):
        store.start("notify", "e1")


def test_expired_lease_can_be_taken_over(store, clock):
    store.start("notify", "e1")
    clock.now += LEASE_SECONDS + 1

    assert store.start("notify", "e1") is True


def test_lease_expires_before_the_sqs_retry(store, clock):
    # Lambda timeout 10 s < lease < SQS visibility timeout 60 s.
    assert 10 < LEASE_SECONDS < 60

    store.start("notify", "e1")  # first run dies without complete()
    clock.now += 60  # SQS makes the message visible again

    assert store.start("notify", "e1") is True


def test_release_lets_the_retry_start_at_once(store):
    store.start("notify", "e1")
    store.release("notify", "e1")

    assert store.start("notify", "e1") is True


def test_consumers_do_not_share_records(store):
    store.start("notify", "e1")
    store.complete("notify", "e1")

    assert store.start("crosspost", "e1") is True
