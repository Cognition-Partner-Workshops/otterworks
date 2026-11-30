# Announcements Lambda

This module serves `/api/announcements` and its item and publish routes. It also serves the
portal's health and Actuator routes, route-not-found responses and `/__lp_local/identity`.
The handler accepts both API Gateway HTTP payload v2 and REST proxy payload v1.

```sh
mvn -f services/legacy-portal-lambda/announcements/pom.xml verify
python3 -m unittest discover -s services/legacy-portal-lambda/announcements -p 'test_*.py'
```

The store uses parameterized RDS Data API calls. Published lists sort newest first, with
PostgreSQL tuple order breaking ties. Unfiltered lists use tuple order explicitly because
the reference's PostgreSQL heap scan is not ID-ordered after an update. A configured EventBridge
bus receives the announcement after a successful create or publish.

## Private replay stage

In the existing serverless Terraform root, set `private=true`,
`enable_announcements_private_api=true`, and set `contexts` to include
`announcements = { schema = "announcements", route_prefix = "/api/announcements" }`.
Continue to set `attach_builder_policy=false`. The flag defaults off and does not change the
HTTP API. The `announcements_private_api` output identifies the REST stage, access log group
and execute-api interface endpoint. Invoke the stage from the run VPC using SigV4. It invokes
the existing `live` Lambda alias; upload the shaded jar and publish its Java handler before
replay. REST access logging depends on the account already having an API Gateway CloudWatch
role configured for the region; this configuration does not create or modify that setting.

## Fixture replay

`replay.py` takes two endpoint URLs, the external requests and seed paths, and database DSNs
from `JAVA_DB_DSN` and `LAMBDA_DB_DSN`. Initialize both databases from the same seed first.
The runner refuses to send requests unless starting counts and SHA-256 checksums agree,
compares HTTP status and media type and normalized response bodies, and checks announcement
table state after every write case. It records API and write-state counts separately and
does not replay cases belonging to other services.
