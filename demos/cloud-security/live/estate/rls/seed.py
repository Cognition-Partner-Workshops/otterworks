import json
import os
from pathlib import Path
import re
import subprocess
from contextlib import contextmanager

CLUSTER = os.environ["CLUSTER_ARN"]
DATABASE = os.environ["DATABASE_NAME"]
MASTER = os.environ["MASTER_SECRET"]
ROLE_SECRETS = json.loads(os.environ["ROLE_SECRETS"])


def aws(service, operation, payload):
    with os.fdopen(os.memfd_create("aws-request"), "wb") as request:
        request.write(json.dumps(payload).encode())
        request.flush()
        fd = request.fileno()
        result = subprocess.run(
            ["aws", service, operation, "--cli-input-json", f"file:///proc/self/fd/{fd}",
             "--no-cli-pager", "--output", "json"],
            pass_fds=(fd,), text=True, capture_output=True,
        )
    if result.returncode:
        code = re.search(r"An error occurred \(([\w.]+)\)", result.stderr)
        raise RuntimeError(
            f"{service} {operation} failed: {code[1] if code else result.returncode}"
        )
    return json.loads(result.stdout) if result.stdout else {}


def execute(secret, statement, transaction_id=None):
    payload = dict(resourceArn=CLUSTER, secretArn=secret, database=DATABASE, sql=statement)
    if transaction_id:
        payload["transactionId"] = transaction_id
    return aws("rds-data", "execute-statement", payload)


@contextmanager
def transaction(secret):
    request = dict(resourceArn=CLUSTER, secretArn=secret)
    transaction_id = aws("rds-data", "begin-transaction", {
        **request, "database": DATABASE,
    })["transactionId"]
    request["transactionId"] = transaction_id
    try:
        yield transaction_id
    except Exception:
        aws("rds-data", "rollback-transaction", request)
        raise
    else:
        aws("rds-data", "commit-transaction", request)


def main():
    if not re.fullmatch(r"[a-z_]+", DATABASE):
        raise ValueError("Invalid fixture database name")
    tags = [
        {"Key": "run_token", "Value": os.environ["RUN_TOKEN"]},
        {"Key": "Expires", "Value": os.environ["EXPIRES"]},
    ]
    aws("secretsmanager", "tag-resource", {"SecretId": MASTER, "Tags": tags})
    interfaces = aws("ec2", "describe-network-interfaces", {
        "Filters": [{"Name": "group-id", "Values": [os.environ["DATABASE_SG"]]}],
    })
    owned = [
        eni["NetworkInterfaceId"] for eni in interfaces["NetworkInterfaces"]
        if eni["RequesterManaged"] and eni["Description"] == "RDSNetworkInterface"
    ]
    if owned:
        aws("ec2", "create-tags", {"Resources": owned, "Tags": tags})

    seed = Path(__file__).resolve().parents[3] / "rls" / "seed.sql"
    statements = [statement.strip() for statement in seed.read_text().split(";") if statement.strip()]
    users = {}
    migrator_statements = []
    for statement in statements:
        login = re.fullmatch(r"CREATE ROLE ([a-z_]+) LOGIN PASSWORD '[^']+'", statement)
        if login:
            name = login[1]
            secret = aws("secretsmanager", "get-secret-value", {"SecretId": ROLE_SECRETS[name]})
            credential = json.loads(secret["SecretString"])
            if credential["username"] != name or not re.fullmatch(r"[a-zA-Z0-9]{40}", credential["password"]):
                raise ValueError(f"Invalid fixture credentials for {name}")
            users[name] = credential["password"]
        elif statement not in ("SET ROLE fixture_migrator", "RESET ROLE"):
            migrator_statements.append(statement)

    if users.keys() != ROLE_SECRETS.keys():
        raise ValueError("Fixture role definitions do not match Secrets Manager")
    with transaction(MASTER) as tx:
        for name, password in users.items():
            execute(MASTER, f"""DO $role$
BEGIN
    CREATE ROLE {name} LOGIN;
EXCEPTION WHEN duplicate_object THEN NULL;
END
$role$""", tx)
            execute(MASTER, f"ALTER ROLE {name} PASSWORD '{password}'", tx)
        execute(MASTER, f"GRANT CREATE ON DATABASE {DATABASE} TO fixture_migrator", tx)

    migrator = ROLE_SECRETS["fixture_migrator"]
    with transaction(migrator) as tx:
        for statement in migrator_statements:
            statement = statement.replace("CREATE SCHEMA ", "CREATE SCHEMA IF NOT EXISTS ", 1)
            statement = statement.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ", 1)
            if statement.startswith("INSERT INTO "):
                statement += " ON CONFLICT DO NOTHING"
            execute(migrator, statement, tx)

    for login, other in (("tenant_a", "tenant_b"), ("tenant_b", "tenant_a")):
        result = execute(ROLE_SECRETS[login], f"""
            SELECT count(*) FILTER (WHERE tenant = current_user),
                   count(*) FILTER (WHERE tenant = '{other}'),
                   (SELECT relrowsecurity FROM pg_class
                    WHERE oid = 'isolation.documents'::regclass)
            FROM isolation.documents
        """)
        own_field, cross_field, rls_field = result["records"][0]
        own, cross = own_field["longValue"], cross_field["longValue"]
        expected_cross = 0 if rls_field["booleanValue"] else 10
        print(f"{login}: own={own}, other={cross}")
        if (own, cross) != (10, expected_cross):
            raise RuntimeError(f"Unexpected seeded counts for {login}")


if __name__ == "__main__":
    main()
