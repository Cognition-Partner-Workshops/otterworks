# Reconciliation storage encryption

This standalone Terraform module sets the default encryption of an **existing**
export bucket to SSE-KMS with an S3 Bucket Key. It creates an encrypted
replacement EBS cache volume from a completed encrypted snapshot copy. It does
not manage the bucket, existing objects, source volume, snapshots, or account
defaults. The sandbox review used AWS-managed KMS keys `aws/s3` and `aws/ebs`.

## What the sandbox review showed

| Resource | Before | After and evidence |
| --- | --- | --- |
| Export bucket and object | Default and object used SSE-S3 (`AES256`); no Bucket Key. | Both used SSE-KMS with a Bucket Key. The same object key returned 73 bytes before and after; downloaded bytes matched the known SHA-256 (`7119c72d5478…2c0e5d`, shortened here) and object tags were preserved. The bucket still contained one object. |
| Cache volume | Detached, unencrypted, 1 GiB `gp3`. | Original volume → completed source snapshot → completed encrypted snapshot copy → available, detached, encrypted replacement from that copy. Size, type and Availability Zone matched. EBS Direct API block listings showed zero written blocks on both snapshots. This verifies lineage and an empty cache fixture, not recovery of nonempty data. |

Account-level EBS encryption by default stayed **off**. The temporary export,
bucket, both volumes and both snapshots were removed after review. Direct S3 and
EC2 lookups confirmed absence even while the tag index still listed stale EC2
results.

## One-time migration for a new sandbox

1. Stop export writers and keep the source cache detached. Use the AWS CLI, Bash,
   and `jq`. Set `AWS_REGION`, `RUN_TOKEN`, and `EXPIRES` to the sandbox values.
   Set `CACHE_VOLUME_ID` for the snapshot phase; set `EXPORT_BUCKET`,
   `EXPORT_KEY`, and the independently known `EXPORT_SHA256` for the export
   phase. Use a single-copy eligible object (up to 5 GB).
2. Preview with `bash reencrypt.sh snapshot` and `bash reencrypt.sh export`.
   Both are dry-runs by default and make no AWS calls. Only add `--execute`
   after approval; the commands require matching `run_token` and `Expires`.
   The snapshot phase checks the detached source, creates the rollback snapshot
   and makes and verifies an encrypted copy using `EBS_KMS_KEY_ID` (defaults to
   `alias/aws/ebs`). Keep the reported IDs in a private operator record.
3. Pass the verified `encrypted_snapshot_id` and the original volume's zone,
   size and type to the module. By default, the replacement inherits the
   snapshot's key and the bucket uses `aws/s3`. For a different S3 key, set
   `s3_kms_key_id` and `S3_KMS_KEY_ID` to the same key. This repository does not
   wire or deploy the module.
4. Once the reviewed resource settings are in place, read back the bucket
   default with `s3api get-bucket-encryption`. Run the export phase to download
   and hash the object, copy it over itself with SSE-KMS and a Bucket Key, and
   confirm hash, metadata and tags on readback. The copy is conditional on the
   source ETag; keep writers stopped through verification.
5. Read back the replacement with `ec2 describe-volumes`: verify encryption,
   KMS key, source snapshot ID, and matching size, type and zone. For a nonempty
   cache, also verify data by reading the restored filesystem before cutover;
   lineage alone is not a content check.

## Rollback

Keep the original volume and original snapshot until readback is approved.
Restore the bucket default to SSE-S3 and re-copy the export with `AES256`
(preserving metadata and tags), then check the same SHA-256. For EBS, retain the
original volume or restore it from the original snapshot before deleting either
rollback source. Keep writers stopped through rollback and reconcile the
declared settings before any later deployment so it does not undo the rollback.
