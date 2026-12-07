# Idempotency records: one item per "<consumer>#<event_id>".
resource "aws_dynamodb_table" "processed" {
  name         = "blog-events-processed"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"

  attribute {
    name = "pk"
    type = "S"
  }

  # Records delete themselves 30 days after they were written.
  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}
