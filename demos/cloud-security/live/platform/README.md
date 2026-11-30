# Payment reconciliation platform

The production topology connects a reconciliation worker and cache, a PostgreSQL ledger, and the export task. The workspace contains three modules: IAM for the workload and deploy identities, network for the traffic paths, and encryption for the ledger, queues and exports.

The review configuration uses documentation-only account and resource identifiers. Exercise the whole graph on a VM with the mock-provider plan in the production root:

```sh
terraform -chdir=environments/prod init -backend=false
terraform -chdir=environments/prod validate
terraform -chdir=environments/prod test
```

The mock plan tests Terraform wiring without demonstrating AWS reachability, policy effectiveness, encryption or a production deployment.

## Export worker credential rollout — do not apply until verified

- The workload owner must set `worker_image_uri` to the compatible ECR image URI pinned to its verified `@sha256:…` digest. Do not reuse a mutable tag: Lambda resolves tags at deployment and does not update when the tag is repushed. The image must read `DB_SECRET_ARN`, call Secrets Manager `GetSecretValue` at runtime, and parse the secret's `SecretString` JSON as `{"username":"…","password":"…"}`. It must use that application login with `DB_HOST`, never log the credential, and must not fall back to `DB_PASSWORD`. `QUEUE_URL` is unchanged. The example image is a placeholder; this repository does not verify that an image implements this contract.
- Supply the complete `db_secret_arn` as a deployment input (including the generated suffix). DB/platform owners must provision and populate it outside Terraform in the Lambda's AWS account and region, using the AWS-managed Secrets Manager key (`aws/secretsmanager`). Use a least-privilege PostgreSQL application login, not the RDS master. Customer-managed KMS keys require a separately reviewed, narrowly scoped decrypt grant and are out of scope.
- Verify the image pull, database login, queue consumption/acknowledgement and log writes under the effective role before cutover. Coordinate with #3513 to remove the existing AdministratorAccess attachment; the new inline grant does not restrict that attachment. Existing security groups, Lambda VPC routing to a private database, and TLS compatibility if `database_force_ssl` is enabled are separate prerequisites. Coordinate rotation of the old exposed credential and retirement of affected historical Lambda configurations and protected state versions under the retention policy. The current RDS master input and its state handling are unchanged.
- Roll back only by setting `worker_image_uri` to a previously verified secret-reading image's digest-pinned URI and using a matching compatible app credential reference. Keep the exact-resource IAM grant matched to that reference. If none is available, pause export processing and preserve the queue while repairing the image or credential. Do not revert to an image or configuration that sends a plaintext password in the environment.
