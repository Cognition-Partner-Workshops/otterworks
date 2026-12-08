# Runbook: File Upload Failures

**Severity:** High

## Alert

`FileUploadHighErrorRate` -- fires when file-service 5xx rate exceeds 10% over a 1-minute window.

## Symptoms

- Users cannot upload files; the UI shows generic upload error messages.
- The Chaos Scenarios dashboard shows elevated error rates on the file-service panel.
- Application logs contain `NoSuchBucket` errors from the AWS S3 SDK.

## Investigation Steps

1. Confirm the error in file-service logs:
   ```
   kubectl logs -l app=file-service --tail=100 -n otterworks | grep -i "NoSuchBucket\|S3\|500"
   ```
2. Check whether the chaos flag `chaos:file-service:upload_s3_error` is set in Redis:
   ```
   redis-cli EXISTS chaos:file-service:upload_s3_error
   ```
3. File metadata lives in DynamoDB tables encrypted with the app KMS key `alias/otterworks-app-<env>`. A `KMSAccessDeniedException`, `KMSDisabledException` or `KMSInvalidStateException` in the logs means the key is disabled, pending deletion or its policy changed, not that S3 is broken:
   ```
   kubectl logs -l app=file-service --tail=200 -n otterworks | grep -i "KMS"
   aws kms describe-key --key-id alias/otterworks-app-dev --query 'KeyMetadata.[KeyState,Enabled]'
   ```

<!-- TODO: Complete investigation steps -->

## Resolution Steps

<!-- TODO -->

## Post-Incident

<!-- TODO -->
