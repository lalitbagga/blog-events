resource "aws_sns_topic" "blog_events" {
  name = "blog-events"
}

resource "aws_sqs_queue" "blog_events_queue" {
  name   = "blog-events-notify"
  sqs_managed_sse_enabled = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.notify_dlq.arn
    maxReceiveCount     = 5
  })
  
}

resource "aws_sqs_queue_policy" "blog_events_queue_policy" {
  queue_url = aws_sqs_queue.blog_events_queue.id
  policy    = data.aws_iam_policy_document.sqs_policy.json
}

resource "aws_sns_topic_subscription" "blog_events_subscription" {
  topic_arn = aws_sns_topic.blog_events.arn
  protocol  = "sqs"
  endpoint  = aws_sqs_queue.blog_events_queue.arn
  raw_message_delivery = true
}

//SQS policy 
data "aws_iam_policy_document" "sqs_policy" {
  statement {
    sid    = "AllowSNSPublish"
    effect = "Allow"

    principals {
      type        = "Service"
      identifiers = ["sns.amazonaws.com"]
    }

    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.blog_events_queue.arn]

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"

      values = [aws_sns_topic.blog_events.arn]
    }

  }
}

resource "aws_sqs_queue" "notify_dlq" {
  name                      = "blog-events-notify-dlq"
  message_retention_seconds = 1209600 # 14 days, the maximum
  sqs_managed_sse_enabled   = true
}