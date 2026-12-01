# Live tenant isolation proof

From the repo root, with Python and PyYAML installed, assume the engineer role
as documented in the [live estate README](../../README.md), then run. Engineer
access to the Data API is approved for this run; the PostgreSQL logins are
still the two ordinary tenants.

```sh
python3 demos/cloud-security/live/estate/rls/prove.py
```

Use the same command before and after the Terraform migration. The proof checks
the run tags, connects to the private cluster through the Data API using each
ordinary login's own secret, and runs the fixture's count assertions through
`security/tools/rls_assertions.py`. The write checks use `EXPLAIN` without
`ANALYZE` to check existing permissions without mutating data. Exit codes are
0 for pass, 1 for a failed assertion, and 2 if the proof cannot run to completion.

The Terraform migration connects as the existing table owner, not the cluster
admin. It enables RLS and installs the tenant SELECT policy without changing
grants, changing the seed, or rerunning the seed provisioner.
