mock_provider "aws" {
  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::000000000000:role/lp-20261130-mp-preferences"
    }
  }

  mock_resource "aws_cloudwatch_log_group" {
    defaults = {
      arn = "arn:aws:logs:us-east-1:000000000000:log-group:/aws/apigateway/lp-20261130-mp-preferences-private"
    }
  }

  mock_resource "aws_api_gateway_rest_api" {
    defaults = {
      execution_arn = "arn:aws:execute-api:us-east-1:000000000000:example"
    }
  }
}

run "preferences_rest_paths_invoke_the_preferences_live_alias" {
  command = apply

  module {
    source = "./preferences"
  }

  variables {
    name              = "lp-20261130-mp-preferences"
    jar_path          = "preferences.tf"
    database_name     = "preferences_parity"
    cluster_arn       = "arn:aws:rds:us-east-1:000000000000:cluster:lp-20261130-mp"
    database_secret   = "arn:aws:secretsmanager:us-east-1:000000000000:secret:lp-20261130-mp"
    region            = "us-east-1"
    vpc_id            = "vpc-0123456789abcdef0"
    subnet_ids        = ["subnet-0123456789abcdef0"]
    endpoint_group_id = "sg-0123456789abcdef0"
    memory_size       = 512
    log_retention     = 7
    caller_role_arn   = "arn:aws:iam::000000000000:role/lp-ec2-20261130-mp-instance"
  }

  override_resource {
    target = aws_lambda_alias.live
    values = {
      invoke_arn = "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/arn:aws:lambda:us-east-1:000000000000:function:lp-20261130-mp-preferences:live/invocations"
    }
  }

  assert {
    condition     = aws_lambda_alias.live.name == "live" && aws_lambda_alias.live.function_name == var.name && aws_lambda_function.preferences.handler == "com.otterworks.legacyportal.lambda.preferences.PreferencesHandler::handleRequest"
    error_message = "The live alias must belong to the run's preferences function and handler."
  }

  assert {
    condition = (
      toset(keys(jsondecode(aws_api_gateway_rest_api.preferences.body).paths)) == toset(["/", "/{proxy+}", "/api/preferences", "/api/preferences/{userId}"]) &&
      alltrue([
        for route in values(jsondecode(aws_api_gateway_rest_api.preferences.body).paths) :
        route["x-amazon-apigateway-any-method"]["x-amazon-apigateway-integration"].uri == aws_lambda_alias.live.invoke_arn
      ])
    )
    error_message = "The preferences REST API canonical routes and unknown-path fallback must all invoke the preferences live alias."
  }

  assert {
    condition     = aws_api_gateway_stage.parity.stage_name == "parity" && aws_lambda_permission.rest_api.function_name == var.name && aws_lambda_permission.rest_api.qualifier == "live"
    error_message = "The parity stage must have permission to invoke the preferences live alias."
  }

  assert {
    condition     = aws_lambda_permission.rest_api.source_arn == "${aws_api_gateway_rest_api.preferences.execution_arn}/parity/*/*"
    error_message = "The Lambda invoke permission must be scoped to this preferences REST API's parity stage."
  }
}
