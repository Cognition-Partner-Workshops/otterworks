# API gateway on Graviton

Scope: `finops-eks-demo` on `otterworks-dev` (us-east-1), 2026-11-30. The comparison covers the two dedicated On-Demand API nodes, not the shared cluster.

## Monthly compute savings

The AWS Price List API returned Linux, shared-tenancy, On-Demand rates (no preinstalled software) of **$0.1920/hr** for `m6i.xlarge` (SKU `2UVH39HPDNC399X4`) and **$0.0816/hr** for `m7g.large` (SKU `Y4JWUCG93UEP6MPT`) in us-east-1.

| Basis | Clusters | Before: 2 × m6i.xlarge | After: 2 × m7g.large | Savings / month | Reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| measured | 1 | $280.32 | $119.14 | $161.18 | 57.5% |
| projected | 10 | $2,803.20 | $1,191.36 | $1,611.84 | 57.5% |
| projected | 50 | $14,016.00 | $5,956.80 | $8,059.20 | 57.5% |
| projected | 200 | $56,064.00 | $23,827.20 | $32,236.80 | 57.5% |

Monthly cost = 2 nodes × 730 hours × the listed hourly price × clusters, rounded after multiplication. The measured row uses observed node counts/types and published rates; it is not an invoice. Projected rows assume every cluster has the same two-node configuration and rates. Figures exclude EBS, data transfer, EKS fees, discounts, and taxes. The reduction combines changing architecture with using a smaller instance.

Reproduce the rate lookup in the observer role:

```sh
for instance in m6i.xlarge m7g.large; do
  aws pricing get-products --region us-east-1 --service-code AmazonEC2 \
    --filters "Type=TERM_MATCH,Field=instanceType,Value=$instance" \
    Type=TERM_MATCH,Field=regionCode,Value=us-east-1 \
    Type=TERM_MATCH,Field=operatingSystem,Value=Linux \
    Type=TERM_MATCH,Field=tenancy,Value=Shared \
    Type=TERM_MATCH,Field=preInstalledSw,Value=NA \
    Type=TERM_MATCH,Field=capacitystatus,Value=Used \
    Type=TERM_MATCH,Field=operation,Value=RunInstances \
    --output json |
    jq -r '.PriceList[] | fromjson | [.product.sku, (.terms.OnDemand[] | .priceDimensions[] | .pricePerUnit.USD)] | @tsv'
done
```

## Image and traffic evidence

Buildx pushed `599083837640.dkr.ecr.us-east-1.amazonaws.com/otterworks/api-gateway:multiarch`. The runnable manifests from `docker buildx imagetools inspect` were:

```text
OCI index   sha256:cb6630e8e5935f48ae4f218537aebec930373097712b69712fbe62c1e2fbb54e
linux/amd64 sha256:e6bdc82bf000f810f9035c9a2d59fc8734c68123b319077c29be4569a35f2b49
linux/arm64 sha256:5728ce71254c36b07c06e4546e9c2f38e79afba6e5e57fbbc8aced553ae0ae1c
```

The same check runs from an `api-load` pod before and after the rollout. It hits the ClusterIP Service by DNS, not a single pod via port-forward:

```sh
set -o pipefail
kubectl exec -n finops-eks-demo deploy/api-load -- sh -ec '
  for i in $(seq 1 100); do
    out=$(wget -T 5 -S -O /dev/null http://api-gateway/health 2>&1)
    printf "%s\n" "$out" | awk '\''/HTTP\// {print $2}'\''
  done
' | sort | uniq -c
```

Before: two Ready `amd64` / `m6i.xlarge` nodes in `finops-api-x86-ng`, with two ready gateway pods on `:amd64` and `api-load` at 2/2 ready. The check returned `100 200`.

After: both deployments rolled out on the two Ready `arm64` / `m7g.large` nodes in `finops-api-arm64-ng`. The gateway image and ARM selector were patched together to keep the old x86-only image off the new nodes. Both ready Service endpoints were on ARM, and the existing load generator ran there unchanged apart from its node selector.

```text
POD                          READY  STATUS   RESTARTS  NODE
api-gateway-65c5bc4675-kvjhn  1/1    Running  0         ip-10-0-110-150.ec2.internal
api-gateway-65c5bc4675-qlv27  1/1    Running  0         ip-10-0-104-243.ec2.internal
api-load-75d8885f55-fc7j5     1/1    Running  0         ip-10-0-110-150.ec2.internal
api-load-75d8885f55-k2fhg     1/1    Running  0         ip-10-0-104-243.ec2.internal

$ kubectl exec -n finops-eks-demo deploy/api-gateway -- uname -m
aarch64

HTTP status tally (/health):
    100 200
```

This verifies the demo's `/health` traffic on ARM under the existing generator. It does not establish throughput or latency parity for other gateway routes.

After that check, the EKS deletion waiter for `finops-api-x86-ng` completed. The only remaining API node group was `finops-api-arm64-ng`, tagged `run_token=FINOPS_COMPUTE_20261130` and `Expires=2026-12-03T04:00:00Z`. Both ARM nodes were still Ready, and `api-gateway` and `api-load` each showed 2/2 Ready with zero pod restarts.

## Terraform cutover

The live demo above was cut over directly. For an unmigrated demo managed by Terraform:

1. With `enable_finops_demo_node_groups = true` on the EKS module, leave `finops_api_retire_x86 = false` and keep the existing x86 entry in any custom node-group map. Review the plan: it should retain `finops-api-x86-ng` and add `finops-api-arm64-ng` with the staging taint `kubernetes.io/arch=arm64:NoSchedule`. Apply and wait until both ARM nodes are Ready.
2. In `finops-eks-demo`, update the gateway's pod template to use `:multiarch`, select `kubernetes.io/arch=arm64`, and tolerate the staging taint, all in one update. Update `api-load` with the same ARM selector and toleration. For both, keep the existing `finops-group=api` selector and toleration. Wait for both rollouts, verify both gateway endpoints and the load pods are Ready on ARM, and run the 100-request Service check above.
3. Only after verification, set `finops_api_retire_x86 = true` on the EKS module. Confirm the plan deletes only the x86 group and removes the ARM staging taint in place, then apply. Recheck that both deployments and the Service are healthy.

When adopting the already-migrated demo into Terraform, reconcile state with the existing ARM node group and set `finops_api_retire_x86 = true` before applying so Terraform does not recreate x86 capacity or add the staging taint.

## Rollback

1. Restore the x86 group before applying a revert that removes ARM. With Terraform, first ensure the running ARM pod templates tolerate the staging taint, then set `finops_api_retire_x86 = false` and apply. For a manual rollback, recreate `finops-api-x86-ng` with two On-Demand `m6i.xlarge` nodes, `AL2023_x86_64_STANDARD`, 20 GB disks, subnets `subnet-033c60a85302dbd07` and `subnet-08ed5b1df60a4cdd8`, and node role `otterworks-eks-nodes-dev`. Keep labels `finops-demo=true,finops-group=api` and taint `finops-group=api:NoSchedule`; apply the run and expiry tags. Wait until both x86 nodes are Ready.
2. In `finops-eks-demo`, patch the gateway image back to `:amd64` and set its `kubernetes.io/arch` node selector to `amd64` **in the same pod template update** so the x86-only image cannot be scheduled on an ARM node. Move `api-load` back to `amd64` too. Wait for both rollouts and re-run the 100-request Service check.
3. Revert the Graviton changes on `demo-finops` and remove the ARM group only after x86 is serving traffic again.
