output "enforce_mfa_policy_arn" {
  description = "ARN of the OtterWorks admin MFA enforcement IAM policy"
  value       = aws_iam_policy.enforce_mfa.arn
}

output "automation_boundary_policy_arn" {
  description = "ARN of the permissions boundary for OtterWorks automation roles"
  value       = aws_iam_policy.automation_boundary.arn
}

output "otterworks_automation_role_arn" {
  description = "ARN of the short-lived OtterWorks automation role, if trusted principals are configured"
  value       = try(aws_iam_role.otterworks_automation[0].arn, null)
}
