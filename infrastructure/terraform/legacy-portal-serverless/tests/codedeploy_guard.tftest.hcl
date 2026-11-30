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
  run_token             = "lp-20261130-gd"
  private               = true
  attach_builder_policy = false
  contexts = {
    announcements = {
      schema       = "announcements"
      route_prefix = "/api/announcements"
    }
    preferences = {
      schema       = "user_preferences"
      route_prefix = "/api/preferences"
    }
  }
}

run "codedeploy_guard_defaults" {
  command = plan

  assert {
    condition     = length(aws_lambda_function.pre_traffic_hook) == 1
    error_message = "Expected BeforeAllowTraffic hook Lambda to be planned when contexts are present."
  }

  assert {
    condition     = aws_lambda_function.pre_traffic_hook[0].function_name == "${var.run_token}-pre-traffic-hook"
    error_message = "Pre-traffic hook Lambda name must be scoped to run_token."
  }

  assert {
    condition     = length(aws_iam_role.pre_traffic_hook) == 1 && length(aws_iam_role_policy.codedeploy_invoke_pre_traffic_hook) == 1
    error_message = "Pre-traffic hook role and CodeDeploy invoke policy must be planned."
  }

  assert {
    condition     = aws_codedeploy_deployment_group.context["announcements"].auto_rollback_configuration[0].enabled == true
    error_message = "CodeDeploy auto rollback must be enabled."
  }

  assert {
    condition     = contains(aws_codedeploy_deployment_group.context["announcements"].auto_rollback_configuration[0].events, "DEPLOYMENT_FAILURE") && contains(aws_codedeploy_deployment_group.context["announcements"].auto_rollback_configuration[0].events, "DEPLOYMENT_STOP_ON_ALARM")
    error_message = "CodeDeploy auto rollback must cover both DEPLOYMENT_FAILURE and DEPLOYMENT_STOP_ON_ALARM."
  }

  assert {
    condition     = aws_codedeploy_deployment_group.context["announcements"].alarm_configuration[0].enabled == true && aws_codedeploy_deployment_group.context["announcements"].alarm_configuration[0].ignore_poll_alarm_failure == false
    error_message = "CodeDeploy alarm configuration must be enabled and fail closed on alarm polling failures."
  }

  assert {
    condition     = contains(aws_codedeploy_deployment_group.context["announcements"].alarm_configuration[0].alarms, "${var.run_token}-api-5xx-rate") && contains(aws_codedeploy_deployment_group.context["announcements"].alarm_configuration[0].alarms, "${var.run_token}-lambda-errors")
    error_message = "CodeDeploy rollback alarms must include api-5xx-rate and lambda-errors."
  }
}

run "codedeploy_guard_extra_rollback_alarms" {
  command = plan

  variables {
    extra_rollback_alarm_names = ["lp-20261130-gd-announcements-private-5xx"]
  }

  assert {
    condition     = contains(aws_codedeploy_deployment_group.context["announcements"].alarm_configuration[0].alarms, "lp-20261130-gd-announcements-private-5xx")
    error_message = "Extra rollback alarm names must be wired into CodeDeploy alarm_configuration."
  }
}

run "codedeploy_guard_hook_disabled" {
  command = plan

  variables {
    enable_codedeploy_pre_traffic_hook = false
  }

  assert {
    condition     = length(aws_lambda_function.pre_traffic_hook) == 0 && length(aws_iam_role.pre_traffic_hook) == 0 && length(aws_iam_role_policy.codedeploy_invoke_pre_traffic_hook) == 0
    error_message = "Disabling enable_codedeploy_pre_traffic_hook must omit all hook resources."
  }
}

run "codedeploy_guard_no_contexts" {
  command = plan

  variables {
    contexts = {}
  }

  assert {
    condition     = length(aws_lambda_function.pre_traffic_hook) == 0 && length(aws_codedeploy_deployment_group.context) == 0
    error_message = "Empty contexts map must omit pre-traffic hook and deployment groups."
  }
}
