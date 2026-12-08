# ── Vercel -> AWS without stored keys (OIDC) ─────────────────────────────────
# Vercel gives the blog a signed identity token; AWS STS trades it for ~1 hour
# of credentials, but only for the production project named below.

variable "vercel_team_slug" {
  type        = string
  description = "Slug of the Vercel team that owns the producer project (the part after vercel.com/ in the dashboard URL)."
}

variable "vercel_project" {
  type        = string
  description = "Name of the Vercel project allowed to publish events. Only its production deployments can assume the role."
}

locals {
  vercel_team_slug = var.vercel_team_slug
  vercel_project   = var.vercel_project
  vercel_issuer    = "oidc.vercel.com/${local.vercel_team_slug}"
}

resource "aws_iam_openid_connect_provider" "vercel" {
  url = "https://${local.vercel_issuer}"

  # The blog asks Vercel for a token with this audience (custom audience).
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "vercel_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.vercel.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.vercel_issuer}:aud"
      values   = ["sts.amazonaws.com"]
    }

    # Exact match: this project, production deployments only.
    condition {
      test     = "StringEquals"
      variable = "${local.vercel_issuer}:sub"
      values   = ["owner:${local.vercel_team_slug}:project:${local.vercel_project}:environment:production"]
    }
  }
}

resource "aws_iam_role" "vercel_publisher" {
  name               = "blog-events-vercel-publisher"
  assume_role_policy = data.aws_iam_policy_document.vercel_trust.json
}

data "aws_iam_policy_document" "vercel_publisher" {
  statement {
    sid     = "CallBlogEventsRoutesOnly"
    actions = ["execute-api:Invoke"]
    resources = [
      "${aws_apigatewayv2_api.blog_events.execution_arn}/$default/POST/events",
      "${aws_apigatewayv2_api.blog_events.execution_arn}/$default/POST/subscribers",
      "${aws_apigatewayv2_api.blog_events.execution_arn}/$default/POST/subscribers/confirm",
      "${aws_apigatewayv2_api.blog_events.execution_arn}/$default/POST/subscribers/unsubscribe",
    ]
  }
}

resource "aws_iam_role_policy" "vercel_publisher" {
  name   = "invoke-blog-events-routes"
  role   = aws_iam_role.vercel_publisher.id
  policy = data.aws_iam_policy_document.vercel_publisher.json
}

output "vercel_publisher_role_arn" {
  value = aws_iam_role.vercel_publisher.arn
}
