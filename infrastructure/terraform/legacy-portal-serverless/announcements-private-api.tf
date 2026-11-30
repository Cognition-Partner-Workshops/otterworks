variable "enable_announcements_private_api" {
  description = "Enable the run-owned private REST stage for announcements and common routes. Requires private mode and the announcements context."
  type        = bool
  default     = false
}

variable "announcements_private_invoker_role_arns" {
  description = "IAM role ARNs allowed to sign requests to the private announcements stage."
  type        = set(string)
  default     = []

  validation {
    condition     = alltrue([for arn in var.announcements_private_invoker_role_arns : can(regex("^arn:[a-z0-9-]+:iam::[0-9]{12}:role/[A-Za-z0-9+=,.@_/-]+$", arn))])
    error_message = "Provide IAM role ARNs, not wildcard principals or STS session ARNs."
  }
}

locals {
  announcements_api_stage = "parity"
  announcements_api_route_paths = [
    "/",
    "/{proxy+}",
    "/api",
    "/api/announcements",
    "/api/announcements/{id}",
    "/api/announcements/{id}/publish",
    "/health",
    "/actuator",
    "/actuator/{proxy+}",
    "/__lp_local/identity",
  ]
  announcements_api_definition = {
    openapi                                  = "3.0.1"
    info                                     = { title = "${local.name}-announcements-private", version = "1" }
    "x-amazon-apigateway-binary-media-types" = ["application/json"]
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
      for path in local.announcements_api_route_paths : path => {
        "x-amazon-apigateway-any-method" = {
          security = [{ sigv4 = [] }]
          parameters = [
            for parameter in regexall("\\{(id|proxy)\\+?\\}", path) : {
              name     = parameter[0]
              in       = "path"
              required = true
              schema   = { type = "string" }
            }
          ]
          responses = { "200" = { description = "Lambda proxy response" } }
          "x-amazon-apigateway-integration" = {
            type       = "aws_proxy"
            httpMethod = "POST"
            uri        = try(aws_lambda_alias.live["announcements"].invoke_arn, null)
          }
        }
      }
    }
  }
}

resource "aws_api_gateway_rest_api" "announcements_private" {
  count              = var.enable_announcements_private_api ? 1 : 0
  name               = "${local.name}-announcements-private"
  body               = jsonencode(local.announcements_api_definition)
  binary_media_types = ["application/json"]
  put_rest_api_mode  = "overwrite"
  fail_on_warnings   = true

  endpoint_configuration {
    types = ["PRIVATE"]
  }

  lifecycle {
    precondition {
      condition     = var.private && contains(keys(var.contexts), "announcements")
      error_message = "The announcements private REST API requires private=true and the announcements context."
    }
    precondition {
      condition     = length(var.announcements_private_invoker_role_arns) > 0
      error_message = "Private announcements requires at least one invoker role ARN."
    }
  }
}

resource "aws_vpc_endpoint" "announcements_execute_api" {
  count               = var.enable_announcements_private_api && var.private ? 1 : 0
  vpc_id              = aws_vpc.run[0].id
  service_name        = "com.amazonaws.${var.region}.execute-api"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  subnet_ids          = aws_subnet.run[*].id
  security_group_ids  = [aws_security_group.endpoints[0].id]

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = "*"
      Action    = "execute-api:Invoke"
      Resource  = "${aws_api_gateway_rest_api.announcements_private[0].execution_arn}/${local.announcements_api_stage}/*"
    }]
  })
}

