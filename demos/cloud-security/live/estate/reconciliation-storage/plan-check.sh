#!/usr/bin/env bash
# Validate a saved plan against fixture ownership before it is applied.
#   plan-check.sh <plan.json> create|update|destroy
set -euo pipefail
plan=${1:?plan json}; mode=${2:?create|update|destroy}
jq -e --arg mode "$mode" --arg prefix lp-csec-20261130t-storage-recon- \
  --arg run "${RUN_TOKEN:-CSEC_20261130T}" --argjson now "$(date -u +%s)" '
  def allowed($rc):
    if $mode == "create" then $rc.change.actions == ["create"]
    elif $mode == "update" then ($rc.change.actions == ["create"] or $rc.change.actions == ["no-op"]
      or ($rc.change.actions == ["update"] and ($rc.type | IN("aws_s3_bucket_server_side_encryption_configuration", "aws_s3_bucket_policy"))))
    else $rc.change.actions == ["delete"] end;
  def obj($rc): if $mode == "destroy" then $rc.change.before else $rc.change.after end;
  (.configuration.root_module.resources // [] | map({(.address): (.expressions.bucket.references // [])}) | add) as $refs
  | def owned($rc; $o):
    ([$o.bucket, $o.name, $o.description, ($o.tags_all // {}).Name] | map(select(. != null))
      | length > 0 and all(ltrimstr("alias/") | startswith($prefix)))
    or ($o.bucket == null and ($refs[$rc.address] // [] | index("aws_s3_bucket.exports.id") != null));
  def tagged($o):
    ($o | has("tags_all") | not) or ($o.tags_all.run_token == $run and $o.tags_all.CsecFixture == "storage"
      and (($o.tags_all.Expires | fromdateiso8601) as $e | $e > $now and $e <= $now + 86400));
  [.resource_changes[] | select(.mode == "managed")] as $rcs
  | [$rcs[] | select((.address | startswith("module.")) or (allowed(.) | not) or ((.change.actions != ["no-op"])
      and ((owned(.; obj(.)) | not) or (tagged(obj(.)) | not)))) | .address + " " + (.change.actions | join(","))] as $bad
  | ($rcs | map(.change.actions | join(",")) | group_by(.) | map({(.[0]): length}) | add) as $counts
  | if ($bad | length) == 0 then "plan-check: ok \($mode) \($counts)" else error("plan-check: FAIL \($bad)") end
' "$plan"
