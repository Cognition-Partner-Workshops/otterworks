resource "aws_iam_user" "reporting_job" {
  name = "${var.name}-reporting-job"
}

resource "aws_iam_access_key" "reporting_job" {
  user = aws_iam_user.reporting_job.name
}
