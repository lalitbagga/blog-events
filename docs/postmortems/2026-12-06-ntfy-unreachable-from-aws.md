# ntfy on my home server was unreachable from AWS

**Date:** 2026-12-06 · **Impact:** none for users (found while building the first consumer)

## What happened
The first end-to-end test sent a sample event through SNS and SQS to the `notify` Lambda. The Lambda ran, but no push arrived on my phone.

## Cause
My phone app was subscribed to the ntfy server I run at home, which is only reachable over Tailscale (a private `.ts.net` name). A Lambda in AWS cannot reach a private address. The Lambda was publishing to the public ntfy.sh, and my phone was listening somewhere else.

## Fix
Re-subscribed the phone app to the topic on public ntfy.sh. The topic name and token are stored in SSM Parameter Store (not in Terraform or git), and the Lambda role may read only those two parameters.

## What I learned
- Check where the *consumer* of a notification actually listens before debugging the sender.
- A topic on a public service is readable by anyone who knows the name, so the name is treated as a secret.

## Follow-ups
Failure test T4 (point the ntfy URL at a wrong host and confirm retries, DLQ and the queue-age alarm) is still on my list.
