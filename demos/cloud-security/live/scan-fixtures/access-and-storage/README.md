# Reconciliation infrastructure review

This stack models a reconciliation worker's maintenance interface, export bucket, and cache disk. The storage policy calls for S3 Bucket Keys with SSE-KMS and encryption on every cache disk. The maintenance rule should admit only the operator network.

The review branch is not a deployment source. The network has no internet gateway or public addresses. Live storage checks use a separate, run-tagged stack with an empty disk, private bucket, and synthetic data only.
