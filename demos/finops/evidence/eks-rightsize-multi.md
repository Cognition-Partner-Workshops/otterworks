# EKS node group rightsizing

The cutover on `otterworks-dev` in `us-east-1` is pending. The observer could read the live workloads and AWS prices. Kubernetes RBAC returned `no` for `create pods`, `delete pods` and `create pods/exec` in `finops-eks-demo`, so the in-cluster Fortio baseline could not run. The four original groups are still serving the workloads.

## Workload evidence

Snapshot at **2026-11-30 07:09 UTC** from `kubectl get pods -n finops-eks-demo -o wide`, `kubectl top pods -n finops-eks-demo` and `kubectl top nodes -l finops-demo=true`. Pod CPU is the sum for the two app and two load-generator pods in each group. Node CPU is the per-node range at the same snapshot.

| Group | Ready nodes | Running and Ready pods | Restarts | Load pods Ready | Pod CPU | Node CPU |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Web | 2/2 | 4/4 | 0 | 2/2 | 1,732m | 962–1,268m (12–16%) |
| Worker | 2/2 | 4/4 | 0 | 2/2 | 1,719m | 132–1,732m (1–21%) |
| Analytics | 2/2 | 4/4 | 0 | 2/2 | 1,515m | 846–952m (10–12%) |
| Batch | 2/2 | 4/4 | 0 | 2/2 | 845m | 495–588m (12–15%) |
| API (outside the change) | 2/2 | 4/4 | 0 | 2/2 | 687m | 379–422m (9–10%) |

Each of the five Services had two Ready endpoints. Both worker load generators were on the same node, so the busiest worker node is the relevant comparison. The three-hour `OtterWorks/EKSNodeGroups` CloudWatch series starts before the live nodes joined. It cannot supply the matched HTTP result.

| Check | Before | After |
| --- | --- | --- |
| Namespace readiness and restarts | 20/20 Running and Ready, 0 restarts | Pending cutover |
| Existing load generators | All 10 Ready. Each loops over six concurrent HTTP requests with no fixed QPS. | Pending cutover |
| `web-app` saturation ceiling | Blocked by observer RBAC | Pending cutover |
| `web-app` 50-request HTTP check | Pending authorized probe | Pending cutover |

An authorized operator needs to run `fortio load -t 30s -c 16 -qps <q> http://web-app.finops-eks-demo.svc.cluster.local/` from a temporary pod in `finops-eks-demo` with `nodeSelector: {finops-group: web}`, the matching `NoSchedule` toleration, and label `run_token=FINOPS_COMPUTE_20261130`. Keep the existing generators running. Record the probe image, QPS steps, achieved QPS, p95 and response counts. Step up until p95 exceeds 100 ms or errors appear and record the highest passing step. Delete the probe pod. Create and verify the four `-rs` groups before retiring the old groups. After rescheduling, verify readiness, placement, restarts and the 50 HTTP 200 responses, then repeat the same Fortio steps on the replacement web nodes. The API pods stay on `finops-api-x86-ng`.

## EC2 compute savings

**Measured AWS price inputs, modeled monthly cost for one cluster.** Two instances per group at 730 hours/month. Savings apply to EC2 compute at public rates and exclude storage, data transfer, fees, credits and commitments. Billing savings are pending cutover.

| Group | Existing → target | Existing $/instance-hour | Target $/instance-hour | Existing $/mo | Target $/mo | Savings $/mo | Savings |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Web | `m6i.2xlarge` → `m6i.xlarge` On-Demand | 0.384 | 0.192 | 560.64 | 280.32 | 280.32 | 50.00% |
| Worker | `c6i.2xlarge` → `c6i.xlarge` On-Demand | 0.340 | 0.170 | 496.40 | 248.20 | 248.20 | 50.00% |
| Analytics | `r6i.2xlarge` → `r6i.large` On-Demand | 0.504 | 0.126 | 735.84 | 183.96 | 551.88 | 75.00% |
| Batch | `m6i.xlarge` On-Demand → `m6i.large` Spot | 0.192 | 0.03538749 | 280.32 | 51.67 | 228.65 | 81.57% |
| **Total** | | | | **2,073.20** | **764.15** | **1,309.05** | **63.14%** |

On-Demand rates came from `aws pricing get-products --service-code AmazonEC2` on November 30, 2026, for `us-east-1`, Linux, shared tenancy, `preInstalledSw=NA`, `capacitystatus=Used` and `RunInstances`. The Spot input came from `aws ec2 describe-spot-price-history` for Linux/UNIX `m6i.large` from `2026-11-23T07:08:32Z` through `2026-11-30T07:08:32Z`. For each eligible batch subnet AZ, each price was weighted by the time it was effective. The two AZ averages were then weighted equally (`us-east-1a` $0.03407806, `us-east-1b` $0.03669693).

**Projected** for identical clusters and pricing. Totals use the unrounded hourly inputs.

| Clusters | Existing $/mo | Target $/mo | Savings $/mo |
| ---: | ---: | ---: | ---: |
| 10 | 20,732.00 | 7,641.46 | 13,090.54 |
| 50 | 103,660.00 | 38,207.29 | 65,452.71 |
| 200 | 414,640.00 | 152,829.15 | 261,810.85 |

## Rollback after a live cutover

If the change is merged, revert the PR on `demo-finops`. The Terraform defaults retain the original group keys and the groups are disabled by default. The live cutover uses EKS-managed groups created through the AWS CLI with a `-rs` suffix. Roll back live capacity through EKS.

An authorized EKS operator should confirm the AWS account is `599083837640`, then recreate any missing original group. For a partial cutover, run the command only for groups that are missing. If an original group is still `DELETING`, wait for that deletion to finish first. These are the original types, subnets, disk, labels, taints and node role observed before the change.

```bash
(
while read -r key instance subnet_a subnet_b; do
  aws eks create-nodegroup --region us-east-1 --cluster-name otterworks-dev \
    --nodegroup-name "finops-${key}-ng" \
    --node-role arn:aws:iam::599083837640:role/otterworks-eks-nodes-dev \
    --subnets "$subnet_a" "$subnet_b" --instance-types "$instance" \
    --capacity-type ON_DEMAND --ami-type AL2023_x86_64_STANDARD --disk-size 20 \
    --scaling-config minSize=2,maxSize=2,desiredSize=2 \
    --update-config maxUnavailable=1 \
    --labels "finops-demo=true,finops-group=${key}" \
    --taints "key=finops-group,value=${key},effect=NO_SCHEDULE" \
    --tags 'Component=finops-eks-demo,run_token=FINOPS_COMPUTE_20261130,Expires=2026-12-03T04:00:00Z' \
    || exit 1
done <<'GROUPS'
web m6i.2xlarge subnet-02e81880e301989cf subnet-052395e83fa8f9dd8
worker c6i.2xlarge subnet-033c60a85302dbd07 subnet-08ed5b1df60a4cdd8
analytics r6i.2xlarge subnet-033c60a85302dbd07 subnet-08ed5b1df60a4cdd8
batch m6i.xlarge subnet-033c60a85302dbd07 subnet-08ed5b1df60a4cdd8
GROUPS
)
```

Confirm each original group is `ACTIVE` with two Ready nodes, using `aws eks wait nodegroup-active` and `kubectl get nodes -l eks.amazonaws.com/nodegroup=<original-group>`. Retire each corresponding `-rs` group one at a time. After each retirement, confirm that the app and load pods reschedule to the original group, reach Ready with zero restarts, and that `web-app` passes the 50-request check. Stop the rollback if a group fails these checks.
