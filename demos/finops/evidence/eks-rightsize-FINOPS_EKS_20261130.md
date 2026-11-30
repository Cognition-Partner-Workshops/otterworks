# EKS rightsizing: finops-eks-20261130-ng (run_token FINOPS_EKS_20261130)

Trigger: CloudWatch alarm `finops-eks-20261130-low-cpu` in ALARM on 2026-11-30 (ASG `CPUUtilization` 15.8 / 15.8 / 16.0 % against a 25 % threshold, 3 of 3 five-minute datapoints). Cluster `otterworks-dev`, account 599083837640, us-east-1. Only the dedicated, tainted group in namespace `finops-eks-demo` was changed; the shared `default` group was not touched.

## What changed (live, 2026-11-30)

| | Before | After |
|---|---|---|
| Node group | `finops-eks-20261130-ng` (deleted) | `finops-eks-20261130-ng-small` (ACTIVE) |
| Instances | 2 x m6i.2xlarge On-Demand (8 vCPU / 32 GiB) | 2 x m6i.large On-Demand (2 vCPU / 8 GiB) |
| Scaling | min 1 / max 2 / desired 2 | min 2 / max 3 / desired 2 |
| Allocatable CPU per node | 7910m | 1930m |
| `demo-load` CPU request | 50m (used ~885m) | 900m (= its limit, matches measured use) |
| Node CPU used (`kubectl top`) | 165m and 2244m (2 % / 28 %) | 1082m and 1106m (56 % / 57 %) |

Same subnets (us-east-1a, us-east-1b), node role `otterworks-eks-nodes-dev`, label `finops-demo=true`, taint `finops-demo=true:NoSchedule`, AL2023, 20 GiB disk, tags `run_token=FINOPS_EKS_20261130`, `Expires=2026-12-03T04:00:00Z`, `Component=finops-eks-demo`.

## Sizing

| Item | CPU | Memory |
|---|---|---|
| Pod requests (`demo-web` 3 x 100m/128Mi, `demo-load` 2 x 900m/32Mi) | 2100m | 448Mi |
| DaemonSets (aws-node 50m, ebs-csi-node 30m/104Mi, kube-proxy 100m) x 2 nodes | 360m | 208Mi |
| Total | 2460m | 656Mi |
| + 30 % headroom | 3198m | 853Mi |
| 2 x m6i.large allocatable | 3860m | 13.9Gi |

Measured use was ~1.9 cores and ~1 GiB across the group, so the old 15.8 vCPU allocatable was ~12 % used. m6i.large is the smallest m6i size that holds the 3198m target on two nodes. Two nodes are kept for availability.

Headroom: requests use 2460m of 3860m allocatable (36 % free); measured use is 57 % per node. If one node is lost (including a Spot reclaim, with the 2-minute notice), the survivor has ~1750m free for pods: all 3 `demo-web` replicas and one `demo-load` fit, the second `demo-load` stays Pending until the managed group replaces the node (a few minutes). `demo-web` keeps serving throughout. There is no cluster-autoscaler on this group, so max 3 is headroom for rolling updates and manual scale-out, not automatic.

## Savings (prices: AWS Price List API On-Demand, `describe-spot-price-history` 7-day average for Linux/UNIX in us-east-1a/1b; 730 h/month)

| Scenario | Rate | Monthly | Annual | Monthly saving | Annual saving | Basis |
|---|---|---|---|---|---|---|
| Current: 2 x m6i.2xlarge On-Demand | $0.384/h each | $560.64 | $6,727.68 | - | - | measured |
| **Rightsized: 2 x m6i.large On-Demand (applied)** | $0.096/h each | $140.16 | $1,681.92 | **$420.48** | **$5,045.76** (75 %) | measured |
| Rightsized Spot: 2 x m6i.large | $0.03531/h each | $51.55 | $618.63 | $509.09 | $6,109.05 (91 %) | measured |
| Autoscaling floor: 1 x m6i.large On-Demand | $0.096/h | $70.08 | $840.96 | $490.56 | $5,886.72 (88 %) | measured |
| Autoscaling ceiling: 3 x m6i.large On-Demand | $0.096/h each | $210.24 | $2,522.88 | $350.40 | $4,204.80 (63 %) | measured |

Spot 7-day average for m6i.large: 1a $0.03406, 1b $0.03656 (region mean $0.03416). On-Demand stays the applied choice; Spot is an option once losing one `demo-load` replica for a few minutes is acceptable.

### Fleet projection (applied On-Demand change; 10 / 50 / 200 clusters of the same shape)

