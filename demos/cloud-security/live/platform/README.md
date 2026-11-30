# Payment reconciliation platform

The production topology connects a reconciliation worker and cache, a PostgreSQL ledger, and the export task. The workspace contains three modules: IAM for the workload and deploy identities, network for the traffic paths, and encryption for the ledger, queues and exports.

## RDS master credential cutover

Do not apply the managed master password change before #3547 has been rolled out and the export worker has been verified using a separate application login. The current export worker still uses the legacy password until that cutover. The database owner must also verify that authorized operators can use the RDS-managed secret before relying on it. RDS generates the new master password and rotates it through Secrets Manager; the export worker must not receive that master secret.

The change does not scrub older Terraform state versions or plans. Treat the old password as exposed and handle affected history under the retention policy. After the export worker migration, remove the unused legacy Terraform input separately.

Before apply, roll back by reverting the source change. After a cutover, prefer fixing access to the managed secret without disabling management. Disabling it requires supplying a new master password and removes the RDS-managed secret; reverting to the former Terraform password argument would put the new password back in state. Do not reuse the retired password or restore it to the export worker.

## Offline validation

The review configuration uses documentation-only account and resource identifiers. Exercise the whole graph on a VM with the mock-provider plan in the production root:

```sh
terraform -chdir=environments/prod init -backend=false
terraform -chdir=environments/prod validate
terraform -chdir=environments/prod test
```

The mock plan tests Terraform wiring without demonstrating AWS reachability, policy effectiveness, encryption or a production deployment.
