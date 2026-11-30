# User preferences Lambda

The Python 3.12 `handler.handler` entry point consumes HTTP API payloads
version 2.0. Terraform declares only `GET /api/preferences/{userId}` and
`PUT /api/preferences/{userId}`. Reads return defaults without inserting;
writes upsert one row through the RDS Data API with bound parameters.

From the repository root, with the parity harness's AWS requirements installed:

```sh
python3.12 -m unittest discover -s services/legacy-portal-lambda/preferences -v
zip -j preferences.zip services/legacy-portal-lambda/preferences/handler.py
```

The zip uses the runtime-provided Botocore. The function needs `AWS_REGION`,
`CLUSTER_ARN`, `SECRET_ARN` and `DB_NAME`; the secret's value is not passed to
the handler. The Dockerfile runs the same Python handler under the Lambda runtime
emulator for local integration testing.
