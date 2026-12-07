# ── front door: HTTP API, POST /events, IAM-signed requests only ─────────────

resource "aws_apigatewayv2_api" "blog_events" {
  name          = "blog-events-api"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "ingest" {
  api_id                 = aws_apigatewayv2_api.blog_events.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.ingest.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "post_events" {
  api_id             = aws_apigatewayv2_api.blog_events.id
  route_key          = "POST /events"
  target             = "integrations/${aws_apigatewayv2_integration.ingest.id}"
  authorization_type = "AWS_IAM" # unsigned requests are refused before the Lambda runs
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.blog_events.id
  name        = "$default"
  auto_deploy = true

  # A blog publishes a few posts a month: a low cap stops a runaway caller
  # from running up Lambda and SNS cost.
  default_route_settings {
    throttling_rate_limit  = 2
    throttling_burst_limit = 5
  }
}

# Lets API Gateway invoke the Lambda, only for this API and this route.
resource "aws_lambda_permission" "api_invokes_ingest" {
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.ingest.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.blog_events.execution_arn}/*/POST/events"
}

output "events_url" {
  value = "${aws_apigatewayv2_api.blog_events.api_endpoint}/events"
}
