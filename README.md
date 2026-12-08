# blog-events

[![CI](https://github.com/lalitbagga/blog-events/actions/workflows/ci.yml/badge.svg)](https://github.com/lalitbagga/blog-events/actions/workflows/ci.yml)

An event-driven serverless pipeline on AWS, built with Terraform, **running in production** behind my blog at [blog.lalitbagga.com](https://blog.lalitbagga.com).

## The problem

When I publish a post I want things to happen without the blog waiting for them: a push notification to my phone, a confirmation email for new subscribers, later a draft on another blogging platform. If one of those breaks (a phone service is down, an email bounces), publishing the post must still work and nothing should be lost or sent twice.

So the blog sends **one event**, and each reaction is its own consumer with its own queue, retries and failure box.

## Architecture

```mermaid
flowchart LR
    Blog["Blog on Vercel<br/>(no stored AWS keys)"] -- "Vercel OIDC token" --> STS["AWS STS<br/>temporary credentials"]
    STS -.-> Blog
    Blog -- "SigV4-signed POST /events" --> APIGW["API Gateway<br/>IAM auth + throttling"]
    APIGW --> Ingest["ingest Lambda<br/>validates the event"]
    Ingest --> SNS(("SNS topic<br/>blog-events"))
    SNS --> QN["SQS notify"] --> LN["notify Lambda"] --> Phone["ntfy push to my phone"]
    QN -. "after 5 failed tries" .-> DLQN["DLQ notify"]
    SNS -. "planned" .-> QC["SQS crosspost"] -.-> LC["crosspost Lambda"] -.-> Dev["draft on another blogging platform"]
    LN --> DDB[("DynamoDB<br/>idempotency stamps")]
    Blog -- "signup / confirm / unsubscribe<br/>(same signed path)" --> APIGW
    APIGW --> Sub["subscribe Lambda<br/>double opt-in"] --> SubTable[("DynamoDB<br/>subscribers")]
    Sub --> SES["SES email<br/>blog@lalitbagga.com"]
    DLQN --> Alarm["CloudWatch alarms"] --> Alerts["SNS alerts to my email"]
```

A fuller picture of the notify path is in [`diagrams/notify-flow.svg`](diagrams/notify-flow.svg).

## Live in production

What I have verified end to end on the real site:

- **Publish → push.** Publishing a post on the blog sends a signed request to the API, through SNS and SQS, and a notification arrives on my phone; tapping it opens the post.
- **Subscribe flow.** Signup → confirmation email from my own domain lands in the inbox → confirm page → subscriber stored as `confirmed`. Unsubscribe works the same way and keeps the row as an opt-out record.
- **Security checks on that flow.** After unsubscribing, an old confirm link is rejected (400), so nobody can be re-subscribed by a stale link. A confirm token used on the unsubscribe route is rejected too: tokens are bound to one purpose.
- **Alarms.** A poison message reached the dead-letter queue in about 5.5 minutes, the alarm fired, and it returned to OK once I deleted the message.

I have no screenshots in the repo yet. The numbers above come from my own test runs, not from load testing, and the pipeline serves one low-traffic blog.

## Design decisions and trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| **SNS → SQS fan-out** rather than EventBridge | A few known consumers; each gets its own buffer, retries, DLQ and speed limit. Simpler and cheaper. | No content-based rules, archive or replay. If producers multiplied, I would move to EventBridge. |
| **Standard queues**, not FIFO | Higher throughput; I only need at-least-once. | No ordering, and duplicates happen. Consumers must be idempotent. The event has a `revision` field for stale updates, but ordering by revision is not implemented yet. |
| **Idempotency with a lease** in DynamoDB (key `consumer#event_id`) | SNS and SQS can deliver twice. A conditional write stamps the event `in_progress` with a short lease, then `done`. A duplicate is skipped. | Extra table and write per message. The lease (30 s) has to sit between the Lambda timeout (10 s) and the queue visibility timeout (60 s). |
| **`maxReceiveCount` = 5** | AWS recommends at least 5 when Lambda reads the queue, so throttling does not push good messages to the DLQ early. | A truly bad message is retried 5 times before it lands in the DLQ. |
| **Visibility timeout = 6 × Lambda timeout** | AWS's recommendation: a slow run is not handed out again while still working. | Failed messages come back more slowly. |
| **Partial batch responses** | If one message in a batch fails, only that one retries. | Slightly more handler code. |
| **Vercel OIDC → STS** instead of access keys | Nothing long-lived is stored. The role trusts one project's *production* deployments only and can call only the pipeline's routes. | Ties the producer to Vercel's OIDC issuer. |
| **No public write endpoint** | API Gateway uses IAM auth. Signup/confirm/unsubscribe go through the blog's server code, which signs the call. | The blog is a required hop; there is no direct public API. |
| **Purpose-bound signed tokens** for email links | A confirm link cannot unsubscribe, and links expire. | I maintain a small token module and one shared secret in SSM. |
| **Local Terraform state** | Single maintainer, fast to start. | No locking or remote history. See "What I'd change". |

## Failure tests

Honest status of my test catalogue:

| ID | Test | Status |
|---|---|---|
| T0 | DLQ works: a message that is received 5 times without being deleted moves to the DLQ | **Done** |
| T1 | Poison message: retries, then DLQ, alarm fires | **Done** (about 5.5 minutes to the DLQ) |
| T2 | Redrive from the DLQ after a fix | Not done |
| T3 | Duplicate event: one push, second delivery skipped | **Done** (one event twice; not yet a 10× run) |
| T4 | Downstream down (ntfy unreachable): retries, DLQ, age alarm | Not done |
| T5 | Visibility timeout shorter than function timeout is rejected | Not done |
| T6 | One consumer down, others unaffected, backlog clears | Not done (needs a second consumer) |
| T7 | Front door: unsigned request → 403, invalid body → 400 | **Done** |
| T8 | Out-of-order revisions | Not done (not implemented) |

Unit tests: 69 pytest tests cover the handlers, idempotency and tokens. They run in CI.

## Cost

An account-level budget with actual and forecast alerts keeps this honest. Everything used is pay-per-use (Lambda, SQS, SNS, DynamoDB on-demand, HTTP API, SES), and traffic is a handful of events a day. I have not yet read a measured monthly figure from Cost Explorer; I will add it here once a full month has passed.

## Security

- No AWS keys stored anywhere: Vercel OIDC gives temporary credentials.
- API Gateway requires IAM auth and is throttled (2 requests/s, burst 5). Unsigned requests get 403.
- Least-privilege roles: ingest can only publish to the topic; notify can only read two SSM parameters and its own queue.
- Queues use server-side encryption. Secrets (ntfy topic and token, token-signing secret) live in SSM Parameter Store, not in code or Terraform.
- Double opt-in, one-click unsubscribe, purpose-bound expiring tokens.
- CI runs without any AWS credentials. `*.tfvars` and state are git-ignored, and the full history was scanned with gitleaks before this repo went public.

## What I'd change for production

- **Remote state** (S3 with locking) instead of local state.
- **Powertools for AWS Lambda** for structured logs, metrics and tracing, plus **X-Ray**.
- Raise memory on the `ingest` and `notify` Lambdas (currently 128 MB, with cold starts of 5-8 s) or use provisioned concurrency.
- Finish the SES production-access request, the email consumer and the crosspost consumer.
- **EventBridge** if the number of producers grows, for routing rules and replay.
- Cross-region disaster recovery (not built, for cost).

## Repo layout

```
functions/   ingest, notify, subscribe Lambdas + shared (idempotency, tokens, events)
terraform/   all infrastructure, with a reusable consumer_queue module
tests/       pytest unit tests (no AWS needed)
examples/    vercel-publisher: how the blog signs requests without keys
docs/        postmortems of real problems I hit
```

## Try it

Needs Terraform, an AWS account and a Vercel project.

```bash
cp terraform/terraform.tfvars.example terraform/terraform.tfvars   # edit the values
cd terraform
terraform init
terraform plan
```

Run the tests with `pip install boto3 pytest ruff && ruff check . && pytest -q`.

After deploy, store the ntfy topic and token and the token-signing secret in SSM under `/blog-events/`, and give your producer the `vercel_publisher_role_arn` and API URL outputs (see [`examples/vercel-publisher`](examples/vercel-publisher)).

## Teardown

```bash
cd terraform && terraform destroy
```

Also delete the SSM parameters and the verified SES identities if you created them by hand. Queued messages and the DynamoDB tables are deleted with the stack.

## Postmortems

- [ntfy on my home server was unreachable from AWS](docs/postmortems/2026-12-06-ntfy-unreachable-from-aws.md)
- [Cold starts at 128 MB made the blog's call time out](docs/postmortems/2026-12-07-cold-start-timeouts-at-128mb.md)
- [SES mail sent from a Gmail address went to spam](docs/postmortems/2026-12-08-ses-mail-from-gmail-went-to-spam.md)
