mock_provider "aws" {
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "999999999999" }
  }
  mock_data "aws_availability_zones" {
    defaults = { names = ["us-east-1a", "us-east-1b"] }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}
mock_provider "archive" {}
mock_provider "random" {}

variables {
  run_token             = "lp-20261130-mf"
  private               = true
  feedback_private_api  = true
  expires               = "2026-12-03"
  attach_builder_policy = false
}

run "feedback_only_private_plan" {
  command = plan

  variables {
    enable_legacy_extras = false
  }

  assert {
    condition     = length(aws_lambda_function.context) == 0 && length(aws_apigatewayv2_stage.default) == 0
    error_message = "The private feedback proof must not deploy other context handlers or an HTTP API stage."
  }

  assert {
    condition = (
      length(aws_cloudwatch_event_bus.this) == 0 && length(aws_dynamodb_table.notifications) == 0 &&
      length(aws_lambda_function.consumer) == 0 && length(aws_synthetics_canary.probe) == 0 &&
      length(aws_cloudwatch_event_rule.page) == 0 &&
      output.private_ec2.db_name == "feedback_java"
    )
    error_message = "The feedback run omits legacy extras and the EC2 reference has a separate database."
  }

  assert {
    condition = toset(keys(aws_api_gateway_method.feedback)) == toset([
      "POST /api/feedback", "GET /api/feedback", "GET /api/feedback/average-rating",
      "HEAD /api/feedback", "OPTIONS /api/feedback",
      "HEAD /api/feedback/average-rating", "OPTIONS /api/feedback/average-rating"
      ]) && alltrue([
      for method in aws_api_gateway_method.feedback : method.authorization == "AWS_IAM"
    ])
    error_message = "Feedback has only explicit IAM-authorized routes, never a proxy or default route."
  }

  assert {
    condition = alltrue([
      for route, integration in aws_api_gateway_integration.feedback :
      integration.type == "AWS_PROXY" &&
      integration.http_method == split(" ", route)[0] &&
      integration.integration_http_method == "POST"
    ]) && toset(keys(aws_api_gateway_integration.feedback)) == toset(keys(aws_api_gateway_method.feedback))
    error_message = "Every explicit feedback method must forward to Lambda through a proxy integration."
  }

  assert {
    condition = (
      toset(aws_api_gateway_rest_api.feedback[0].endpoint_configuration[0].types) == toset(["PRIVATE"]) &&
      length(aws_vpc_endpoint.feedback_api) == 1 && length(aws_apigatewayv2_stage.default) == 0
    )
    error_message = "Feedback must use a run-owned endpoint and private REST stage."
  }

  assert {
    condition = (
      length(data.aws_iam_role.builder) == 0 && length(aws_iam_role_policy_attachment.builder) == 0 &&
      length(aws_sqs_queue.feedback_dlq) == 1 && length(aws_cloudwatch_event_target.feedback) == 1 &&
      toset(aws_lambda_event_source_mapping.feedback[0].function_response_types) == toset(["ReportBatchItemFailures"])
    )
    error_message = "The event path requires retries and a DLQ and must leave the shared builder role untouched."
  }
}

run "leaves_public_http_api_behavior_unchanged" {
  command = plan

  variables {
    private = false
  }

  assert {
    condition = (
      length(aws_api_gateway_rest_api.feedback) == 0 &&
      length(aws_vpc_endpoint.feedback_api) == 0 && length(aws_apigatewayv2_stage.default) == 1
    )
    error_message = "Enabling the private feedback option must not change the public HTTP API."
  }

  assert {
    condition = (
      length(aws_cloudwatch_event_bus.this) == 1 && length(aws_dynamodb_table.notifications) == 1 &&
      length(aws_lambda_function.consumer) == 1 && length(aws_synthetics_canary.probe) == 1 &&
      length(aws_cloudwatch_event_rule.page) == 1
    )
    error_message = "Existing runs still deploy the legacy extras by default."
  }
}
