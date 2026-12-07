# Lambda alarms. One Errors alarm and one Throttles alarm per function.
# Errors counts crashes and timeouts (an unhandled exception, a 10 s timeout),
# not "ntfy was down": the notify handler reports those as failed messages,
# which show up through the DLQ and queue-age alarms instead.
# Add each new Lambda (crosspost, email, subscribe) to this map.
locals {
  alarmed_lambdas = {
    ingest    = aws_lambda_function.ingest.function_name
    notify    = aws_lambda_function.notify.function_name
    subscribe = aws_lambda_function.subscribe.function_name
  }
}

resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  for_each = local.alarmed_lambdas

  alarm_name          = "blog-events-${each.key}-lambda-errors"
  alarm_description   = "${each.value} crashed or timed out. See its log group /aws/lambda/${each.value}."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = each.value }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "lambda_throttles" {
  for_each = local.alarmed_lambdas

  alarm_name          = "blog-events-${each.key}-lambda-throttles"
  alarm_description   = "${each.value} was throttled: AWS refused to run it because of a concurrency limit."
  namespace           = "AWS/Lambda"
  metric_name         = "Throttles"
  dimensions          = { FunctionName = each.value }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}
