# ── mailing list: subscribers table, SES, subscribe Lambda, API routes ───────

variable "mail_domain" {
  type        = string
  default     = "lalitbagga.com"
  description = "Domain verified in SES for sending."
}

variable "ses_from_address" {
  type        = string
  default     = "Lalit Bagga <blog@lalitbagga.com>"
  description = "From header of every email. Its domain must be verified in SES."
}

# One item per address. status: pending | confirmed | unsubscribed.
# Pending rows carry expires_at and delete themselves after 7 days; confirming
# removes it. Unsubscribed rows stay so an opt-out is never lost.
resource "aws_dynamodb_table" "subscribers" {
  name         = "blog-events-subscribers"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "email"

  attribute {
    name = "email"
    type = "S"
  }

  attribute {
    name = "status"
    type = "S"
  }

  # The email consumer lists everyone with status = confirmed.
  global_secondary_index {
    name            = "status"
    hash_key        = "status"
    projection_type = "KEYS_ONLY"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }

  point_in_time_recovery {
    enabled = true
  }
}

# ── SES ──────────────────────────────────────────────────────────────────────

# Domain identity: add the three DKIM CNAMEs (output below) at the DNS host.
resource "aws_sesv2_email_identity" "domain" {
  email_identity = var.mail_domain
}

# While the account is in the SES sandbox, only verified addresses can receive
# mail. AWS emails a link to this address; click it once. Remove after SES
# production access is granted.
resource "aws_sesv2_email_identity" "sandbox_recipient" {
  email_identity = var.alert_email
}

output "ses_dkim_cname_records" {
  description = "Add these three CNAME records at the DNS host of the mail domain."
  value = [
    for token in aws_sesv2_email_identity.domain.dkim_signing_attributes[0].tokens : {
      name  = "${token}._domainkey.${var.mail_domain}"
      value = "${token}.dkim.amazonses.com"
    }
  ]
}

# ── Lambda ───────────────────────────────────────────────────────────────────

data "archive_file" "subscribe" {
  type        = "zip"
  output_path = "${path.module}/.build/subscribe.zip"

  source {
    content  = file("${path.module}/../functions/subscribe/handler.py")
    filename = "handler.py"
  }

  source {
    content  = file("${path.module}/../functions/subscribe/emails.py")
    filename = "emails.py"
  }

  dynamic "source" {
    for_each = fileset("${path.module}/../functions/shared", "*.py")
    content {
      content  = file("${path.module}/../functions/shared/${source.value}")
      filename = "shared/${source.value}"
    }
  }
}

resource "aws_cloudwatch_log_group" "subscribe" {
  name              = "/aws/lambda/blog-events-subscribe"
  retention_in_days = 14
}

resource "aws_iam_role" "subscribe" {
  name               = "blog-events-subscribe-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "subscribe" {
  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.subscribe.arn}:*"]
  }

  statement {
    sid       = "ReadWriteSubscribers"
    actions   = ["dynamodb:GetItem", "dynamodb:PutItem"]
    resources = [aws_dynamodb_table.subscribers.arn]
  }

  statement {
    sid       = "ReadTokenSecret"
    actions   = ["ssm:GetParameter"]
    resources = ["${local.ssm_prefix}/blog-events/subscriber-secret"]
  }

  statement {
    sid     = "SendFromVerifiedIdentitiesOnly"
    actions = ["ses:SendEmail"]
    resources = [
      aws_sesv2_email_identity.domain.arn,
      aws_sesv2_email_identity.sandbox_recipient.arn,
    ]
  }
}

resource "aws_iam_role_policy" "subscribe" {
  name   = "subscribe"
  role   = aws_iam_role.subscribe.id
  policy = data.aws_iam_policy_document.subscribe.json
}

resource "aws_lambda_function" "subscribe" {
  function_name    = "blog-events-subscribe"
  role             = aws_iam_role.subscribe.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.subscribe.output_path
  source_code_hash = data.archive_file.subscribe.output_base64sha256
  # 512 MB: Lambda CPU scales with memory, and importing boto3 on 128 MB took
  # ~5 s on a cold start. A person is waiting on this one, so give it room.
  timeout     = 15
  memory_size = 512

  environment {
    variables = {
      TABLE_NAME   = aws_dynamodb_table.subscribers.name
      SECRET_PARAM = "/blog-events/subscriber-secret"
      FROM_ADDRESS = var.ses_from_address
      SITE_URL     = "https://blog.lalitbagga.com"
    }
  }

  depends_on = [aws_cloudwatch_log_group.subscribe]
}

# ── API routes (all IAM-signed, same API as /events) ─────────────────────────

resource "aws_apigatewayv2_integration" "subscribe" {
  api_id                 = aws_apigatewayv2_api.blog_events.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.subscribe.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "subscribers" {
  for_each = toset(["POST /subscribers", "POST /subscribers/confirm", "POST /subscribers/unsubscribe"])

  api_id             = aws_apigatewayv2_api.blog_events.id
  route_key          = each.value
  target             = "integrations/${aws_apigatewayv2_integration.subscribe.id}"
  authorization_type = "AWS_IAM"
}

resource "aws_lambda_permission" "api_invokes_subscribe" {
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.subscribe.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.blog_events.execution_arn}/*/POST/subscribers*"
}

output "subscribers_url" {
  value = "${aws_apigatewayv2_api.blog_events.api_endpoint}/subscribers"
}
