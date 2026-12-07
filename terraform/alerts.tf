# One email address for every alarm in this project.
variable "alert_email" {
  type        = string
  description = "Where alarms and budget alerts go. Set in terraform.tfvars (gitignored)."
}

resource "aws_sns_topic" "alerts" {
  name = "blog-events-alerts"
}

# Starts as "pending": click the confirmation link AWS emails you.
resource "aws_sns_topic_subscription" "alerts_email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}
