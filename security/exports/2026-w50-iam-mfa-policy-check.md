# Offline IAM MFA enforcement policy verification

allowed_passed: 9, allowed_failed: 0, denied_passed: 6, denied_failed: 0

| Category | Action | MFA present | Expected | Actual | Passed |
| --- | --- | --- | --- | --- | --- |
| deny-no-mfa | ec2:RunInstances | False | deny | deny | True |
| deny-no-mfa | s3:DeleteBucket | False | deny | deny | True |
| deny-no-mfa | eks:UpdateClusterConfig | False | deny | deny | True |
| deny-no-mfa | iam:CreateUser | False | deny | deny | True |
| deny-no-mfa | iam:CreateAccessKey | False | deny | deny | True |
| deny-no-mfa | iam:DeactivateMFADevice | False | deny | deny | True |
| approved-self-service-no-mfa | iam:CreateVirtualMFADevice | False | allow | allow | True |
| approved-self-service-no-mfa | iam:EnableMFADevice | False | allow | allow | True |
| approved-self-service-no-mfa | iam:ListMFADevices | False | allow | allow | True |
| approved-self-service-no-mfa | iam:ChangePassword | False | allow | allow | True |
| approved-self-service-no-mfa | sts:GetSessionToken | False | allow | allow | True |
| approved-admin-with-mfa | eks:UpdateClusterConfig | True | allow | allow | True |
| approved-admin-with-mfa | iam:CreateAccessKey | True | allow | allow | True |
| approved-admin-with-mfa | iam:DeleteAccessKey | True | allow | allow | True |
| approved-admin-with-mfa | iam:DeactivateMFADevice | True | allow | allow | True |
