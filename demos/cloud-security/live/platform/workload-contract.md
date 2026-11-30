# Reconciliation workload requirements

These are the access and connectivity requirements for reviewing this configuration. They describe intended behavior; they are not CloudTrail receipts or a record of deployment.

| Actor | Needs |
| --- | --- |
| CI | Update the export Lambda, start the reconciliation ECS task, and pass only the export, ingest and batch roles to their assigned services. Read the resulting deployment status. |
| Reconciliation | List the export prefix, then read and write the reconciliation objects inside that prefix. |
| Batch processing | Decrypt and generate data keys on the reconciliation key for the batch export. |
| Workload identities | Assume only their own IAM role from the designated service account, with the STS audience check. |
| Operations | Use audited device management for worker access. Use short MFA-backed sessions for emergency access. |
| Reporting | Assume a job role for the duration of the report. The retired reconciliation vendor no longer runs a job. |
| Export worker | Read one database secret, consume and acknowledge its queue, and write its own application logs. The application image must support secret retrieval before rotating the database credential. |
| Reconciliation connectivity | Worker to PostgreSQL and app to Redis. Direct Internet administration and database traffic are outside the requirement. |
| Data protection | Private encrypted exports, encrypted cache and ledger storage, TLS, and retained encrypted application and network logs. |
