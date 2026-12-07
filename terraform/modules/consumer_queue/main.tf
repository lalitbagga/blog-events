resource "aws_sqs_queue" "dlq" {
  name                      = "blog-events-${var.name}-dlq"
  message_retention_seconds = 1209600 # 14 days, the maximum
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "this" {
  name                       = "blog-events-${var.name}"
  sqs_managed_sse_enabled    = true
  visibility_timeout_seconds = var.visibility_timeout_seconds

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = var.max_receive_count
  })
}

# Only the blog-events topic may write to this queue.
data "aws_iam_policy_document" "sqs_policy" {
  statement {
    sid    = "AllowSNSPublish"
    effect = "Allow"

    principals {
      type        = "Service"
      identifiers = ["sns.amazonaws.com"]
    }

    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.this.arn]

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [var.topic_arn]
    }
  }
}

resource "aws_sqs_queue_policy" "this" {
  queue_url = aws_sqs_queue.this.id
  policy    = data.aws_iam_policy_document.sqs_policy.json
}

resource "aws_sns_topic_subscription" "this" {
  topic_arn            = var.topic_arn
  protocol             = "sqs"
  endpoint             = aws_sqs_queue.this.arn
  raw_message_delivery = true
  filter_policy        = var.filter_policy
}

# Fires when anything sits in the DLQ: a message failed all its tries.
# Missing data (an idle queue sends no metrics) counts as "fine".
resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  alarm_name          = "blog-events-${var.name}-dlq-not-empty"
  alarm_description   = "A message landed in ${aws_sqs_queue.dlq.name}. Read it, fix the cause, then redrive or delete."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.dlq.name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = var.alarm_actions
}

# Fires when the oldest message has waited more than 5 minutes: the consumer is
# down, stuck or too slow. The DLQ alarm only fires after 5 failed tries; this
# one catches a backlog that is not failing, just not moving.
resource "aws_cloudwatch_metric_alarm" "queue_old" {
  alarm_name          = "blog-events-${var.name}-queue-old"
  alarm_description   = "The oldest message in ${aws_sqs_queue.this.name} has waited over 5 minutes. Check the consumer Lambda and its event source mapping."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateAgeOfOldestMessage"
  dimensions          = { QueueName = aws_sqs_queue.this.name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 300
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = var.alarm_actions
}
