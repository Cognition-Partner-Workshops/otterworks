# Reconciliation storage KMS fixture (`CSEC_20261130T`)

Disposable sandbox fixture for the reconciliation export and cache KMS control. It holds one synthetic export object and a 1 GiB detached scratch volume. Nothing is attached to an application, and no account default, credential or shared resource is changed.

Every resource is named `lp-csec-20261130t-storage-recon-*` and tagged `run_token=CSEC_20261130T` (the run label shared by the IAM and network fixtures of this series), `Expires` (within 24 hours) and `CsecFixture=storage`. State key: `csec-20261130t/reconciliation-storage.tfstate`.

| `kms_enabled` | Export bucket | Cache |
| --- | --- | --- |
| `false` (starting state) | Private, SSE-S3, Bucket Key off | Unencrypted scratch volume and its snapshot |
| `true` (target) | SSE-KMS with a rotating run key and Bucket Key on; PutObject naming SSE-S3 or another key is denied; non-TLS denied | Snapshot copied to an encrypted snapshot with a rotating EC2-only key, restored to an encrypted detached volume; originals kept for rollback |

Key policies give the account administration actions only. The export key can be used only through S3 for this bucket's encryption context; the cache key only through EC2, with grants limited to AWS resources.

## Files

| File | Purpose |
| --- | --- |
| `main.tf` | The stack. The account ID is passed at run time (`TF_VAR_account_id`), not committed. |
| `tests/storage.tftest.hcl` | Offline `terraform test` for both states with a mocked provider. |
| `preflight.sh` | Observer-role checks: sandbox account, one identical run label on the IAM and network fixtures, no existing fixture. |
| `plan-check.sh` | Rejects a saved plan that changes anything outside the fixture, deletes in a forward plan, or lacks the run tags and a 24-hour `Expires`. |
| `engineer-session-policy.json`, `scoped-engineer.sh` | Engineer role narrowed by a session policy to this bucket, fixture-named keys, volumes and snapshots, and this state key. |

## Apply

```bash
root=demos/cloud-security/live/estate/reconciliation-storage
export TF_VAR_account_id=<sandbox account> TF_VAR_expires=<RFC 3339, within 24h>
source <(cloudworker/assume.sh observer devin-<session id>) && $root/preflight.sh
source <($root/scoped-engineer.sh devin-<session id>)
terraform -chdir=$root init && terraform -chdir=$root test
terraform -chdir=$root plan -var kms_enabled=false -out=before.tfplan
terraform -chdir=$root show -json before.tfplan > before.json && $root/plan-check.sh before.json create
terraform -chdir=$root apply before.tfplan
# upload the synthetic export and record its SHA-256
terraform -chdir=$root plan -out=after.tfplan
terraform -chdir=$root show -json after.tfplan > after.json && $root/plan-check.sh after.json update
terraform -chdir=$root apply after.tfplan
```

The bucket default applies only to new writes, so re-encrypt the existing export in place and compare the downloaded SHA-256 with the recorded one:

```bash
aws s3api copy-object --bucket "$bucket" --key "$key" --copy-source "$bucket/$key" \
  --metadata-directive COPY --tagging-directive COPY \
  --server-side-encryption aws:kms --ssekms-key-id "$key_arn" --bucket-key-enabled
aws s3 cp "s3://$bucket/$key" - | sha256sum
```

## Rollback

While the key exists, copy the object back with `--server-side-encryption AES256`, then apply with `-var kms_enabled=false`. The original volume and snapshot are kept, so the cache needs no restore.

## Teardown

Plan with `-destroy`, check it with `plan-check.sh <plan.json> destroy`, and apply. Then confirm with the observer role that the bucket, each volume, snapshot and alias are absent by exact name or ID. The two KMS keys stay in `PendingDeletion` for the 7-day window and are reported separately.

## Limits

The scratch volume is empty and detached: the run proves encryption lineage, not an application cutover or data recovery. The integrity proof covers one synthetic object in an unversioned bucket.
