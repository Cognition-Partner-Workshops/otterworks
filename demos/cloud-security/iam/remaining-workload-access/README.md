# Remaining workload access

This standalone module records the 36 inline policies tightened in the settled
fixture rollout. No environment invokes it. It neither creates roles nor changes
trust, attached policies, or the permissions boundary. The approved policies
allow each operation only on its observed resource; they have no IAM conditions
to carry forward. Inputs are the exact existing resource and policy names, not
defaults for an environment.

The ten canary policies and slots 09, 27, 37, and 46 are not managed by the
module. Slots 09, 27, and 46 passed baseline verification but still need owner
review. FinOps conditionally approved retaining `ssm:GetParameterHistory` on the
billing export parameter for slot 37. The non-mutating month-close rehearsal
confirmed permission under the original policy but found only the current
version. There was no previous value to reconcile against, so no change was
made. An authorized parameter owner must prepare the required history and the
rehearsal must pass before revisiting its exclusion.

## Offline checks

Run `terraform fmt -check`, `terraform init -backend=false`,
`terraform validate`, and `terraform test` in this directory. The tests use a
mock AWS provider and synthetic names. Do not configure an AWS backend or apply
this module as part of review.

## Rollback

The rollout worker's recovery path restores the saved original inline policy
and verifies the original permissions. Reverting this PR removes the unwired
Terraform change; it does not undo an IAM change. If a separately approved
integration later manages these existing inline policies, import them at the
module's addresses and review for updates only. For an authorized rollback in
that integration, set `restore_baseline = true` with the same resource, role,
and policy inputs. This restores the three baseline statements at the same
addresses rather than deleting the inline policies. Verify the restore with
readback and the baseline workload probes.
