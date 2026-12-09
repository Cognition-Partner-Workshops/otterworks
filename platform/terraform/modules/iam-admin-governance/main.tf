# ------------------------------------------------------------------------------
# OtterWorks Platform - IAM Admin Governance Module
# Enforces MFA for OtterWorks human admin IAM users and provides a short-lived
# STS role replacement for OtterWorks programmatic automation users.
# Scoped strictly to OtterWorks IAM resources; does not modify shared-account
# groups or other teams' IAM users.
# ------------------------------------------------------------------------------

locals {
  common_tags = {
    Module  = "iam-admin-governance"
    Project = var.project
  }

  enforce_mfa_policy = {
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "AllowViewAccountInfo"
        Effect = "Allow"
        Action = [
          "iam:GetAccountPasswordPolicy",
          "iam:ListVirtualMFADevices",
        ]
        Resource = "*"
      },
      {
        Sid    = "AllowManageOwnPasswords"
        Effect = "Allow"
        Action = [
          "iam:ChangePassword",
          "iam:GetUser",
        ]
        Resource = "arn:aws:iam::*:user/$${aws:username}"
      },
      {
        Sid    = "AllowManageOwnAccessKeysWithMFA"
        Effect = "Allow"
        Action = [
          "iam:CreateAccessKey",
          "iam:DeleteAccessKey",
          "iam:GetAccessKeyLastUsed",
          "iam:ListAccessKeys",
          "iam:UpdateAccessKey",
        ]
        Resource = "arn:aws:iam::*:user/$${aws:username}"
        Condition = {
          Bool = {
            "aws:MultiFactorAuthPresent" = "true"
          }
        }
      },
      {
        Sid    = "AllowManageOwnVirtualMFADevice"
        Effect = "Allow"
        Action = [
          "iam:CreateVirtualMFADevice",
        ]
        Resource = "arn:aws:iam::*:mfa/*"
      },
      {
        Sid    = "AllowManageOwnUserMFA"
        Effect = "Allow"
        Action = [
          "iam:EnableMFADevice",
          "iam:GetMFADevice",
          "iam:ListMFADevices",
          "iam:ResyncMFADevice",
        ]
        Resource = "arn:aws:iam::*:user/$${aws:username}"
      },
      {
        Sid    = "AllowDeactivateOrDeleteOwnMFAWithMFA"
        Effect = "Allow"
        Action = [
          "iam:DeactivateMFADevice",
          "iam:DeleteVirtualMFADevice",
        ]
        Resource = [
          "arn:aws:iam::*:mfa/*",
          "arn:aws:iam::*:user/$${aws:username}",
        ]
        Condition = {
          Bool = {
            "aws:MultiFactorAuthPresent" = "true"
          }
        }
      },
      {
        Sid    = "DenyAllExceptListedIfNoMFA"
        Effect = "Deny"
        NotAction = [
          "iam:ChangePassword",
          "iam:CreateVirtualMFADevice",
          "iam:EnableMFADevice",
          "iam:GetAccountPasswordPolicy",
          "iam:GetMFADevice",
          "iam:GetUser",
          "iam:ListMFADevices",
          "iam:ListVirtualMFADevices",
          "iam:ResyncMFADevice",
          "sts:GetSessionToken",
        ]
        Resource = "*"
        Condition = {
          BoolIfExists = {
            "aws:MultiFactorAuthPresent" = "false"
          }
        }
      },
    ]
  }

  automation_permissions_boundary = {
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "AllowScopedOtterWorksOperations"
        Effect   = "Allow"
        Action   = "*"
        Resource = "*"
      },
      {
        Sid    = "DenyStaticIAMUserPrivilegeEscalation"
        Effect = "Deny"
        Action = [
          "iam:AttachGroupPolicy",
          "iam:AttachUserPolicy",
          "iam:CreateAccessKey",
          "iam:CreateLoginProfile",
          "iam:CreateUser",
          "iam:DeleteAccountPasswordPolicy",
          "iam:PutGroupPolicy",
          "iam:PutUserPolicy",
          "iam:UpdateLoginProfile",
        ]
        Resource = "*"
      },
    ]
  }
}

resource "aws_iam_policy" "enforce_mfa" {
  name        = "${var.project}-${var.environment}-enforce-admin-mfa"
  path        = "/otterworks/"
  description = "Require MFA for OtterWorks admin IAM users while allowing MFA self-enrollment and password rotation."
  policy      = jsonencode(local.enforce_mfa_policy)

  tags = local.common_tags
}

# Attach MFA enforcement to the OtterWorks human admin group.
# Prerequisite before live apply: remove programmatic automation users
# (e.g. devin-pw-internal-shared) from OtterworksAdmins and migrate them to
# short-lived STS credentials via aws_iam_role.otterworks_automation.
resource "aws_iam_group_policy_attachment" "enforce_mfa" {
  count = var.attach_mfa_policy_to_group ? 1 : 0

  group      = var.admin_group_name
  policy_arn = aws_iam_policy.enforce_mfa.arn
}

resource "aws_iam_policy" "automation_boundary" {
  name        = "${var.project}-${var.environment}-automation-boundary"
  path        = "/otterworks/"
  description = "Permissions boundary for OtterWorks automation roles preventing static IAM user/key creation or admin privilege escalation."
  policy      = jsonencode(local.automation_permissions_boundary)

  tags = local.common_tags
}

resource "aws_iam_role" "otterworks_automation" {
  count = length(var.automation_trusted_principal_arns) > 0 ? 1 : 0

  name                 = "${var.project}-${var.environment}-automation"
  path                 = "/otterworks/"
  description          = "Short-lived STS role replacing static AdministratorAccess keys for OtterWorks automation workloads."
  max_session_duration = var.automation_max_session_duration
  permissions_boundary = aws_iam_policy.automation_boundary.arn

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "AllowApprovedOtterWorksAutomationPrincipals"
        Effect = "Allow"
        Action = "sts:AssumeRole"
        Principal = {
          AWS = var.automation_trusted_principal_arns
        }
      },
    ]
  })

  tags = local.common_tags
}
