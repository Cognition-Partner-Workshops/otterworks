# Reconciliation Exports and Scratch Storage Encryption

This Terraform configuration models and verifies moving private reconciliation exports and detached scratch storage onto a rotating customer-managed KMS key with restricted direct key access.

## Runtime Configuration

Supply the sandbox account ID, approved run ownership label, expiration timestamp, resource prefix, and remote state key at runtime via `-backend-config` and `-var` arguments; do not hard-code environment identifiers in source files.

## Offline Validation

```sh
terraform fmt -check -recursive .
terraform init -backend=false -input=false
terraform validate
terraform test
```

## Two-Phase Sandbox Verification

1. **Baseline (`enable_customer_managed_keys=false`)**: provisions a private reconciliation exports bucket with SSE-S3 (`AES256`, Bucket Key disabled) and an unencrypted detached scratch EBS volume.
2. **Customer-managed encryption (`enable_customer_managed_keys=true`)**: provisions a rotating KMS key whose policy denies direct cryptographic calls outside S3 and EC2, moves the private exports bucket to SSE-KMS with S3 Bucket Key enabled, and builds the encrypted EBS snapshot-copy and replacement detached volume lineage.

## Scope & Limitations

- Verifies detached scratch-volume encryption lineage (`baseline volume -> source snapshot -> encrypted snapshot copy -> encrypted volume`) and synthetic export byte integrity across re-encryption.
- Does **not** prove an application cutover or live worker volume re-attachment.
- Destroying the stack removes the bucket, volumes, and snapshots immediately and schedules the KMS key for deletion after the configured pending-deletion window.
