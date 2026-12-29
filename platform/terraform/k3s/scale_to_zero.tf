variable "scale_to_zero_cutover_enabled" {
  description = "Point the main web and API records at CloudFront"
  type        = bool
  default     = true
}

variable "scale_to_zero_idle_stop_enabled" {
  description = "Allow the scheduled Lambda to stop the idle node"
  type        = bool
  default     = true
}

locals {
  scale_to_zero_hosts = toset(["t-main.otterworks.app", "api-t-main.otterworks.app"])
  scale_to_zero_lambdas = {
    wake = {
      name      = "otterworks-k3s-wake"
      directory = "wake"
      action    = "ec2:StartInstances"
    }
    idle_stop = {
      name      = "otterworks-k3s-idle-stop"
      directory = "idle_stop"
      action    = "ec2:StopInstances"
    }
  }
}

resource "aws_route53_record" "scale_to_zero_origin" {
  zone_id = data.aws_route53_zone.demo.zone_id
  name    = "origin-k3s.otterworks.app"
  type    = "A"
  ttl     = 60
  records = [aws_eip.node.public_ip]
}

resource "aws_acm_certificate" "scale_to_zero" {
  domain_name               = "t-main.otterworks.app"
  subject_alternative_names = ["api-t-main.otterworks.app"]
  validation_method         = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_route53_record" "scale_to_zero_certificate" {
  for_each = {
    for option in aws_acm_certificate.scale_to_zero.domain_validation_options :
    option.domain_name => option
  }

  zone_id = data.aws_route53_zone.demo.zone_id
  name    = each.value.resource_record_name
  type    = each.value.resource_record_type
  ttl     = 60
  records = [each.value.resource_record_value]
}

resource "aws_acm_certificate_validation" "scale_to_zero" {
  certificate_arn         = aws_acm_certificate.scale_to_zero.arn
  validation_record_fqdns = [for record in aws_route53_record.scale_to_zero_certificate : record.fqdn]
}

data "archive_file" "scale_to_zero" {
  for_each = local.scale_to_zero_lambdas

  type        = "zip"
  source_file = "${path.module}/lambda/${each.value.directory}/index.py"
  output_path = "${path.module}/.terraform/${each.key}.zip"
}

resource "aws_cloudwatch_log_group" "scale_to_zero" {
  for_each = local.scale_to_zero_lambdas

  name              = "/aws/lambda/${each.value.name}"
  retention_in_days = 14
}

resource "aws_iam_role" "scale_to_zero" {
  for_each = local.scale_to_zero_lambdas

  name = each.value.name
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "scale_to_zero" {
  for_each = local.scale_to_zero_lambdas

  name = each.value.name
  role = aws_iam_role.scale_to_zero[each.key].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = concat(["ec2:DescribeInstances"], each.key == "idle_stop" ? ["cloudwatch:GetMetricStatistics"] : [])
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = each.value.action
        Resource = aws_instance.node.arn
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.scale_to_zero[each.key].arn}:*"
      }
    ]
  })
}

resource "aws_lambda_function" "scale_to_zero_wake" {
  function_name    = local.scale_to_zero_lambdas.wake.name
  role             = aws_iam_role.scale_to_zero["wake"].arn
  handler          = "index.handler"
  runtime          = "python3.12"
  timeout          = 10
  filename         = data.archive_file.scale_to_zero["wake"].output_path
  source_code_hash = data.archive_file.scale_to_zero["wake"].output_base64sha256

  environment {
    variables = {
      INSTANCE_ID = aws_instance.node.id
      ORIGIN_IP   = aws_eip.node.public_ip
    }
  }

  depends_on = [aws_iam_role_policy.scale_to_zero]
}

resource "aws_apigatewayv2_api" "scale_to_zero" {
  name                         = "otterworks-k3s-wake-api"
  protocol_type                = "HTTP"
  disable_execute_api_endpoint = true
}

