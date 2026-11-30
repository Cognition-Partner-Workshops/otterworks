#!/usr/bin/env bash
# Reject a saved plan unless it is exactly the expected database-access change.
#   plan-check.sh <plan.json> baseline|revoke
#   baseline: the application and maintenance ingress rules are imported unchanged; nothing else.
#   revoke:   only the maintenance ingress rule is deleted; the application rule is unchanged.
set -euo pipefail
plan=${1:?plan json}; mode=${2:?baseline|revoke}
jq -e --arg mode "$mode" '
  [.resource_changes[] | select(.mode == "managed")] as $rcs
  | ($rcs | map({key: .address, value: .change.actions}) | from_entries) as $acts
  | ($rcs | map(select(.address == "aws_vpc_security_group_ingress_rule.application_database")) | .[0]) as $app
  | (if $mode == "baseline" then
       ($rcs | length) == 2
       and ($rcs | all(.change.actions == ["no-op"] and .change.importing != null))
     else
       ($rcs | length) == 2
       and $acts["aws_vpc_security_group_ingress_rule.application_database"] == ["no-op"]
       and $acts["aws_vpc_security_group_ingress_rule.maintenance_database"] == ["delete"]
       and ($rcs[] | select(.address == "aws_vpc_security_group_ingress_rule.maintenance_database")
            | .change.before.from_port == 5432 and .change.before.referenced_security_group_id != $app.change.before.referenced_security_group_id)
     end) as $ok
  | if $ok then "plan-check: ok \($mode) \($acts)" else error("plan-check: FAIL \($mode) \($acts)") end
' "$plan"
