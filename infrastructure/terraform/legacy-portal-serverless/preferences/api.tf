resource "aws_vpc_endpoint" "execute_api" {
  vpc_id              = var.vpc_id
  service_name        = "com.amazonaws.${var.region}.execute-api"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  subnet_ids          = var.subnet_ids
  security_group_ids  = [var.endpoint_group_id]
}

locals {
  preference_proxy = {
    security  = [{ sigv4 = [] }]
    responses = { "200" = { description = "Lambda proxy response" } }
    "x-amazon-apigateway-integration" = {
      type       = "aws_proxy"
      httpMethod = "POST"
      uri        = aws_lambda_alias.live.invoke_arn
    }
  }
  openapi = jsonencode({
    openapi = "3.0.1"
    info    = { title = var.name, version = "1" }
    components = {
      securitySchemes = {
        sigv4 = {
          type                           = "apiKey"
          name                           = "Authorization"
          in                             = "header"
          "x-amazon-apigateway-authtype" = "awsSigv4"
        }
      }
    }
    paths = {
      for path, parameter in { "/" = null, "/{proxy+}" = "proxy", "/api/preferences" = null, "/api/preferences/{userId}" = "userId" } :
      path => merge(
        { "x-amazon-apigateway-any-method" = local.preference_proxy },
        parameter == null ? {} : { parameters = [{
          name     = parameter
          in       = "path"
          required = true
          schema   = { type = "string" }
        }] },
      )
    }
  })
  resource_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Deny"
        Principal = "*"
        Action    = "execute-api:Invoke"
        Resource  = "execute-api:/*"
        Condition = { StringNotEquals = { "aws:SourceVpce" = aws_vpc_endpoint.execute_api.id } }
      },
      {
        Effect    = "Deny"
        Principal = "*"
        Action    = "execute-api:Invoke"
        Resource  = "execute-api:/*"
        Condition = { ArnNotEquals = { "aws:PrincipalArn" = var.caller_role_arn } }
      },
      {
        Effect    = "Allow"
        Principal = { AWS = var.caller_role_arn }
        Action    = "execute-api:Invoke"
        Resource  = "execute-api:/*"
      },
    ]
  })
}

resource "aws_api_gateway_rest_api" "preferences" {
  name              = var.name
  body              = local.openapi
  put_rest_api_mode = "merge"
  fail_on_warnings  = true

  endpoint_configuration {
    types            = ["PRIVATE"]
    vpc_endpoint_ids = [aws_vpc_endpoint.execute_api.id]
  }
}

resource "aws_api_gateway_rest_api_policy" "preferences" {
  rest_api_id = aws_api_gateway_rest_api.preferences.id
  policy      = local.resource_policy
}

resource "aws_lambda_permission" "rest_api" {
  statement_id  = "AllowPrivatePreferencesRest"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_alias.live.function_name
  qualifier     = aws_lambda_alias.live.name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.preferences.execution_arn}/parity/*/*"
}

resource "aws_api_gateway_deployment" "preferences" {
  rest_api_id = aws_api_gateway_rest_api.preferences.id

  triggers = {
    configuration = sha1(join("", [local.openapi, local.resource_policy]))
  }

  lifecycle {
    create_before_destroy = true
  }

  depends_on = [aws_api_gateway_rest_api_policy.preferences, aws_lambda_permission.rest_api]
}

resource "aws_cloudwatch_log_group" "access" {
  name              = "/aws/apigateway/${var.name}-private"
  retention_in_days = var.log_retention
}

resource "aws_api_gateway_stage" "parity" {
  rest_api_id   = aws_api_gateway_rest_api.preferences.id
  deployment_id = aws_api_gateway_deployment.preferences.id
  stage_name    = "parity"

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.access.arn
    format = jsonencode({
      requestId    = "$context.requestId"
      resourcePath = "$context.resourcePath"
      routeKey     = "$context.httpMethod $context.resourcePath"
      stage        = "$context.stage"
      status       = "$context.status"
    })
  }
}

output "endpoint" {
  value = {
    url                  = aws_api_gateway_stage.parity.invoke_url
    rest_api_id          = aws_api_gateway_rest_api.preferences.id
    stage                = aws_api_gateway_stage.parity.stage_name
    vpc_endpoint_id      = aws_vpc_endpoint.execute_api.id
    access_log_group     = aws_cloudwatch_log_group.access.name
    preferences_live_arn = aws_lambda_alias.live.arn
    database_name        = aws_lambda_function.preferences.environment[0].variables.DB_NAME
  }
}
