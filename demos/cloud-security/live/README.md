# Live cloud security estate

Run `CSEC_20261129L` uses synthetic data in AWS account `599083837640`, region `us-east-1`. The run tags are `run_token=CSEC_20261129L` and `Expires=2026-12-02T17:00:00Z`.

## Session access

Follow the [AWS engineer skill](../../../.agents/skills/aws-engineer/SKILL.md) from the repository root. Set `DEVIN_SESSION_ID` to the 32-character session ID if the session environment does not provide it.

Use the observer role for reads and the engineer role for applies.

```bash
source <(cloudworker/assume.sh observer "devin-$DEVIN_SESSION_ID")
source <(cloudworker/assume.sh engineer "devin-$DEVIN_SESSION_ID")
```

For AWS console recordings, sign in as the read-only console user with `AWS_CONSOLE_SIGNIN_URL`, `AWS_CONSOLE_USERNAME`, and `AWS_CONSOLE_PASSWORD`.

Cloud Guard uses OIDC for the Bot identity. Open the console with the Bot role when recording its own AWS view.

```bash
source demos/cloud-security/live/aws-oidc.sh cloud-guard &&
  demos/cloud-security/live/console-url.sh --open
```

## Apply order and state

An AWS administrator applies the stacks in the order shown. Each stack uses an S3 lock file and a separate state key in the `otterworks-terraform-state` bucket.

| Stack | Resources | State key |
| --- | --- | --- |
| `bootstrap` | OIDC provider and scoped IAM roles | `csec-20261129l/bootstrap.tfstate` |
| `estate/network` | Private VPC, subnets and a security group | `csec-20261129l/network.tfstate` |
| `estate/iam` | Synthetic staging role and policy | `csec-20261129l/iam.tfstate` |
| `estate/image` | ECR repository for the document-service image | `csec-20261129l/image.tfstate` |
| `estate/rls` | Private Aurora PostgreSQL, Secrets Manager and synthetic seed data | `csec-20261129l/rls.tfstate` |

```bash
set -e
root=demos/cloud-security/live
for stack in bootstrap estate/network estate/iam estate/image estate/rls; do
  terraform -chdir="$root/$stack" init
  terraform -chdir="$root/$stack" validate
  terraform -chdir="$root/$stack" apply
done
```

### Enable and verify Aurora row isolation

After Terraform seeds a fresh estate, apply the RLS migration once, then verify it as both
tenant logins. From the repository root, use the engineer role and export:

- `CSEC_APP_ACCESS_KEY_ID`, `CSEC_APP_SECRET_ACCESS_KEY`, and `CSEC_APP_SESSION_TOKEN`:
  the corresponding temporary `AWS_*` credentials from Session access.
- `CSEC_APP_CLUSTER`: `cluster_arn` from the RLS stack's `postgres` output.
- `CSEC_APP_DB`: `cloud_control`.
- `CSEC_APP_MIGRATOR`, `CSEC_APP_TENANT_A`, and `CSEC_APP_TENANT_B`: the
  `fixture_migrator`, `tenant_a`, and `tenant_b` Secrets Manager ARN references from that
  output's `role_secrets` map. Do not print credentials or secret values.

```bash
python3 demos/cloud-security/rls/data_api_rls.py \
  --apply demos/cloud-security/rls/migrations/001_enable_rls.up.sql &&
python3 demos/cloud-security/rls/data_api_rls.py --check
```

Each tenant should see 10 own rows and no rows from the other tenant. The check also
verifies that tenant writes are denied.

## Teardown

After the recordings, an AWS administrator destroys the stacks from the repository root.

```bash
set -e
root=demos/cloud-security/live
for stack in estate/rls estate/image estate/iam estate/network bootstrap; do
  terraform -chdir="$root/$stack" init
  terraform -chdir="$root/$stack" destroy
done
```

After all destroys complete, remove the state object versions and delete markers under `csec-20261129l/` only. Run `demos/cloud-security/live/inventory.sh CSEC_20261129L` and save the empty inventory.
