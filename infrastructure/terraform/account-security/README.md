# OtterWorks account security

This Terraform root manages GuardDuty detectors in `us-east-1` (the OtterWorks
platform region) and `us-east-2` (the CloudTrail home region). Each detector
monitors the entire account in its region; OtterWorks tags do not limit
monitoring to OtterWorks resources. The detectors use AWS defaults for optional
protection plans, which may incur charges. Updated findings are published every
15 minutes. This root does not change CloudTrail.

The detectors are independent of app and platform teardown and share a state key
(`otterworks/account-security/terraform.tfstate`). Set `TF_VAR_aws_account_id`
to the approved OtterWorks account ID before planning. If a detector already
exists, reconcile it with this state before applying: AWS allows only one
detector per account per region.

```bash
cd infrastructure/terraform/account-security
terraform init -backend=false
terraform validate
terraform test
```

The tests use a mocked AWS provider and do not contact AWS.
