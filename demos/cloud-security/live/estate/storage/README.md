# Reconciliation storage fixture (`CSEC_20261130T`)

Miniature, disposable fixture for the reconciliation export and cache KMS control. It holds one synthetic export and a 1 GiB detached scratch volume; nothing here is attached to an application.

Every resource is tagged `run_token=CSEC_20261130T`, `Expires`, and `CsecFixture=storage`, and named with `lp-csec-20261130t-storage-` where naming is supported. State key: `csec-20261130t/storage.tfstate`.

| `kms_enabled` | Export bucket | Cache |
| --- | --- | --- |
| `false` (starting state) | Private, SSE-S3, Bucket Key off | Unencrypted scratch volume and its snapshot |
| `true` (default) | SSE-KMS with a run key, Bucket Key on, writes with any other key denied | Snapshot copied to an encrypted snapshot with a run key, restored to an encrypted detached volume; originals kept for rollback |

Both keys rotate. The export key can only be used through S3 for this bucket; the cache key only through EC2.

## Apply

```bash
root=demos/cloud-security/live/estate/storage
terraform -chdir=$root init
terraform -chdir=$root test
terraform -chdir=$root plan -var kms_enabled=false -out=before.tfplan   # review: create-only, run-prefixed
terraform -chdir=$root apply before.tfplan
# upload the synthetic export, record its SHA-256
terraform -chdir=$root plan -out=after.tfplan                           # review: run-scoped creates, 2 in-place bucket updates
terraform -chdir=$root apply after.tfplan
```

The bucket default only covers new writes. Re-encrypt the existing export in place, then compare the downloaded SHA-256 with the recorded one:

```bash
aws s3api copy-object --bucket "$bucket" --key "$key" --copy-source "$bucket/$key" \
  --metadata-directive COPY --tagging-directive COPY \
  --server-side-encryption aws:kms --ssekms-key-id "$key_arn" --bucket-key-enabled
aws s3 cp "s3://$bucket/$key" - | sha256sum
```

## Rollback

Copy the object back with `--server-side-encryption AES256` while the key still exists, then apply with `-var kms_enabled=false`. The original unencrypted volume and snapshot are kept, so the cache rollback needs no restore.

## Teardown

`terraform -chdir=demos/cloud-security/live/estate/storage destroy`, then confirm `demos/cloud-security/live/inventory.sh CSEC_20261130T` lists nothing (KMS keys show as pending deletion for 7 days), and remove the state objects under `csec-20261130t/`.
