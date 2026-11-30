resource "aws_vpc_endpoint" "feedback_api" {
  count               = local.feedback_enabled ? 1 : 0
  vpc_id              = aws_vpc.run[0].id
  service_name        = "com.amazonaws.${var.region}.execute-api"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  subnet_ids          = aws_subnet.run[*].id
  security_group_ids  = [aws_security_group.endpoints[0].id]
  tags                = { Name = "${local.name}-feedback-api" }
}

locals {
  feedback_routes = {
    "POST /api/feedback"                   = { method = "POST", child = false }
    "GET /api/feedback"                    = { method = "GET", child = false }
    "HEAD /api/feedback"                   = { method = "HEAD", child = false }
    "OPTIONS /api/feedback"                = { method = "OPTIONS", child = false }
    "GET /api/feedback/average-rating"     = { method = "GET", child = true }
    "HEAD /api/feedback/average-rating"    = { method = "HEAD", child = true }
    "OPTIONS /api/feedback/average-rating" = { method = "OPTIONS", child = true }
  }
  feedback_stage = "feedback"
  feedback_policy = local.feedback_enabled ? jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { AWS = "${local.arn_scope}:iam::${local.account}:root" }
        Action    = "execute-api:Invoke"
        Resource  = "execute-api:/${local.feedback_stage}/*"
      },
      {
        Effect    = "Deny"
        Principal = "*"
        Action    = "execute-api:Invoke"
        Resource  = "execute-api:/*"
        Condition = { StringNotEquals = { "aws:SourceVpce" = aws_vpc_endpoint.feedback_api[0].id } }
      }
    ]
  }) : null
}

resource "aws_api_gateway_rest_api" "feedback" {
  count = local.feedback_enabled ? 1 : 0
  name  = "${local.name}-feedback-private"

  endpoint_configuration {
    types            = ["PRIVATE"]
    vpc_endpoint_ids = [aws_vpc_endpoint.feedback_api[0].id]
  }
}

resource "aws_api_gateway_rest_api_policy" "feedback" {
  count       = local.feedback_enabled ? 1 : 0
  rest_api_id = aws_api_gateway_rest_api.feedback[0].id
  policy      = local.feedback_policy
}

resource "aws_api_gateway_resource" "feedback_api" {
  count       = local.feedback_enabled ? 1 : 0
  rest_api_id = aws_api_gateway_rest_api.feedback[0].id
  parent_id   = aws_api_gateway_rest_api.feedback[0].root_resource_id
  path_part   = "api"
}

resource "aws_api_gateway_resource" "feedback" {
  count       = local.feedback_enabled ? 1 : 0
  rest_api_id = aws_api_gateway_rest_api.feedback[0].id
  parent_id   = aws_api_gateway_resource.feedback_api[0].id
  path_part   = "feedback"
}

resource "aws_api_gateway_resource" "feedback_average" {
  count       = local.feedback_enabled ? 1 : 0
  rest_api_id = aws_api_gateway_rest_api.feedback[0].id
  parent_id   = aws_api_gateway_resource.feedback[0].id
  path_part   = "average-rating"
}

resource "aws_api_gateway_method" "feedback" {
  for_each      = local.feedback_enabled ? local.feedback_routes : {}
  rest_api_id   = aws_api_gateway_rest_api.feedback[0].id
  resource_id   = each.value.child ? aws_api_gateway_resource.feedback_average[0].id : aws_api_gateway_resource.feedback[0].id
  http_method   = each.value.method
  authorization = "AWS_IAM"
}

resource "aws_api_gateway_integration" "feedback" {
  for_each                = aws_api_gateway_method.feedback
  rest_api_id             = each.value.rest_api_id
  resource_id             = each.value.resource_id
  http_method             = each.value.http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_alias.feedback["api"].invoke_arn
}

resource "aws_lambda_permission" "feedback_api" {
  for_each      = aws_api_gateway_method.feedback
  statement_id  = "AllowFeedbackGateway-${replace(each.key, "/[^a-zA-Z0-9-]/", "-")}"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_alias.feedback["api"].function_name
  qualifier     = aws_lambda_alias.feedback["api"].name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.feedback[0].execution_arn}/${local.feedback_stage}/${replace(each.key, " ", "")}"
}

resource "aws_api_gateway_deployment" "feedback" {
  count       = local.feedback_enabled ? 1 : 0
  rest_api_id = aws_api_gateway_rest_api.feedback[0].id
  triggers = {
    configuration = sha1(jsonencode([
      local.feedback_policy,
      [for route, method in aws_api_gateway_method.feedback : [
        route, method.resource_id, method.authorization
      ]],
      [for integration in aws_api_gateway_integration.feedback : [
        integration.type, integration.integration_http_method, integration.uri
      ]],
    ]))
  }

  lifecycle {
    create_before_destroy = true
  }

  depends_on = [aws_api_gateway_rest_api_policy.feedback]
}

resource "aws_cloudwatch_log_group" "feedback_api" {
  count             = local.feedback_enabled ? 1 : 0
  name              = "/aws/apigateway/${local.name}-feedback-private"
  retention_in_days = var.log_retention_days
}

resource "aws_api_gateway_stage" "feedback" {
  count         = local.feedback_enabled ? 1 : 0
  rest_api_id   = aws_api_gateway_rest_api.feedback[0].id
  deployment_id = aws_api_gateway_deployment.feedback[0].id
  stage_name    = local.feedback_stage

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.feedback_api[0].arn
    format = jsonencode({
      requestId          = "$context.requestId"
      resourcePath       = "$context.resourcePath"
      routeKey           = "$context.httpMethod $context.resourcePath"
      stage              = "$context.stage"
      status             = "$context.status"
      integrationLatency = "$context.integrationLatency"
    })
  }

  depends_on = [aws_lambda_permission.feedback_api]
}

output "feedback_private_stage" {
  value = local.feedback_enabled ? {
    url             = aws_api_gateway_stage.feedback[0].invoke_url
    vpc_endpoint_id = aws_vpc_endpoint.feedback_api[0].id
    access_logs     = aws_cloudwatch_log_group.feedback_api[0].name
  } : null
}
