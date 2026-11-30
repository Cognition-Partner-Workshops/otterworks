mock_provider "aws" {
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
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
  run_token             = "lp-20261130-ma"
  attach_builder_policy = false
  contexts = {
    announcements = { schema = "announcements", route_prefix = "/api/announcements" }
  }
}

run "default_preserves_public_http_stage" {
  command = plan

  assert {
    condition     = length(aws_api_gateway_rest_api.announcements_private) == 0 && length(aws_vpc_endpoint.announcements_execute_api) == 0 && length(aws_apigatewayv2_stage.default) == 1 && !aws_apigatewayv2_api.this.disable_execute_api_endpoint
    error_message = "An ordinary run must retain its public HTTP stage without creating a private REST API or endpoint."
  }
}

run "private_replay_uses_iam_and_run_endpoint" {
  command = plan

  variables {
    private                                 = true
    enable_announcements_private_api        = true
    announcements_private_invoker_role_arns = ["arn:aws:iam::123456789012:role/run-observer"]
  }

  assert {
    condition     = aws_apigatewayv2_api.this.disable_execute_api_endpoint && length(aws_apigatewayv2_stage.default) == 0 && contains(aws_api_gateway_rest_api.announcements_private[0].endpoint_configuration[0].types, "PRIVATE") && aws_vpc_endpoint.announcements_execute_api[0].private_dns_enabled
    error_message = "Private replay must not create an HTTP stage, and must use a private REST API and interface DNS."
  }

  assert {
    condition = alltrue([
      for route in values(local.announcements_api_definition.paths) :
      length(route["x-amazon-apigateway-any-method"].security[0].sigv4) == 0
      && route["x-amazon-apigateway-any-method"]["x-amazon-apigateway-integration"].type == "aws_proxy"
    ]) && local.announcements_api_definition.components.securitySchemes.sigv4["x-amazon-apigateway-authtype"] == "awsSigv4" && aws_lambda_permission.announcements_private[0].qualifier == "live"
    error_message = "Each REST route must require SigV4 and use an AWS proxy, with permission scoped to the live alias."
  }

  assert {
    condition     = local.announcements_api_resource_policy.Statement[0].Effect == "Deny" && contains(keys(local.announcements_api_resource_policy.Statement[0].Condition.StringNotEquals), "aws:SourceVpce") && aws_vpc_endpoint.announcements_execute_api[0].service_name == "com.amazonaws.us-east-1.execute-api"
    error_message = "The REST API must explicitly deny calls outside its run-owned VPC endpoint."
  }

  assert {
    condition = (
      local.announcements_api_resource_policy.Statement[1].Effect == "Deny" &&
      local.announcements_api_resource_policy.Statement[1].Condition.ArnNotEquals["aws:PrincipalArn"] == "arn:aws:iam::123456789012:role/run-observer" &&
      local.announcements_api_resource_policy.Statement[2].Condition.ArnEquals["aws:PrincipalArn"] == "arn:aws:iam::123456789012:role/run-observer"
    )
    error_message = "Even principals with an IAM allow must be denied unless their role is explicitly allowlisted."
  }

  assert {
    condition     = toset(aws_api_gateway_rest_api.announcements_private[0].binary_media_types) == toset(["application/json"]) && local.announcements_api_definition["x-amazon-apigateway-binary-media-types"] == ["application/json"]
    error_message = "Only JSON must be marked binary so that the private REST proxy preserves the request bytes."
  }

  assert {
    condition     = toset(keys(jsondecode(aws_api_gateway_stage.announcements_private[0].access_log_settings[0].format))) == toset(["requestId", "resourcePath", "routeKey", "stage", "status"]) && length(data.aws_iam_role.builder) == 0 && length(aws_iam_role_policy_attachment.builder) == 0
    error_message = "The private stage must emit the correlation fields without looking up or attaching to the shared builder role."
  }
}

run "private_replay_canonicalizes_multiple_invoker_roles" {
  command = plan

  variables {
    private                                 = true
    enable_announcements_private_api        = true
    announcements_private_invoker_role_arns = ["arn:aws:iam::123456789012:role/run-replay", "arn:aws:iam::123456789012:role/run-observer"]
  }

  assert {
    condition = local.announcements_api_resource_policy.Statement[1].Condition.ArnNotEquals["aws:PrincipalArn"] == [
      "arn:aws:iam::123456789012:role/run-observer", "arn:aws:iam::123456789012:role/run-replay",
      ] && local.announcements_api_resource_policy.Statement[2].Condition.ArnEquals["aws:PrincipalArn"] == [
      "arn:aws:iam::123456789012:role/run-observer", "arn:aws:iam::123456789012:role/run-replay",
    ]
    error_message = "Multiple allowlisted role ARNs must be serialized as a sorted array in both policy statements."
  }
}

run "private_replay_requires_invoker_roles" {
  command = plan

  variables {
    private                          = true
    enable_announcements_private_api = true
  }

  expect_failures = [aws_api_gateway_rest_api.announcements_private]
}
