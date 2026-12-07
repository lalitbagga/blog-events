variable "name" {
  description = "Consumer name, e.g. \"notify\". Queue becomes blog-events-<name>, DLQ blog-events-<name>-dlq."
  type        = string
}

variable "topic_arn" {
  description = "ARN of the SNS topic this queue subscribes to."
  type        = string
}

variable "max_receive_count" {
  description = "Receives before a message moves to the DLQ. AWS recommends at least 5 for Lambda consumers."
  type        = number
  default     = 5
}

variable "visibility_timeout_seconds" {
  description = "Should be at least 6x the consumer Lambda timeout. 30 is the current value of the existing notify queue."
  type        = number
  default     = 30
}

variable "filter_policy" {
  description = "Optional SNS filter policy as a JSON string. null means receive everything."
  type        = string
  default     = null
}

variable "alarm_actions" {
  description = "ARNs notified (e.g. an SNS topic) when the DLQ is not empty."
  type        = list(string)
  default     = []
}