locals {
  announcements_api_invoker_arns = sort(tolist(var.announcements_private_invoker_role_arns))
  announcements_api_principal_arn = jsondecode(length(local.announcements_api_invoker_arns) == 1
    ? jsonencode(local.announcements_api_invoker_arns[0])
  : jsonencode(local.announcements_api_invoker_arns))
  announcements_api_resource_policy = var.enable_announcements_private_api && var.private ? {
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Deny"
        Principal = "*"
        Action    = "execute-api:Invoke"
        Resource  = "${aws_api_gateway_rest_api.announcements_private[0].execution_arn}/*"
        Condition = {
          StringNotEquals = { "aws:SourceVpce" = aws_vpc_endpoint.announcements_execute_api[0].id }
        }
      },
      {
        Effect    = "Deny"
        Principal = "*"
        Action    = "execute-api:Invoke"
        Resource  = "${aws_api_gateway_rest_api.announcements_private[0].execution_arn}/*"
        Condition = {
          ArnNotEquals = { "aws:PrincipalArn" = local.announcements_api_principal_arn }
        }
      },
      {
        Effect    = "Allow"
        Principal = "*"
        Action    = "execute-api:Invoke"
        Resource  = "${aws_api_gateway_rest_api.announcements_private[0].execution_arn}/${local.announcements_api_stage}/*"
        Condition = {
          StringEquals = { "aws:SourceVpce" = aws_vpc_endpoint.announcements_execute_api[0].id }
          ArnEquals    = { "aws:PrincipalArn" = local.announcements_api_principal_arn }
        }
      }
    ]
  } : null
}

resource "aws_api_gateway_rest_api_policy" "announcements_private" {
  count       = var.enable_announcements_private_api && var.private ? 1 : 0
  rest_api_id = aws_api_gateway_rest_api.announcements_private[0].id
  policy      = jsonencode(local.announcements_api_resource_policy)
}

resource "aws_lambda_permission" "announcements_private" {
  count          = var.enable_announcements_private_api && contains(keys(var.contexts), "announcements") ? 1 : 0
  statement_id   = "AllowAnnouncementsPrivateRestApi"
  action         = "lambda:InvokeFunction"
  function_name  = aws_lambda_alias.live["announcements"].function_name
  qualifier      = aws_lambda_alias.live["announcements"].name
  principal      = "apigateway.amazonaws.com"
  source_arn     = "${aws_api_gateway_rest_api.announcements_private[0].execution_arn}/${local.announcements_api_stage}/*"
  source_account = local.account
}

resource "aws_api_gateway_deployment" "announcements_private" {
  count       = var.enable_announcements_private_api && var.private ? 1 : 0
  rest_api_id = aws_api_gateway_rest_api.announcements_private[0].id
  triggers = {
    configuration = sha256(jsonencode({
      definition = local.announcements_api_definition
      policy     = local.announcements_api_resource_policy
    }))
  }

  depends_on = [aws_api_gateway_rest_api_policy.announcements_private]

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_cloudwatch_log_group" "announcements_private_api" {
  count             = var.enable_announcements_private_api ? 1 : 0
  name              = "/aws/apigateway/${local.name}-announcements-private"
  retention_in_days = var.log_retention_days
}

resource "aws_api_gateway_stage" "announcements_private" {
  count         = var.enable_announcements_private_api && var.private ? 1 : 0
  stage_name    = local.announcements_api_stage
  rest_api_id   = aws_api_gateway_rest_api.announcements_private[0].id
  deployment_id = aws_api_gateway_deployment.announcements_private[0].id

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.announcements_private_api[0].arn
    format = jsonencode({
      requestId    = "$context.requestId"
      resourcePath = "$context.resourcePath"
      routeKey     = "$context.httpMethod $context.resourcePath"
      stage        = "$context.stage"
      status       = "$context.status"
    })
  }

  depends_on = [aws_lambda_permission.announcements_private]
}

output "announcements_private_api" {
  description = "Private REST stage, execute-api endpoint and access-log group for the announcements replay."
  value = var.enable_announcements_private_api && var.private ? {
    invoke_url       = aws_api_gateway_stage.announcements_private[0].invoke_url
    execution_arn    = "${aws_api_gateway_rest_api.announcements_private[0].execution_arn}/${local.announcements_api_stage}/*"
    vpc_endpoint_id  = aws_vpc_endpoint.announcements_execute_api[0].id
    access_log_group = aws_cloudwatch_log_group.announcements_private_api[0].name
    rest_api_id      = aws_api_gateway_rest_api.announcements_private[0].id
    stage            = local.announcements_api_stage
  } : null
}