resource "aws_apigatewayv2_integration" "scale_to_zero" {
  api_id                 = aws_apigatewayv2_api.scale_to_zero.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.scale_to_zero_wake.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "scale_to_zero" {
  api_id    = aws_apigatewayv2_api.scale_to_zero.id
  route_key = "$default"
  target    = "integrations/${aws_apigatewayv2_integration.scale_to_zero.id}"
}

resource "aws_apigatewayv2_stage" "scale_to_zero" {
  api_id      = aws_apigatewayv2_api.scale_to_zero.id
  name        = "$default"
  auto_deploy = true
}

resource "aws_lambda_permission" "scale_to_zero_api" {
  statement_id  = "AllowWakeAPI"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.scale_to_zero_wake.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.scale_to_zero.execution_arn}/*"
}

resource "aws_apigatewayv2_domain_name" "scale_to_zero" {
  for_each = local.scale_to_zero_hosts

  domain_name = each.key
  domain_name_configuration {
    certificate_arn = aws_acm_certificate_validation.scale_to_zero.certificate_arn
    endpoint_type   = "REGIONAL"
    security_policy = "TLS_1_2"
  }
}

resource "aws_apigatewayv2_api_mapping" "scale_to_zero" {
  for_each = aws_apigatewayv2_domain_name.scale_to_zero

  api_id      = aws_apigatewayv2_api.scale_to_zero.id
  domain_name = each.value.id
  stage       = aws_apigatewayv2_stage.scale_to_zero.id
}

resource "aws_cloudfront_distribution" "scale_to_zero" {
  enabled         = true
  comment         = "otterworks-k3s-frontdoor"
  aliases         = sort(tolist(local.scale_to_zero_hosts))
  price_class     = "PriceClass_100"
  is_ipv6_enabled = false

  origin {
    origin_id           = "k3s-origin"
    domain_name         = aws_route53_record.scale_to_zero_origin.fqdn
    connection_timeout  = 3
    connection_attempts = 1

    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
      origin_read_timeout    = 30
    }
  }

  origin {
    origin_id   = "wake"
    domain_name = aws_apigatewayv2_domain_name.scale_to_zero["t-main.otterworks.app"].domain_name_configuration[0].target_domain_name

    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
    }
  }

  origin_group {
    origin_id = "k3s-with-wake"

    failover_criteria {
      status_codes = [502, 503, 504]
    }

    member {
      origin_id = "k3s-origin"
    }
    member {
      origin_id = "wake"
    }
  }

  default_cache_behavior {
    target_origin_id         = "k3s-origin"
    viewer_protocol_policy   = "redirect-to-https"
    allowed_methods          = ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"]
    cached_methods           = ["GET", "HEAD", "OPTIONS"]
    cache_policy_id          = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
    origin_request_policy_id = "216adef6-5c7f-47e4-b989-5492eafa07d3"
  }

  ordered_cache_behavior {
    path_pattern             = "/"
    target_origin_id         = "k3s-with-wake"
    viewer_protocol_policy   = "redirect-to-https"
    allowed_methods          = ["GET", "HEAD", "OPTIONS"]
    cached_methods           = ["GET", "HEAD", "OPTIONS"]
    cache_policy_id          = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
    origin_request_policy_id = "216adef6-5c7f-47e4-b989-5492eafa07d3"
  }

  ordered_cache_behavior {
    path_pattern             = "/health"
    target_origin_id         = "k3s-with-wake"
    viewer_protocol_policy   = "redirect-to-https"
    allowed_methods          = ["GET", "HEAD", "OPTIONS"]
    cached_methods           = ["GET", "HEAD", "OPTIONS"]
    cache_policy_id          = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
    origin_request_policy_id = "216adef6-5c7f-47e4-b989-5492eafa07d3"
  }

  dynamic "custom_error_response" {
    for_each = toset([502, 503, 504])
    content {
      error_code            = custom_error_response.value
      error_caching_min_ttl = 0
    }
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    acm_certificate_arn      = aws_acm_certificate_validation.scale_to_zero.certificate_arn
    ssl_support_method       = "sni-only"
    minimum_protocol_version = "TLSv1.2_2021"
  }

  depends_on = [aws_apigatewayv2_api_mapping.scale_to_zero, aws_lambda_permission.scale_to_zero_api]
}

resource "aws_route53_record" "scale_to_zero_frontdoor" {
  for_each = var.scale_to_zero_cutover_enabled ? local.scale_to_zero_hosts : toset([])

  allow_overwrite = true
  zone_id         = data.aws_route53_zone.demo.zone_id
  name            = each.key
  type            = "A"

  alias {
    name                   = aws_cloudfront_distribution.scale_to_zero.domain_name
    zone_id                = aws_cloudfront_distribution.scale_to_zero.hosted_zone_id
    evaluate_target_health = false
  }
}

resource "aws_lambda_function" "scale_to_zero_idle_stop" {
  function_name    = local.scale_to_zero_lambdas.idle_stop.name
  role             = aws_iam_role.scale_to_zero["idle_stop"].arn
  handler          = "index.handler"
  runtime          = "python3.12"
  timeout          = 15
  filename         = data.archive_file.scale_to_zero["idle_stop"].output_path
  source_code_hash = data.archive_file.scale_to_zero["idle_stop"].output_base64sha256

  environment {
    variables = {
      INSTANCE_ID     = aws_instance.node.id
      DISTRIBUTION_ID = aws_cloudfront_distribution.scale_to_zero.id
      IDLE_MINUTES    = "60"
    }
  }

  depends_on = [aws_iam_role_policy.scale_to_zero]
}

resource "aws_cloudwatch_event_rule" "scale_to_zero_idle" {
  name                = "otterworks-k3s-idle-stop"
  schedule_expression = "rate(5 minutes)"
  state               = var.scale_to_zero_cutover_enabled && var.scale_to_zero_idle_stop_enabled ? "ENABLED" : "DISABLED"
}

resource "aws_lambda_permission" "scale_to_zero_events" {
  statement_id  = "AllowIdleSchedule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.scale_to_zero_idle_stop.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.scale_to_zero_idle.arn
}

resource "aws_cloudwatch_event_target" "scale_to_zero_idle" {
  rule = aws_cloudwatch_event_rule.scale_to_zero_idle.name
  arn  = aws_lambda_function.scale_to_zero_idle_stop.arn

  depends_on = [aws_route53_record.scale_to_zero_frontdoor, aws_lambda_permission.scale_to_zero_events]
}

resource "aws_cloudwatch_metric_alarm" "scale_to_zero_idle" {
  alarm_name          = "otterworks-k3s-idle"
  alarm_description   = "No CloudFront requests to the OtterWorks k3s front door for 60 minutes"
  namespace           = "AWS/CloudFront"
  metric_name         = "Requests"
  statistic           = "Sum"
  comparison_operator = "LessThanOrEqualToThreshold"
  threshold           = 0
  evaluation_periods  = 12
  datapoints_to_alarm = 12
  period              = 300
  treat_missing_data  = "breaching"

  dimensions = {
    DistributionId = aws_cloudfront_distribution.scale_to_zero.id
    Region         = "Global"
  }
}
