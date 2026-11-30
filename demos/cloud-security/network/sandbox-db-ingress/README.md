# Private sandbox database ingress review

Before the change, the sandbox VPC CIDR could reach PostgreSQL on TCP/5432.
The reviewed rule instead allows TCP/5432 from the security group attached only
to the approved workload. It does not manage any other rule or network resource.
This example is for offline review, not deployment. The sandbox was removed.

Validate from this directory with `terraform fmt -check`,
`terraform init -backend=false`, and `terraform validate`. Do not apply this
directory. The platform team owns the original state and any future change.
If the approved source cannot read over TLS after a future rollout, restore the
original tagged CIDR rule before removing the replacement, then recheck access.

## Connection checks for a future sandbox

With `psycopg[binary]` installed, open two authorized SSM port-forwarding
sessions, one through each workload to the same private PostgreSQL endpoint on
TCP/5432. Wait for both SSM sessions to report that their distinct local ports
are open and keep them running. Supply a short-lived IAM database credential
through a secure libpq password source, not as a command-line argument.

```sh
python probe.py --db-host "$DB_HOST" --db-name "$DB_NAME" --db-user "$DB_USER" \
  --ca-file "$RDS_CA_BUNDLE" --approved-port "$APPROVED_TUNNEL_PORT" \
  --alternate-port "$ALTERNATE_TUNNEL_PORT" --approved-client-address "$APPROVED_CLIENT_ADDRESS"
```

The approved check requires TLS hostname verification, the expected source
address, and exactly three rows in the synthetic ledger. Only a PostgreSQL
connection timeout after reaching the alternate tunnel's listener counts as a
passing negative check. The probe makes no AWS API calls.
