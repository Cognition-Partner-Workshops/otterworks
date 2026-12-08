# KAN-260 upload readiness

This root owns a temporary upload bucket, its S3 → SQS → Lambda pipeline,
the DLQ and alarm, and the file-service role trusted by the EKS OIDC provider for
the exact `upload_tenants` allowlist. It reads the four file table names from the
main stack state. It does not manage the shared bucket, eventing, tables, or roles.

Run `make test` with Python 3.12 and pytest; the tests mock both AWS clients.
Bind the organization secrets `CW_ENGINEER_ROLE_ARN` and `CW_OBSERVER_ROLE_ARN`
in the exec environment using references `secret:org:CW_ENGINEER_ROLE_ARN` and
`secret:org:CW_OBSERVER_ROLE_ARN`, respectively. With the engineer role, run
`terraform init` and `make validate`, then:

```bash
TF_VAR_engineer_role_arn="$CW_ENGINEER_ROLE_ARN" \
  TF_VAR_observer_role_arn="$CW_OBSERVER_ROLE_ARN" \
  terraform plan -out=.terraform/run.tfplan
terraform apply .terraform/run.tfplan
```

`make plan` and `make destroy` also forward these bindings. Do not commit
the role ARN values or saved plans.

State:
`s3://otterworks-terraform-state/otterworks/upload-readiness/lp-20261208-ur.tfstate`.
Use `terraform output` to read the dedicated bucket, URLs and role ARNs.

## Authorize another upload preview

`ur260-infra` and the `ur260` product-review preview are enabled by default. To enable the integration preview,
append its exact tenant ID to the list in the plan (for example,
`-var='upload_tenants=["ur260-infra","ur260-integration"]'`), review and apply
that plan, then add its own `infrastructure/helm/tenant-values/<id>/eventing.env`
and `file-service.yaml` using `ur260-infra` as a template. Keep the full list in
every subsequent plan for this run; removing a tenant revokes its trust.
Only add tenants wired to this run's bucket and role, not API or web previews
that leave uploads on their existing infrastructure.

## Switch an existing tenant to this bucket

file-service records each new upload's bucket (`s3_bucket` on the metadata
item) and restarts whenever its config changes. An upload with no recorded
bucket that is missing from the current bucket is read and deleted from
`S3_LEGACY_BUCKET` using `S3_LEGACY_ROLE_ARN`, assumed with the pod's own IRSA
token. The run's role gets no grant on the old bucket, so the tenant keeps
exactly the access it had before the switch.

Before upgrading file-service, `deploy-tenant.sh` runs the new image once as
the tenant's `file-service` service account with `--check-legacy-bucket`. It
assumes the legacy role and checks the old bucket. If that fails, the deploy
stops before the Deployment changes, so the running pod keeps its old config
and no upload lands in the new bucket. This needs no IAM read access for the
runner, so it works from the dashboard. After the upgrade the deploy waits for the
new pod to roll out and fails, so the dashboard shows an error, if it never
becomes ready. Until then the old pod keeps serving the old bucket, so a failed
cutover loses no uploads; redeploy to retry. A running file-service repeats the
check at startup and only logs the result, so it keeps serving the current
bucket if the old one later goes away.

To retire a legacy bucket: copy its remaining `files/` objects to the current
bucket (keys are unchanged), then set `S3_LEGACY_BUCKET=""` in `eventing.env`
and redeploy. Only after that remove the tenant from the old run's
`upload_tenants` or destroy the old run. If the bucket goes away first, current
uploads keep working, older uploads return a storage error, and the next deploy
fails until `S3_LEGACY_BUCKET` is cleared.

- From the shared bucket: `deploy-tenant.sh` sets both to the shared bucket and
  shared file-service role when `eventing.env` changes `S3_FILE_BUCKET`.
- From another readiness run: set `S3_LEGACY_BUCKET` and `S3_LEGACY_ROLE_ARN` in
  `eventing.env` to the old run's bucket and file-service role, and keep the
  tenant in the old run's `upload_tenants` until its uploads are moved. The old
  bucket policy only admits the old run's role.
- A tenant created on this bucket (such as `ur260`) sets `S3_LEGACY_BUCKET=""`.

IRSA matches the full file-service service-account subject and the STS audience,
not a namespace prefix. The bucket policy denies object operations and listings
for other principals even if their identity policy permits S3 access. The engineer
role is exempt for teardown. The observer is granted only `GetObject` (also used
by `HeadObject`) for known keys, not listings or writes.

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
