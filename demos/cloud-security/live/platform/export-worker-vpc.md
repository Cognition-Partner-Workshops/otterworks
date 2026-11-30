# Export worker VPC review (G1)

Use #3515 at `2de86aff334a6f06632d3b66b3362009edece1c3` as the baseline: it makes the database private and preserves the reconciliation worker's PostgreSQL access, but does not attach the export Lambda to the VPC or provide Secrets Manager, SQS, or CloudWatch Logs endpoints. Neither does the base branch. Compare that revision with the same revision plus G1. For both trees, initialize the production root with `terraform init -backend=false`, then run the same evaluator from this change (Python 3.10+ with PyYAML and Terraform 1.14):

```sh
python demos/cloud-security/network/export_worker_matrix.py <initialized-prod-root> --output <report-stem>
```

The before run should fail the Lambda's four allowed paths, to PostgreSQL and the three service endpoints; the candidate should pass all five allowed and twelve denied assertions. The evaluator reads mock Terraform plans and checks both security-group directions, the Lambda's isolated subnet associations, and private DNS for each endpoint. #3515's database-side ACL admits VPC TCP/5432 and VPC ephemeral return traffic. This is configuration evidence, not a real connection test; AWS and kind checks are not run. The ledger remains amber pending runtime verification.

**Rollout:** #3515 privatizes the database. Secrets Manager, SQS, and CloudWatch Logs share a dedicated endpoint security group that accepts TCP/443 only from the export Lambda. The endpoints provide network paths, not IAM grants. #3547 scopes `GetSecretValue` to the supplied application secret in IAM; the endpoint has no separate per-secret policy because that input belongs to #3547 and is absent from the standalone root. Coordinate with #3513 to remove the preexisting administrator grant, and verify the image, same-region secret retrieval, queue processing, and log delivery before rollout.

**Rollback:** Revert G1 before rollout. After rollout, pause export processing and preserve queued work before removing endpoints the image uses; do not revert to a plaintext password. To roll back only SQS and CloudWatch Logs, remove those two endpoints and retain the shared endpoint security group and rules for Secrets Manager. For a full G1 rollback, detach the Lambda from the VPC, remove all three endpoints, then remove the endpoint rules, security group, and subnets. Retain the Lambda's ENI permissions until its old interfaces are cleaned up. Keep the database private throughout.
