resource "aws_sns_topic" "blog_events" {
  name = "blog-events"
}

resource "aws_sqs_queue" "blog_events_queue" {
  name   = "blog-events-notify"
  
}

resource "aws_sqs_queue_policy" "blog_events_queue_policy" {
  queue_url = aws_sqs_queue.blog_events_queue.id
  policy    = data.aws_iam_policy_document.sqs_policy.json
}

resource "aws_sns_topic_subscription" "blog_events_subscription" {
  topic_arn = aws_sns_topic.blog_events.arn
  protocol  = "sqs"
  endpoint  = aws_sqs_queue.blog_events_queue.arn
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