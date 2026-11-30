# Instance role: SSM for shell access (no SSH key pair), the CloudWatch agent
# for log shipping, and read access to the artifact object in the run's bucket.

data "aws_iam_policy_document" "instance_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.${data.aws_partition.current.dns_suffix}"]
    }
  }
}

resource "aws_iam_role" "instance" {
  name               = "${local.name}-instance"
  assume_role_policy = data.aws_iam_policy_document.instance_assume.json
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.instance.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy_attachment" "cloudwatch_agent" {
  role       = aws_iam_role.instance.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/CloudWatchAgentServerPolicy"
}

data "aws_iam_policy_document" "read_artifacts" {
  statement {
    effect    = "Allow"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.artifacts.arn}/*"]
  }

  statement {
    effect    = "Allow"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.artifacts.arn]
  }
}

resource "aws_iam_role_policy" "read_artifacts" {
  name   = "read-artifacts"
  role   = aws_iam_role.instance.id
  policy = data.aws_iam_policy_document.read_artifacts.json
}

resource "aws_iam_instance_profile" "this" {
  name = "${local.name}-instance"
  role = aws_iam_role.instance.name
}

resource "aws_iam_role_policy" "read_database" {
  count = var.private ? 1 : 0
  name  = "read-run-database"
  role  = aws_iam_role.instance.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "secretsmanager:GetSecretValue", Resource = local.private_ec2.db_secret }]
  })
}

data "aws_iam_role" "builder" {
  count = var.private && var.attach_builder_policy ? 1 : 0
  name  = "devin-cw-builder"
}

resource "aws_iam_policy" "ssm_tunnel" {
  count = var.private ? 1 : 0
  name  = "${local.name}-tunnel"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = "ssm:StartSession"
      Resource = [
        aws_instance.this.arn,
        "arn:${data.aws_partition.current.partition}:ssm:${var.region}::document/AWS-StartPortForwardingSessionToRemoteHost",
      ]
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ssm_tunnel" {
  count      = var.private && var.attach_builder_policy ? 1 : 0
  role       = data.aws_iam_role.builder[0].name
  policy_arn = aws_iam_policy.ssm_tunnel[0].arn
}
