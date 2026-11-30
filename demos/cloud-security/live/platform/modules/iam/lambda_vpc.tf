locals {
  lambda_eni_actions = [
    "ec2:CreateNetworkInterface",
    "ec2:DescribeNetworkInterfaces",
    "ec2:DescribeSubnets",
    "ec2:DeleteNetworkInterface",
    "ec2:AssignPrivateIpAddresses",
    "ec2:UnassignPrivateIpAddresses",
  ]
}

resource "aws_iam_role_policy" "lambda_vpc" {
  name = "export-worker-vpc"
  role = aws_iam_role.lambda.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = local.lambda_eni_actions
        Resource = "*"
      },
      {
        Effect   = "Deny"
        Action   = local.lambda_eni_actions
        Resource = "*"
        Condition = {
          Null = { "lambda:SourceFunctionArn" = "false" }
        }
      }
    ]
  })
}
