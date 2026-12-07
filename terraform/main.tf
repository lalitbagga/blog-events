resource "aws_sns_topic" "blog_events" {
  name = "blog-events"
}

module "notify_queue" {
  source = "./modules/consumer_queue"

  name      = "notify"
  topic_arn = aws_sns_topic.blog_events.arn

  # 6 x the notify Lambda timeout (10 s), as AWS recommends for SQS triggers.
  visibility_timeout_seconds = 60

  alarm_actions = [aws_sns_topic.alerts.arn]
}

# Refactor into the module without destroying anything: tell Terraform the
# old resources are the same objects as the new module addresses.
moved {
  from = aws_sqs_queue.blog_events_queue
  to   = module.notify_queue.aws_sqs_queue.this
}

moved {
  from = aws_sqs_queue.notify_dlq
  to   = module.notify_queue.aws_sqs_queue.dlq
}

moved {
  from = aws_sqs_queue_policy.blog_events_queue_policy
  to   = module.notify_queue.aws_sqs_queue_policy.this
}

moved {
  from = aws_sns_topic_subscription.blog_events_subscription
  to   = module.notify_queue.aws_sns_topic_subscription.this
}
