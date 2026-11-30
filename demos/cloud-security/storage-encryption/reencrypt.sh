#!/usr/bin/env bash
set -euo pipefail

die() { printf '%s\n' "$*" >&2; exit 1; }

mode=${1:-}
case "$mode" in
  export|snapshot) ;;
  *) die "Usage: bash reencrypt.sh {export|snapshot} [--execute]" ;;
esac
case "${2:-}" in
  "") execute=false ;;
  --execute) execute=true ;;
  *) die "Only --execute enables AWS calls" ;;
esac
(( $# <= 2 )) || die "Unexpected arguments"

: "${AWS_REGION:?Set the sandbox AWS region}"
: "${RUN_TOKEN:?Set the run_token tag value}"
: "${EXPIRES:?Set the Expires tag value}"
export AWS_PAGER=""

aws_call() {
  if "$execute"; then
    aws --region "$AWS_REGION" "$@"
  else
    printf ' %q' aws --region "$AWS_REGION" "$@"
    printf '\n'
  fi
}

owned() {
  jq -e --arg run "$RUN_TOKEN" --arg expires "$EXPIRES" '
    any(.[]; .Key == "run_token" and .Value == $run) and
    any(.[]; .Key == "Expires" and .Value == $expires)
  ' >/dev/null || die "Run ownership tags do not match"
}

if [[ $mode == export ]]; then
  : "${EXPORT_BUCKET:?Set the existing export bucket}"
  : "${EXPORT_KEY:?Set the export object key}"
  : "${EXPORT_SHA256:?Set the known export SHA-256}"
  [[ $EXPORT_SHA256 =~ ^[0-9a-f]{64}$ ]] || die "Expected a lowercase SHA-256"

  object=(--bucket "$EXPORT_BUCKET" --key "$EXPORT_KEY")
  source=$(jq -nr --arg bucket "$EXPORT_BUCKET" --arg key "$EXPORT_KEY" '$bucket + "/" + ($key | @uri)')
  kms_args=()
  if [[ -n ${S3_KMS_KEY_ID:-} ]]; then
    kms_args=(--ssekms-key-id "$S3_KMS_KEY_ID")
  fi

  copy() {
    aws_call s3api copy-object "${object[@]}" --copy-source "$source" --copy-source-if-match "$1" \
      --metadata-directive COPY --tagging-directive COPY \
      --server-side-encryption aws:kms --bucket-key-enabled "${kms_args[@]}"
  }

  if ! "$execute"; then
    aws_call s3api get-bucket-tagging --bucket "$EXPORT_BUCKET" --query TagSet
    aws_call s3api get-object-tagging "${object[@]}" --query TagSet
    aws_call s3api get-object "${object[@]}" '<private-before-file>'
    copy '<before-etag>'
    aws_call s3api get-object "${object[@]}" '<private-after-file>'
    aws_call s3api get-object-tagging "${object[@]}" --query TagSet
    printf '%s\n' 'Would require ownership, the known SHA-256 before and after, and unchanged metadata and tags.'
    exit
  fi

  hash_matches() {
    local digest
    digest=$(sha256sum < "$1")
    [[ ${digest%% *} == "$EXPORT_SHA256" ]] || die "Export SHA-256 mismatch"
  }

  aws_call s3api get-bucket-tagging --bucket "$EXPORT_BUCKET" --query TagSet --output json | owned
  before_tags=$(aws_call s3api get-object-tagging "${object[@]}" --query TagSet --output json)
  owned <<< "$before_tags"
  scratch=$(mktemp -d)
  trap 'rm -rf -- "$scratch"' EXIT
  before=$(aws_call s3api get-object "${object[@]}" --output json "$scratch/before")
  hash_matches "$scratch/before"
  etag=$(jq -er '.ETag | select(length > 0)' <<< "$before")
  copy "$etag" >/dev/null
  after=$(aws_call s3api get-object "${object[@]}" --output json "$scratch/after")
  hash_matches "$scratch/after"
  jq -e --argjson before "$before" '
    .ServerSideEncryption == "aws:kms" and .BucketKeyEnabled == true and .Metadata == $before.Metadata
  ' <<< "$after" >/dev/null || die "Unexpected object encryption or metadata"
  after_tags=$(aws_call s3api get-object-tagging "${object[@]}" --query TagSet --output json)
  jq -e --argjson before "$before_tags" '
    sort_by(.Key) == ($before | sort_by(.Key))
  ' <<< "$after_tags" >/dev/null || die "Object tags changed"
  printf '%s\n' 'Verified: export SHA-256, metadata and tags preserved; SSE-KMS and Bucket Key active.'
else
  : "${CACHE_VOLUME_ID:?Set the original detached cache volume ID}"
  kms_key=${EBS_KMS_KEY_ID:-alias/aws/ebs}
  tags=$(jq -cn --arg run "$RUN_TOKEN" --arg expires "$EXPIRES" '
    [{ResourceType:"snapshot", Tags:[{Key:"run_token", Value:$run}, {Key:"Expires", Value:$expires}]}]
  ')
  describe_source() {
    aws_call ec2 describe-volumes --volume-ids "$CACHE_VOLUME_ID" --query 'Volumes[0]' --output json
  }
  create_snapshot() {
    aws_call ec2 create-snapshot --volume-id "$CACHE_VOLUME_ID" --tag-specifications "$tags" \
      --query SnapshotId --output text
  }
  copy_snapshot() {
    aws_call ec2 copy-snapshot --source-region "$AWS_REGION" --source-snapshot-id "$1" \
      --encrypted --kms-key-id "$kms_key" --tag-specifications "$tags" \
      --query SnapshotId --output text
  }
  describe_snapshot() {
    aws_call ec2 describe-snapshots --owner-ids self --snapshot-ids "$1" --query 'Snapshots[0]' --output json
  }

  if ! "$execute"; then
    describe_source
    create_snapshot
    aws_call ec2 wait snapshot-completed --snapshot-ids '<original-snapshot>'
    describe_snapshot '<original-snapshot>'
    copy_snapshot '<original-snapshot>'
    aws_call ec2 wait snapshot-completed --snapshot-ids '<encrypted-snapshot>'
    describe_snapshot '<encrypted-snapshot>'
    printf '%s\n' 'Would require ownership and verify the completed encrypted snapshot before handing off to Terraform.'
    exit
  fi

  volume=$(describe_source)
  jq '.Tags' <<< "$volume" | owned
  jq -e '.State == "available" and .Attachments == [] and .Encrypted == false' \
    <<< "$volume" >/dev/null || die "Source volume must be detached and unencrypted"
  size=$(jq -er '.Size' <<< "$volume")
  original=$(create_snapshot)
  printf 'Original snapshot (retain for rollback): %s\n' "$original" >&2
  aws_call ec2 wait snapshot-completed --snapshot-ids "$original"
  snapshot=$(describe_snapshot "$original")
  jq '.Tags' <<< "$snapshot" | owned
  jq -e --arg source "$CACHE_VOLUME_ID" --argjson size "$size" '
    .VolumeId == $source and .State == "completed" and .VolumeSize == $size
  ' <<< "$snapshot" >/dev/null || die "Original snapshot does not match source volume"

  encrypted=$(copy_snapshot "$original")
  printf 'Waiting for encrypted copy: %s\n' "$encrypted" >&2
  aws_call ec2 wait snapshot-completed --snapshot-ids "$encrypted"
  snapshot=$(describe_snapshot "$encrypted")
  jq '.Tags' <<< "$snapshot" | owned
  jq -e --argjson size "$size" '
    .Encrypted == true and .State == "completed" and .VolumeSize == $size and (.KmsKeyId | length > 0)
  ' <<< "$snapshot" >/dev/null || die "Snapshot copy is not encrypted, completed and the expected size"
  printf 'Verified encrypted_snapshot_id=%s\n' "$encrypted"
fi
