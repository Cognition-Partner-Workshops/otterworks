# Live cloud security estate

Run `CSEC_20261129L` uses synthetic data in AWS account `599083837640`, region `us-east-1`. The run tags are `run_token=CSEC_20261129L` and `Expires=2026-12-02T17:00:00Z`.

## Session access

From the repository root, set `DEVIN_SESSION_ID` if the session environment does not provide the 32-character session ID. Use `cloud-guard` in place of `engineer` for a Cloud Guard session.

```bash
source demos/cloud-security/live/aws-oidc.sh engineer &&
  aws sts get-caller-identity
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
