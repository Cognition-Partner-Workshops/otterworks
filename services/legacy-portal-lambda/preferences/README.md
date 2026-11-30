# Legacy portal preferences on Lambda

The handler ports the Java portal's preference defaults and validated updates to Java 21 on Lambda. It reads and upserts `user_preferences.user_preference` through the RDS Data API. The shaded artifact accepts both HTTP API v2 and REST proxy events; the existing HTTP API is not enabled or reconfigured by this module.

```sh
mvn -B -f services/legacy-portal-lambda/preferences/pom.xml package
```

The preferences wiring in `infrastructure/terraform/legacy-portal-serverless` is opt-in. With `deploy_preferences_lambda=false` and no entry for preferences in `contexts`, the root does not create a preferences function, alias, or private REST API. For a private run, enable the module only after the Java baseline has been captured and the Lambda database has been created and seeded:

- Set `private=true` and `attach_builder_policy=false`. Leave preferences out of `contexts` so the placeholder is not created.
- Confirm the deployment region already has a REST API Gateway account-level CloudWatch Logs role (`cloudWatchRoleArn` from `aws apigateway get-account`). The private stage needs it for access logging; this module does not change the shared account setting.
- Set `deploy_preferences_lambda=true`, `preferences_jar_path` to the absolute path of `target/preferences.jar`, and `preferences_database_name` to the seeded database name. It must differ from the Java database in the run's cluster.
- From the matching Java EC2 run, make SigV4 requests using its instance role to the `preferences_private_api.url` output. The API's `parity` stage accepts only the run's execute-api VPC endpoint and the EC2 run role. Both known paths and the greedy fallback invoke the preferences `live` alias. Use the access-log group from the same output to correlate request IDs with the stage, resource and status.

To return the Lambda preferences table to the empty fixture state, run `make lp-reset RUN=<token> CTX=preferences`. This truncates only `user_preferences.user_preference` in the dedicated database recorded in `preferences_private_api.database_name`. It refuses to reset a private run without that output or if the database matches the Java baseline. Do not use this command to restore a non-empty fixture.

Private runs skip the builder policy attachment. The reset caller must already have separately granted `rds-data:ExecuteStatement` on the run's Aurora cluster and `secretsmanager:GetSecretValue` on its database secret. The credentials in that secret must permit `TRUNCATE` and `SELECT` on the Lambda preferences table.

The existing private EC2 root consumes network and Aurora outputs from serverless Terraform state. A Java-first run without any serverless foundation requires different shared EC2 wiring.

## Replay corpus

The [checked-in request corpus](../../legacy-portal/parity/requests.json) has 95 cases, including 20 with `context == "preferences"` (9 PUT requests). Its SHA-256 is recorded in [SHA256SUMS](../../legacy-portal/parity/SHA256SUMS).

The earlier 506-case rehearsal artifacts linked in PR #3487 report a different input SHA-256 (`71566aeee129e4c73d77e684c0f247e9d162d25db97e4ad4af9efedd939ea903`). That input and its generator are not checked in, so the rehearsal totals are not results for the repository corpus.
