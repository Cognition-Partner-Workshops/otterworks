# Payment reconciliation platform

The production topology connects a reconciliation worker and cache, a PostgreSQL ledger, and the export task. The workspace contains three modules: IAM for the workload and deploy identities, network for the traffic paths, and encryption for the ledger, queues and exports.

The review configuration uses documentation-only account and resource identifiers. Exercise the whole graph on a VM with the mock-provider plan in the production root:

```sh
terraform -chdir=environments/prod init -backend=false
terraform -chdir=environments/prod validate
terraform -chdir=environments/prod test
```

The mock plan tests Terraform wiring without demonstrating AWS reachability, policy effectiveness, encryption or a production deployment.
