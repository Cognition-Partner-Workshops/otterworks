mock_provider "aws" {
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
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
  run_token             = "lp-20261130-mp"
  private               = true
  attach_builder_policy = false
}

run "private_baseline_does_not_deploy_preferences" {
  command = plan

  assert {
    condition     = length(module.preferences) == 0 && length(aws_lambda_alias.live) == 0
    error_message = "The baseline plan must not create a preferences function or alias."
  }
}

run "preferences_deploy_keeps_http_api_stage_and_shared_iam_disabled" {
  command = plan

  variables {
    deploy_preferences_lambda = true
    preferences_database_name = "preferences_parity"
    preferences_jar_path      = "preferences.tf"
  }

  assert {
    condition     = length(module.preferences) == 1 && length(aws_apigatewayv2_stage.default) == 0
    error_message = "Preferences parity must use its private REST stage, not activate the HTTP API."
  }

  assert {
    condition     = output.preferences_private_api.database_name == var.preferences_database_name
    error_message = "The reset target must match the dedicated database configured on the preferences Lambda."
  }

  assert {
    condition     = length(data.aws_iam_role.builder) == 0 && length(aws_iam_role_policy_attachment.builder) == 0
    error_message = "The private parity deployment must not look up or attach policies to the shared builder role."
  }
}

run "preferences_refuses_java_database" {
  command = plan

  variables {
    deploy_preferences_lambda = true
    preferences_database_name = "legacyportal"
    preferences_jar_path      = "preferences.tf"
  }

  expect_failures = [output.preferences_private_api]
}
