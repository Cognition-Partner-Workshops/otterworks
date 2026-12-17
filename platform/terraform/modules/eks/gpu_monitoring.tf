data "aws_iam_policy_document" "cloudwatch_observability_assume_role" {
  count = var.enable_gpu_monitoring ? 1 : 0

  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.eks.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${replace(aws_eks_cluster.main.identity[0].oidc[0].issuer, "https://", "")}:sub"
      values   = ["system:serviceaccount:amazon-cloudwatch:cloudwatch-agent"]
    }

    condition {
      test     = "StringEquals"
      variable = "${replace(aws_eks_cluster.main.identity[0].oidc[0].issuer, "https://", "")}:aud"
      values   = ["sts.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "cloudwatch_observability" {
  count = var.enable_gpu_monitoring ? 1 : 0

  name               = "${var.project}-cloudwatch-observability-${var.environment}"
  assume_role_policy = data.aws_iam_policy_document.cloudwatch_observability_assume_role[0].json

  tags = merge(local.common_tags, {
    Component = "cloudwatch-observability"
  })
}

resource "aws_iam_role_policy_attachment" "cloudwatch_observability" {
  count = var.enable_gpu_monitoring ? 1 : 0

  role       = aws_iam_role.cloudwatch_observability[0].name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/CloudWatchAgentServerPolicy"
}

resource "aws_eks_addon" "cloudwatch_observability" {
  count = var.enable_gpu_monitoring ? 1 : 0

  cluster_name             = aws_eks_cluster.main.name
  addon_name               = "amazon-cloudwatch-observability"
  addon_version            = "v8.0.1-eksbuild.1"
  service_account_role_arn = aws_iam_role.cloudwatch_observability[0].arn

  configuration_values = jsonencode({
    containerInsights     = { enabled = true }
    containerLogs         = { enabled = false }
    applicationSignals    = { enabled = false }
    otlp                  = { enabled = false }
    otelPrometheusMonitor = { enabled = false }
    otelContainerInsights = { enabled = false }
  })

  tags = merge(local.common_tags, {
    Component = "cloudwatch-observability"
  })

  depends_on = [
    aws_eks_node_group.default,
    aws_iam_role_policy_attachment.cloudwatch_observability,
  ]
}
