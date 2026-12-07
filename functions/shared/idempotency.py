"""Lease-pattern idempotency on DynamoDB (plan section 4).

Record key (pk) = "<consumer>#<event_id>". Flow:
  start()    -> True  : new or expired lease, go do the work
             -> False : already done, skip
             -> raises InProgress : another run holds a live lease, retry later
  complete() -> mark done after the work succeeded
  release()  -> delete the record after a failure so the retry can start at once
"""
import time

from botocore.exceptions import ClientError

# Longer than the Lambda timeout (10 s), shorter than the SQS visibility
# timeout (60 s): a crashed run's lease has expired by the time SQS retries,
# so the retry does the work instead of failing with InProgress.
LEASE_SECONDS = 30
RECORD_TTL_SECONDS = 30 * 24 * 3600  # DynamoDB TTL cleans records up after 30 days


class InProgress(Exception):
    """Another invocation is working on this event and its lease is still valid."""


class IdempotencyStore:
    def __init__(self, table, now=time.time):
        self._table = table
        self._now = now

    @staticmethod
    def _key(consumer, event_id):
        return "%s#%s" % (consumer, event_id)

    def start(self, consumer, event_id):
        key = self._key(consumer, event_id)
        now = int(self._now())
        try:
            self._table.put_item(
                Item={
                    "pk": key,
                    "status": "in_progress",
                    "lease_until": now + LEASE_SECONDS,
                    "expires_at": now + RECORD_TTL_SECONDS,
                },
                ConditionExpression=(
                    "attribute_not_exists(pk) OR "
                    "(#s = :in_progress AND lease_until < :now)"
                ),
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":in_progress": "in_progress", ":now": now},
            )
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise

        item = self._table.get_item(Key={"pk": key}, ConsistentRead=True).get("Item")
        if item and item.get("status") == "done":
            return False
        raise InProgress(key)

    def complete(self, consumer, event_id):
        now = int(self._now())
        self._table.update_item(
            Key={"pk": self._key(consumer, event_id)},
            UpdateExpression="SET #s = :done, expires_at = :exp REMOVE lease_until",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":done": "done", ":exp": now + RECORD_TTL_SECONDS},
        )

    def release(self, consumer, event_id):
        self._table.delete_item(Key={"pk": self._key(consumer, event_id)})
