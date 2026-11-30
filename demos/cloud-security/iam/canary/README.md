# IAM canary policies

This module codifies the existing inline workload policy for the ten canary jobs.
It does not manage role trust or expiry, tags, permissions boundaries, backing
resources, or any of the 40 policies outside the wave (including three high-risk
holds). These stay with the original fixture.

The four resource name inputs are names without the fixture prefix. The module
uses the original fixture's naming conventions for the inline policy, roles,
repositories, table, and parameter. This is an offline review module: the
original fixture owns these same ten inline policies, so do not apply it
alongside that configuration.

From this directory, use `terraform fmt -check -recursive`,
`terraform init -backend=false`, `terraform validate`, and `terraform test`.
The test plans with a mocked AWS provider and does not contact AWS.
