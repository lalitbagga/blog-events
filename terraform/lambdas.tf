# ── notify consumer: SQS -> Lambda -> ntfy.sh ────────────────────────────────

# Zip = handler.py at the root plus the shared/ package, same layout the tests use.
data "archive_file" "notify" {
  type        = "zip"
  output_path = "${path.module}/.build/notify.zip"

  source {
    content  = file("${path.module}/../functions/notify/handler.py")
    filename = "handler.py"
  }

  dynamic "source" {
    for_each = fileset("${path.module}/../functions/shared", "*.py")
    content {
      content  = file("${path.module}/../functions/shared/${source.value}")
      filename = "shared/${source.value}"
    }
  }
}

# Created here so logs expire after 14 days instead of never.
resource "aws_cloudwatch_log_group" "notify" {
  name              = "/aws/lambda/blog-events-notify"
  retention_in_days = 14
}

resource "aws_lambda_function" "notify" {
  function_name    = "blog-events-notify"
  role             = aws_iam_role.notify.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.notify.output_path
  source_code_hash = data.archive_file.notify.output_base64sha256
  timeout          = 10
  memory_size      = 128

  environment {
    variables = {
      TABLE_NAME = aws_dynamodb_table.processed.name
    }
  }

  depends_on = [aws_cloudwatch_log_group.notify]
}

resource "aws_lambda_event_source_mapping" "notify" {
  event_source_arn = module.notify_queue.queue_arn
  function_name    = aws_lambda_function.notify.arn
  batch_size       = 10

  # Failed messages return alone (batchItemFailures); the rest are deleted.
  function_response_types = ["ReportBatchItemFailures"]
}
