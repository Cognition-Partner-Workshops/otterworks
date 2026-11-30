# KAN-260 upload readiness

This root owns a temporary upload bucket, its S3 → SQS → Lambda pipeline,
the DLQ and alarm, and the file-service role trusted by the EKS OIDC provider for
`otterworks-ur260*` namespaces. It reads the four file table names from the
main stack state. It does not manage the shared bucket, eventing, tables, or roles.

Run `make test` with Python 3.12 and pytest; the tests mock both AWS clients.
Using the engineer role, run `terraform init`, `make validate`, then
`terraform plan -out=.terraform/run.tfplan` and
`terraform apply .terraform/run.tfplan`. State:
`s3://otterworks-terraform-state/otterworks/upload-readiness/lp-20261130-ur.tfstate`.
Use `terraform output` to read the dedicated bucket, URLs and role ARNs.

The golden file-service writes metadata after S3, so the first attempt may retry
if it beats the metadata write. The readiness-aware file service writes the
`processing` item first in external mode. The consumer only updates an item
whose `s3_key` matches the notification; every attempt logs a file ID, receive
count and outcome. After five unsuccessful receives, SQS moves the message to
the DLQ. If a matching metadata item is present and not ready on the fifth
attempt, Lambda sets `failed` with reason `processing failed after retries`.

## Verify a failed event

From the repo root, bind the cloud-worker credentials and use the engineer role
for the synthetic send to the dedicated queue. This references a nonexistent
object and never creates a file metadata item.

```bash
# Use your own Devin session ID.
session_id="devin-<your-session-id>"
source <(cloudworker/assume.sh engineer "$session_id")
aws sts get-caller-identity --query Arn --output text
root=infrastructure/terraform/upload-readiness
bucket=$(terraform -chdir="$root" output -raw upload_bucket)
queue_url=$(terraform -chdir="$root" output -raw queue_url)
dlq_url=$(terraform -chdir="$root" output -raw dlq_url)
log_group=$(terraform -chdir="$root" output -raw log_group)
file_id=$(python3 -c 'from uuid import uuid4; print(uuid4())')
key="files/ur260-dlq-test/$file_id"
body=$(jq -nc --arg bucket "$bucket" --arg key "$key" \
  '{Records:[{eventSource:"aws:s3",eventName:"ObjectCreated:Put",
              s3:{bucket:{name:$bucket},object:{key:$key}}}]}')
aws sqs send-message --region us-east-1 --queue-url "$queue_url" --message-body "$body"
printf 'Synthetic file id: %s\n' "$file_id"
```

After roughly three minutes, use read access to verify log receives 1–5 and a
nonzero DLQ depth. The approximate count can lag; match the synthetic key in
the DLQ body to verify arrival. Use the engineer role to peek at the dedicated
DLQ without deleting or redriving the evidence.

```bash
source <(cloudworker/assume.sh observer "$session_id")
aws logs filter-log-events --region us-east-1 --log-group-name "$log_group" \
  --filter-pattern "\"$file_id\"" --query 'events[].message' --output text
aws sqs get-queue-attributes --region us-east-1 --queue-url "$dlq_url" \
  --attribute-names ApproximateNumberOfMessages
source <(cloudworker/assume.sh engineer "$session_id")
aws sqs receive-message --region us-east-1 --queue-url "$dlq_url" \
  --visibility-timeout 0 --wait-time-seconds 10 --query 'Messages[].Body' --output text
```

An S3 HEAD for a missing key can return 403 instead of 404 when the Lambda role
lacks `s3:ListBucket`; both take the retry path. Confirm a normal synthetic
preview upload separately: match its file ID in the bucket, Lambda logs and the
file metadata item (expect `status=ready` and `processed_by=lambda`).

Preserve this stack for the integration preview. When the integration worker has
recorded evidence, `make destroy` removes only this run's Terraform resources.
