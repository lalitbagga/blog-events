# Cost alarm for the whole AWS account (a budget can't see "just blog-events"
# without cost-allocation tags). Emails you before a bug can run up a bill.
variable "budget_email" {
  type        = string
  description = "Where budget alerts go. Set in terraform.tfvars (gitignored)."
}

variable "budget_limit_usd" {
  type        = string
  default     = "1"
  description = "Monthly limit in USD."
}

resource "aws_budgets_budget" "monthly" {
  name         = "blog-events-monthly"
  budget_type  = "COST"
  limit_amount = var.budget_limit_usd
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  # Heads-up when real spend reaches 80% of the limit.
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_email]
  }

  # Early warning when AWS predicts the month will pass the limit.
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_email]
  }
}
