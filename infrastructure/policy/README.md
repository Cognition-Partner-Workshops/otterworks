# Terraform encryption and logging policy

`check.sh` runs Checkov with `checkov.yaml` against `infrastructure/terraform` (root module and
`modules/`) and fails on any violation of the listed encryption and logging checks. CI runs
`check.sh --selftest` in the `infrastructure` job of `.github/workflows/ci.yml`; locally run
`make tf-policy` after `pip install -r infrastructure/policy/requirements.txt`.

- `--selftest` first scans `fixtures/noncompliant/` and fails if that fixture passes, so a config
  change cannot turn the gate into a no-op.
- To add a check, append its ID to `check:` in `checkov.yaml`.
- To accept a violation, put `#checkov:skip=<ID>:<reason>` inside the resource block. The gate
  prints every skip, so it stays visible in review and in CI logs.

The check list and current skips are documented in `docs/CI_STRATEGY.md`.