| Clusters | Monthly saving | Annual saving | Basis |
|---|---|---|---|
| 1 (this group) | $420.48 | $5,045.76 | measured |
| 10 | $4,204.80 | $50,457.60 | projected |
| 50 | $21,024.00 | $252,288.00 | projected |
| 200 | $84,096.00 | $1,009,152.00 | projected |

## Performance (60 s `fortio load -c 8 -qps 0` against `http://demo-web.finops-eks-demo.svc.cluster.local/` from a pod on a `finops-demo=true` node, 250m request / 1 CPU limit, deleted after each run)

| Run | Node | Requests/s | p50 | p95 | p99 | Responses | Basis |
|---|---|---|---|---|---|---|---|
| Before | m6i.2xlarge (ip-10-0-101-199) | 12,541 | 0.53 ms | 0.99 ms | 1.76 ms | 752,486 x 200 | measured |
| After | m6i.large (ip-10-0-101-70) | 6,851 | 1.19 ms | 2.77 ms | 3.99 ms | 411,066 x 200 | measured |

This is a saturation test, not the group's real load. On m6i.large the generator, nginx and the always-on `demo-load` share 2 vCPU, so peak throughput is 45 % lower and p95 is 1.8 ms higher. No errors in either run. The steady load from `demo-load` (~1.8 cores) runs at the same rate on the new nodes (894m / 895m per pod, at its 900m limit).

## Pod health across the swap (same `demo-load` running throughout)

| When | Nodes | demo-web Ready | demo-load Ready | Restarts | Basis |
|---|---|---|---|---|---|
| Before, 03:51 UTC | 2 x m6i.2xlarge | 3/3 | 2/2 | 0 | measured |
| After, 04:05 UTC | 2 x m6i.large | 3/3 | 2/2 | 0 | measured |

## Live proof after the swap

```
$ kubectl get nodes -l finops-demo=true -L node.kubernetes.io/instance-type,eks.amazonaws.com/nodegroup
ip-10-0-100-176.ec2.internal   Ready   m6i.large   finops-eks-20261130-ng-small
ip-10-0-101-70.ec2.internal    Ready   m6i.large   finops-eks-20261130-ng-small

$ kubectl get pods -n finops-eks-demo   (phase, Ready, node)
demo-load-5475bc5cb6-97tth Running ready=True node=ip-10-0-101-70.ec2.internal
demo-load-5475bc5cb6-n9tsg Running ready=True node=ip-10-0-100-176.ec2.internal
demo-web-669fd7f77b-59cjt  Running ready=True node=ip-10-0-100-176.ec2.internal
demo-web-669fd7f77b-dhwvc  Running ready=True node=ip-10-0-101-70.ec2.internal
demo-web-669fd7f77b-q4trd  Running ready=True node=ip-10-0-100-176.ec2.internal

$ kubectl -n finops-eks-demo port-forward svc/demo-web 8080:80 ; 50 x curl
port-forward svc/demo-web: 50/50 returned 200

$ aws eks list-nodegroups --cluster-name otterworks-dev
default
finops-eks-20261130-ng-small
```

## Terraform

`platform/terraform/modules/eks/finops-demo-nodegroup.tf` codifies the new group behind `enable_finops_demo_node_group` (default `false`), so a normal apply never creates it and never changes `aws_eks_node_group.default`. Terraform was not run.

## Rollback

1. Revert this PR.
2. Recreate the old size and let pods move back:

```sh
aws eks create-nodegroup --cluster-name otterworks-dev --nodegroup-name finops-eks-20261130-ng \
  --instance-types m6i.2xlarge --capacity-type ON_DEMAND --ami-type AL2023_x86_64_STANDARD --disk-size 20 \
  --scaling-config minSize=1,maxSize=2,desiredSize=2 --update-config maxUnavailable=1 \
  --subnets subnet-02e81880e301989cf subnet-052395e83fa8f9dd8 \
  --node-role arn:aws:iam::599083837640:role/otterworks-eks-nodes-dev \
  --labels finops-demo=true --taints key=finops-demo,value=true,effect=NO_SCHEDULE \
  --tags Component=finops-eks-demo,run_token=FINOPS_EKS_20261130,Expires=2026-12-03T04:00:00Z
aws eks wait nodegroup-active --cluster-name otterworks-dev --nodegroup-name finops-eks-20261130-ng
aws eks delete-nodegroup --cluster-name otterworks-dev --nodegroup-name finops-eks-20261130-ng-small
kubectl -n finops-eks-demo set resources deploy/demo-load -c load --requests=cpu=50m,memory=32Mi   # optional
```

The new group is left running for the follow-up check; its `Expires` tag is 2026-12-03T04:00:00Z.
