# Vercel publisher (example producer)

The code my blog uses to send `post.published` events into this pipeline. Nothing here stores an AWS key.

1. Vercel hands the running function a short-lived OIDC token.
2. `@vercel/oidc-aws-credentials-provider` trades it with AWS STS for temporary credentials. The role (`blog-events-vercel-publisher`) trusts only one project's production deployments.
3. `aws4fetch` signs the request (SigV4) and posts it to API Gateway, which uses IAM auth.

Set these two environment variables in the Vercel project (production only):

| Variable | Value |
|---|---|
| `BLOG_EVENTS_URL` | the API's `/events` URL (Terraform output) |
| `AWS_ROLE_ARN` | `vercel_publisher_role_arn` (Terraform output) |

Dependencies: `aws4fetch`, `@vercel/oidc-aws-credentials-provider`. Set `SITE_URL` to your own site.
