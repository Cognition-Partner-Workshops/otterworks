# Export worker VPC review (G1)

Use #3515 at `2de86aff334a6f06632d3b66b3362009edece1c3` as the baseline: it makes the database private and preserves the reconciliation worker's PostgreSQL access, but does not attach the export Lambda to the VPC or provide a Secrets Manager endpoint. Neither does the base branch. Compare that revision with the same revision plus G1. For both trees, initialize the production root with `terraform init -backend=false`, then run the same evaluator from this change (Python 3.10+ with PyYAML and Terraform 1.14):

```sh
python demos/cloud-security/network/export_worker_matrix.py <initialized-prod-root> --output <report-stem>
```

The before run should fail the Lambda's two allowed paths, to PostgreSQL and Secrets Manager; the candidate should pass all three allowed and eight denied assertions. The evaluator reads mock Terraform plans and checks both security-group directions, the Lambda's isolated subnet associations, and private DNS wiring for the regional Secrets Manager endpoint. #3515's database-side ACL admits VPC TCP/5432 and VPC ephemeral return traffic. This is configuration evidence, not a real connection test; AWS and kind checks are not run. The ledger remains amber pending runtime verification.

**Rollout:** #3515 privatizes the database. The endpoint provides only the private network path needed by #3547; #3547 scopes `GetSecretValue` to the supplied application secret in IAM. The endpoint has no separate per-secret policy because that input belongs to #3547 and is absent from the standalone root. Coordinate with #3513 to remove the preexisting administrator grant, and verify the secret-reading image, same-region secret retrieval, and queue dependencies before rollout.

**Rollback:** Revert G1 before rollout. After rollout, pause export processing and preserve queued work before removing the private endpoint; do not revert to a plaintext password. For a full G1 rollback, detach the Lambda from the VPC before removing the endpoint, its security-group rules, and the subnets. Retain the Lambda's ENI permissions until its old interfaces are cleaned up. Keep the database private throughout.
