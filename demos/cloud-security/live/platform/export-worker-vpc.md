# Export worker VPC review (G1)

Use #3515 at `2de86aff334a6f06632d3b66b3362009edece1c3` as the baseline: it makes the database private and preserves the reconciliation worker's PostgreSQL access, but does not attach the export Lambda to the VPC. Compare that revision with the same revision plus G1. For both trees, initialize the production root with `terraform init -backend=false`, then run the same evaluator from this change (Python 3.10+ with PyYAML and Terraform 1.14):

```sh
python demos/cloud-security/network/export_worker_matrix.py <initialized-prod-root> --output <report-stem>
```

The before run should fail only the export-to-PostgreSQL assertion; the candidate should pass both allowed and all five denied assertions. The evaluator reads mock Terraform plans and checks both security-group directions and the Lambda's isolated subnet associations. #3515's database-side ACL admits VPC TCP/5432 and VPC ephemeral return traffic. This is configuration evidence, not a real connection test; AWS and kind checks are not run, and VPC-provided DNS is not a PostgreSQL or internet route. The ledger remains amber pending runtime verification.

**Rollout:** The standalone G1 change does not privatize the database; #3515 owns that change. Terraform compatibility with #3547 does not prove application compatibility: its secret-reading image needs a separately reviewed private Secrets Manager path, which this database-only change deliberately does not add. Verify that path and the image's export dependencies before combining them in a rollout.

**Rollback:** Revert G1 before rollout. If the database is already private and rollback is needed, pause the export worker and preserve queued work before detaching the VPC configuration. Keep the database private and retain the Lambda's ENI permissions until the old interfaces can be cleaned up; do not restore public database access.
