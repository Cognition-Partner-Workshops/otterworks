# Network fixture database access

Removes the maintenance workload's PostgreSQL ingress from the private fixture database. The application workload keeps its ingress, and TLS stays enforced by the fixture's parameter group. Nothing else in the fixture changes, and the fixture owner keeps teardown.

| Source | Database ingress before | After |
| --- | --- | --- |
| Application workload | TCP 5432 from its security group | Unchanged |
| Maintenance workload | TCP 5432 from its security group | Removed |

Names, rule IDs and the account are supplied at run time and never committed.

## Apply

```bash
root=demos/cloud-security/live/estate/database-access
export TF_VAR_account_id=<sandbox account> TF_VAR_name_prefix=<fixture name prefix> \
  TF_VAR_fixture_tags='{run_token="<run>",Expires="<expiry>",CsecFixture="network"}' \
  TF_VAR_application_ingress_rule_id=<app rule> TF_VAR_maintenance_ingress_rule_id=<maint rule>
source <(cloudworker/assume.sh engineer devin-<session id>)
terraform -chdir=$root init && terraform -chdir=$root test

# 1. On the first commit (maintenance.tf present): adopt both rules unchanged.
terraform -chdir=$root plan -out=baseline.tfplan
terraform -chdir=$root show -json baseline.tfplan > baseline.json && $root/plan-check.sh baseline.json baseline
terraform -chdir=$root apply baseline.tfplan

# 2. On this branch head (maintenance.tf removed): delete only the maintenance rule.
terraform -chdir=$root plan -out=revoke.tfplan
terraform -chdir=$root show -json revoke.tfplan > revoke.json && $root/plan-check.sh revoke.json revoke
terraform -chdir=$root apply revoke.tfplan

# 3. Confirm no drift, then hand the application rule back to the fixture owner.
terraform -chdir=$root plan -detailed-exitcode
terraform -chdir=$root state rm aws_vpc_security_group_ingress_rule.application_database
```

## Replay the checks

`verify.sh` re-runs the checks read-only and changes no access. It reads the database exposure and ingress sources with the observer role, invokes each workload's existing probe once with the engineer role, and prints a masked table. It exits non-zero if any check differs from the expected post-change state.

```bash
NAME_PREFIX=<fixture name prefix> $root/verify.sh devin-<session id>
```

The pre-change state can't be replayed without restoring maintenance access. Its results come from the session that applied the change.

## Rollback

Restore `maintenance.tf` from the first commit of this change without its `import` block and apply. Terraform recreates one ingress rule on the database security group for TCP 5432 from the maintenance security group, with the same tags. Re-run both probes; both should return `ok: true`.

## Limits

State is local to the applying session and is emptied after the change, so the fixture owner's teardown is unaffected. The probes prove one synthetic read over TLS from each workload, not production traffic.
