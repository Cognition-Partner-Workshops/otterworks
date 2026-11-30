# Reconciliation infrastructure review

The production example wires a reconciliation worker to a maintenance subnet with a public route. The worker uses the maintenance security group and the attached cache disk. The export bucket is classified as restricted because this workload handles payment reconciliations. Policy requires SSE-KMS with an S3 Bucket Key, an encrypted cache disk, and operator-only maintenance access.

This is a static review fixture and must never be applied. The root in `environments/prod` uses local state and rejects every real AWS account. Live storage evidence comes from a separate sandbox with synthetic data; it does not establish that anything in this example was deployed.
