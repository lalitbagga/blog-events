import { AwsClient } from "aws4fetch";
import { awsCredentialsProvider } from "@vercel/oidc-aws-credentials-provider";

// Sends one "post.published" event to the pipeline (API Gateway -> ingest
// Lambda -> SNS -> consumer queues).
//
// How it authenticates, with no stored AWS keys:
//   1. Vercel gives the running function an OIDC token (its "ID card").
//   2. awsCredentialsProvider swaps it with AWS STS for temporary credentials
//      for the role in AWS_ROLE_ARN (the role only trusts one project's
//      production deployments, and it can only call the pipeline's routes).
//   3. aws4fetch signs the request with those credentials (SigV4).
//
// Configuration comes only from environment variables:
//   BLOG_EVENTS_URL  full URL of the POST /events route (terraform output)
//   AWS_ROLE_ARN     the vercel_publisher_role_arn terraform output
//
// Rule: this must NEVER throw. The post is already saved when we get here, so
// a pipeline problem is logged and swallowed, never shown as a failed save.

const REGION = "ca-central-1";
// A cold Lambda start can take 5-8 s, so wait longer than that.
// API Gateway itself gives up at 30 s.
const TIMEOUT_MS = 15000;
const SITE_URL = process.env.SITE_URL ?? "https://example.com";

export interface PublishedPost {
  slug: string;
  title: string;
  excerpt: string | null;
  tags: string[];
}

type Provider = ReturnType<typeof awsCredentialsProvider>;
let provider: Provider | null = null;

/** Build the request body the ingest Lambda expects (revision is always 1: only the first publish sends an event). */
export function buildPublishedBody(post: PublishedPost) {
  const body: {
    type: "post.published";
    post: Record<string, unknown>;
  } = {
    type: "post.published",
    post: {
      slug: post.slug,
      revision: 1,
      title: post.title,
      url: `${SITE_URL}/posts/${post.slug}`,
    },
  };
  if (post.excerpt) body.post.summary = post.excerpt;
  if (post.tags.length > 0) body.post.tags = post.tags;
  return body;
}

export type SignedResult = { status: number; body: unknown };

/** True when this deployment can reach the pipeline (production only). */
export function blogEventsConfigured(): boolean {
  return Boolean(process.env.BLOG_EVENTS_URL && process.env.AWS_ROLE_ARN);
}

/**
 * POST a JSON body to a route of the API with SigV4-signed, OIDC-derived
 * credentials. `path` is e.g. "/events". Returns null when not configured.
 * Throws on network/credential problems: callers decide what failure means.
 */
export async function postSigned(
  path: string,
  payload: unknown,
): Promise<SignedResult | null> {
  const eventsUrl = process.env.BLOG_EVENTS_URL;
  const roleArn = process.env.AWS_ROLE_ARN;
  if (!eventsUrl || !roleArn) return null;

  provider ??= awsCredentialsProvider({
    roleArn,
    audience: "sts.amazonaws.com",
  });
  const creds = await provider();
  const aws = new AwsClient({
    accessKeyId: creds.accessKeyId,
    secretAccessKey: creds.secretAccessKey,
    sessionToken: creds.sessionToken,
    service: "execute-api",
    region: REGION,
  });
  // BLOG_EVENTS_URL is the full .../events URL; every route lives on the same host.
  const url = new URL(path, new URL(eventsUrl).origin).toString();
  const res = await aws.fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    /* empty or non-JSON body */
  }
  return { status: res.status, body };
}

export async function emitPostPublished(post: PublishedPost): Promise<void> {
  // Not configured (local dev, previews): do nothing, quietly.
  if (!blogEventsConfigured()) return;

  try {
    const res = await postSigned("/events", buildPublishedBody(post));
    if (res && (res.status < 200 || res.status >= 300)) {
      console.error(`blog-events: ${post.slug} rejected with HTTP ${res.status}`);
    }
  } catch (err) {
    // Name only: never log credentials or tokens.
    console.error(
      `blog-events: ${post.slug} not sent (${err instanceof Error ? err.name : "error"})`,
    );
  }
}
