# Fleet board

## Live api-gateway recovery — 2026-11-29 UTC

**Incident: recovered. Kubernetes 1.35 wave: held.** This was a live alarm and rollback
on EKS `otterworks-dev` (`us-east-1`), namespace `devops-20261128`, run
`DEVOPS_20261128`. The service uses a synthetic fixture image, but the AWS
events and deployment observations below are live, not replayed or from kind.

| Readiness gate | Result |
| --- | --- |
| Owner | **Pass** — `platform-edge` in the live Deployment and Helm values. |
| Last known-good | **Verified live Helm revision 1** (`known-good fixture-v1`); restored as revision 3 with a byte-identical manifest. The [recorded Git baseline](https://github.com/Cognition-Partner-Workshops/otterworks/commit/74421355a6b2df82b2f3d984ffdfdfffa9c8aac2) is `74421355a6b2df82b2f3d984ffdfdfffa9c8aac2`; the live history and values do not attest that SHA. |
| Restart constraint | **Pass** — rolling update, retain one ready replica throughout. With one desired replica, the 25% surge/unavailable settings allow one surge and zero unavailable. The same serving pod UID was ready before and after, with zero restarts. |
| API compatibility | **Workload manifest passes the 1.35 catalog check** — no removed APIs in the three rendered objects (`apps/v1` Deployment, `v1` Service, `networking.k8s.io/v1` NetworkPolicy). This was a static check, not a 1.35 server-side test or shared add-on release decision. |
| Desired equals observed | **Pass after rollback** — desired/ready/updated/available: 1/1/1/1; requests 100m CPU and 128Mi memory, limits 500m and 256Mi, and `otterworks/devops-workload-20261128:fixture-v1` matched. The running image digest matched ECR. |
| Capacity envelope | **Red before; not requalified after** — the new revision had zero ready pods and five restarts on the failing pod; the restored pod had zero restarts and no HPA was configured. No paired live load or p95 was captured, and the scoped role was denied `pods.metrics.k8s.io`; recovery does not establish CPU or latency under load. |

The shared add-on gate remains **held**. EKS is still at 1.34, with CoreDNS
`v1.12.4-eksbuild.82` and kube-proxy `v1.34.6-eksbuild.69`, both Active and
listed by EKS as compatible with 1.35; compatibility is not upgrade approval.
No add-ons changed. Keep the hold until the owner approves a maintenance window
for add-on validation and platform-edge can repeat the bounded load with pod
metrics access.

### Alarm, delivery, and recovery

| UTC | Live evidence |
| --- | --- |
| 01:52–01:57 | New ReplicaSet had 0 ready pods while the older ReplicaSet kept serving. Revision 2 had changed only the readiness and liveness paths from `/health` to `/healthz`; both probes logged HTTP 404. |
| 01:54:42 | [CloudWatch alarm](https://us-east-1.console.aws.amazon.com/cloudwatch/home?region=us-east-1#alarmsV2:alarm/otterworks-devops-api-gateway-not-ready) moved **OK → ALARM**: `LatestRevisionReadyReplicas` was 0 at 01:52 and 01:53, below 1 for 2 of 2 one-minute datapoints. |
| 01:54 | [EventBridge rule](https://us-east-1.console.aws.amazon.com/events/home?region=us-east-1#/eventbus/default/rules/otterworks-devops-20261128-api-gateway-alarm) on the default bus matched the alarm's state change and targeted the `otterworks-devops-20261128-fleet-webhook` API destination. The rule's `SuccessfulInvocationAttempts` sum was 1 in that minute, with no `FailedInvocations` datapoint. Inbound page ID: `44e37924-aa5a-aab0-785f-89ae9c7d8d5e` (from the webhook; AWS metrics are rule-level). |
| 01:57:31–01:57:36 | After a dry run that left revision 2 deployed, Helm restored revision 1 as revision 3. The old healthy ReplicaSet became current again and the broken ReplicaSet scaled to zero. |
| 01:59:42 | Alarm moved **ALARM → OK** after the 01:58 sample recovered to 1. The 01:59–02:01 samples also read 1. EventBridge recorded one successful invocation in the 01:59 minute. |

### Commands and observed results

The run used the run-scoped AWS role and an isolated kubeconfig context
`live-otterworks-dev`. Only the `api-gateway` release in `devops-20261128`
was written. The revision 1 and 2 manifests contained the same three namespaced
objects and no hooks; Service and NetworkPolicy were unchanged.

```sh
h() { helm --kube-context live-otterworks-dev -n devops-20261128 "$@"; }
k() { kubectl --context live-otterworks-dev -n devops-20261128 "$@"; }

h history api-gateway
h get manifest api-gateway --revision 1 > rev1.yaml
h get manifest api-gateway --revision 2 > rev2.yaml
diff -u rev1.yaml rev2.yaml
h rollback api-gateway 1 --dry-run --wait --timeout 5m
h history api-gateway
h rollback api-gateway 1 --wait --timeout 5m --no-hooks
k rollout status deployment/api-gateway --timeout=120s
h history api-gateway
h get manifest api-gateway --revision 3 > rev3.yaml
cmp rev1.yaml rev3.yaml
python3 platform/standards/fleet/fleet.py api rev3.yaml --target 1.35 --namespace devops-20261128
k get deploy,rs,pods -l app.kubernetes.io/instance=api-gateway
k get endpointslice -l kubernetes.io/service-name=api-gateway
k top pod -l app=api-gateway --containers
```

```text
diff: both probe paths changed from /health to /healthz; nothing else
dry run: Rollback was a success! Happy Helming!
history after dry run: r1 superseded; r2 deployed (no new revision)
apply: Rollback was a success! Happy Helming!
deployment "api-gateway" successfully rolled out
history after apply: r1 superseded; r2 superseded; r3 deployed (Rollback to 1)
cmp: no differences
API catalog: 3 no_catalog_finding, 0 removed
ReplicaSets: api-gateway-6bd5548548 1/1 ready; api-gateway-7997c6cc4 scaled to 0
Ready Service endpoint: api-gateway-6bd5548548-b58gx (0 restarts)
Image digest: sha256:43d80ce16a633fe6a7a90237491eac22007d8a3888a323e2292fbbba5d74a829
kubectl top: Forbidden (pods.metrics.k8s.io)
```

```sh
region=us-east-1
alarm=otterworks-devops-api-gateway-not-ready
rule=otterworks-devops-20261128-api-gateway-alarm
aws cloudwatch describe-alarm-history --region "$region" --alarm-name "$alarm" --history-item-type StateUpdate
aws events describe-rule --region "$region" --name "$rule"
aws events list-targets-by-rule --region "$region" --rule "$rule" --query 'Targets[].{Id:Id,Arn:Arn}'
for metric in SuccessfulInvocationAttempts FailedInvocations; do
  aws cloudwatch get-metric-statistics --region "$region" --namespace AWS/Events --metric-name "$metric" \
    --dimensions Name=RuleName,Value="$rule" --start-time 2026-11-29T01:53:00Z \
    --end-time 2026-11-29T02:02:00Z --period 60 --statistics Sum
done
aws cloudtrail lookup-events --region "$region" \
  --lookup-attributes AttributeKey=Username,AttributeValue=devops-run-DEVOPS_20261128 \
  --start-time 2026-11-29T01:57:30Z --end-time 2026-11-29T01:57:36Z
```

The read-only [EKS console](https://us-east-1.console.aws.amazon.com/eks/clusters/otterworks-dev?region=us-east-1)
showed the cluster and add-ons but could not load Kubernetes workloads; the
scoped `kubectl` reads above verified them instead. [CloudTrail event history](https://us-east-1.console.aws.amazon.com/cloudtrailv2/home?region=us-east-1#/events?Username=devops-run-DEVOPS_20261128)
shows runner management activity, including `GetCallerIdentity` at 01:57:32
(event `aa089e41-db0e-4a50-8e6d-892ae7c0b098`).
The workload mutation is in the EKS Kubernetes audit stream
(`/aws/eks/otterworks-dev/cluster`), not CloudTrail: at 01:57:33 the
`deployments/api-gateway` patch returned HTTP 200
(audit ID `c07c4371-f9e9-43b6-9c38-081006f0a729`). The other writes in
the rollback window were the release's own Helm metadata.
