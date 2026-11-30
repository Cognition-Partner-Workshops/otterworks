# OtterWorks dev EKS workload drift — 2026-11-30

**Live, read-only.** Observer-role Kubernetes API GETs on `otterworks-dev`, captured at 08:34 UTC: `v1.34.12-eks-91f89a9`, 9 tenant namespaces, 110 tenant Deployments and 5 tenant StatefulSets; no HPA targeted those workloads. Compared 109 Deployments against local Helm renders or the tenant Redis/MeiliSearch manifests. The remaining Deployment and five StatefulSets belong to the ODL stack and were inventoried, not independently rendered. No live changes, shared workloads, access-policy changes, scheduling changes or load tests.

## Desired state and findings

The deploy inputs are `scripts/deploy-tenant.sh`, `scripts/lib/tenant-common.sh`, the app charts under `infrastructure/helm/`, and any applicable tenant overlay. Main and the standalone on-call tenant use `c3382397fe0547abb9b05400c7003410871b79e0` as the Git baseline; the on-call overrides are on `main`, not on a `demo-oncall` branch. `demo-devops`'s kind fixture is a separate synthetic fleet and was not used as EKS evidence. Branch-local charts were compared to `demo-finserv` (`b2adeea08`), `demo-insurance` (`9daecd8b2`), `demo-media` (`ac5049fe4`), `demo-mfg` (`ae11f2c1b`), `demo-odl` (`d155a2aed`), and `demo-retail` (`f5751f913`). These are comparison refs, not proof of what was last deployed.

| Namespace / workload | Git / registry → live | Disposition |
|---|---|---|
| oncall / admin-service | Tenant overlay says **0 replicas** and live is **0**. The stock deploy command renders **1** because Helm `--set replicaCount=1` overrides `-f`. | Keep the legacy render by default. A named canary can opt in to rendering **0**. On-call was only a render candidate, not selected or deployed. The planted Rails lab fault is unchanged. |
| oncall / document-service | Memory limit **256Mi → 384Mi**. Request remains **128Mi**; CPU is unchanged. Deployment managed fields show `kubectl-patch` managing container resources at 08:22 UTC. | Hold 384Mi in place; Platform On-Call must confirm it was an approved durable change or validate a return to 256Mi under the same workload. Do not infer capacity from readiness. |
| oncall / report-service | Liveness delay/period/threshold **10s/5s/2 → 30s/15s/6**. Field manager `kubectl` owns this probe from 08:32 UTC. | Git already records the expected probe. Hold until Platform On-Call verifies the reason for the override and approves a safe restart window; revalidate actual JVM startup before reconciling. |
| oncall / collab-service | Live uses pinned `oncall-20261130-ec7495e85@sha256:18f04e1b…`; fallback `main` is `sha256:29ba9484…` and ECR has no `tenant-oncall` tag. `ec7495e85` exists on the on-call baseline work branch, but that does not establish deployment intent. | Hold the explicitly pinned image until its owner confirms the release source; do not replace it with the moving golden tag. |
| oncall / file-service | 08:25 UTC field manager `kubectl` owns `envFrom`, but observed optional references to `file-service-config` and `file-service-secrets` match the Git render; `S3_BUCKET` is present. | No current environment-reference drift proved. |
| finserv, insurance, media, mfg / collab-service | All four suspended variants retain `main@sha256:7f2b58fe…`; current golden is `main@sha256:29ba9484…`. | Refresh at the next owner-approved Git sync, not by waking tenants. A replica-only wake does not refresh image digests. |
| finserv, insurance, media, mfg, odl, odl-before, retail / Deployments | All **80** are at **0**, vs the ordinary deployed replica default of **1**. Full/core/branch profiles differ; idle/manual suspension is an expected lifecycle state. | Keep zero; the reason for each individual scale action was not established. |
| odl, odl-before / core Redis, MeiliSearch and rendered app Deployments | Live carries the run label on the Deployment and pod template. Using the after branch as a proxy for the before tenant also adds a gateway env name absent in before. | Comparisons cross a documented before/after scenario boundary; not actionable drift. Hold the ODL-only Deployment and StatefulSets until their scenario owner reproduces the deployment inputs. |
| main, oncall, finserv, insurance, media, mfg / notification-service | The offline render with optional `DDB_NOTIF_PREFS` populated includes `DYNAMODB_TABLE_PREFERENCES`; observed ConfigMaps omit it. | Not proved to be drift. Git only adds it when the optional runtime input is populated; that input was not verified. |

The 13 main app images have a `tenant-main` tag string but each digest matches the current ECR `main` digest. The six on-call paging config values and the collab reconnect cache flag match Git. Rendered Deployment/pod labels and app ownership labels otherwise match apart from the ODL run labels above. Environment checks covered literal **names**, references and ConfigMap key shapes, plus those selected non-sensitive flags, not arbitrary literal values, Secret contents or live Terraform values. Readiness is only a point-in-time observation. Kubernetes Deployment revisions (document **5**, report **10**, collab **2**, file **5**) are not Helm revisions; the last known-healthy Git SHA plus Helm revision is still unverified.

## Read and dry-run first

The read used `aws sts assume-role` with the observer role, `aws eks describe-cluster --name otterworks-dev`, `aws eks get-token --cluster-name otterworks-dev` and CA-validated GETs. Equivalent read-only queries with an already configured observer context:

```sh
kubectl --context "$OBSERVER_CONTEXT" get namespaces -l demo/tenant
kubectl --context "$OBSERVER_CONTEXT" get deployments,statefulsets,hpa -A
kubectl --context "$OBSERVER_CONTEXT" -n otterworks-oncall get deploy document-service report-service collab-service file-service admin-service
aws ecr describe-images --repository-name otterworks/collab-service --image-ids imageTag=main --query 'imageDetails[0].imageDigest'
bash incident/oncall/check_default_render.sh origin/main
```

```text
cluster: otterworks-dev ACTIVE; Kubernetes v1.34.12-eks-91f89a9
observed tenant workload counts: Deployment: 110; StatefulSet: 5
current collab-service :main: sha256:29ba948498c5f84aebf4fd27040ec0336327c31015bb830574ca2f7993bd7aad
otterworks-finserv: 13 app charts plus Redis and MeiliSearch byte-identical
otterworks-insurance: 13 app charts plus Redis and MeiliSearch byte-identical
otterworks-main: 13 app charts plus Redis and MeiliSearch byte-identical
otterworks-media: 13 app charts plus Redis and MeiliSearch byte-identical
otterworks-mfg: 13 app charts plus Redis and MeiliSearch byte-identical
otterworks-odl: 13 app charts plus Redis and MeiliSearch byte-identical
otterworks-odl-before: 13 app charts plus Redis and MeiliSearch byte-identical
otterworks-oncall: 13 app charts plus Redis and MeiliSearch byte-identical
otterworks-retail: 13 app charts plus Redis and MeiliSearch byte-identical
oncall candidate selected: main/admin-service replicas=1
oncall candidate selected: oncall/admin-service replicas=0
```

The regression uses fixed placeholder runtime inputs and compares full Helm output for the 13 standard app charts (including collab-service and search-service) in each inventoried namespace, and both inline Redis/MeiliSearch Deployment and Service manifests. It is a before/after comparison of the standard Git deploy path, not a comparison to current live state or a re-render of branch-specific stacks.

**Do not merge or sync before the owner selects a canary and window.** `.github/workflows/cd-tenant.yml` treats the touched `scripts/**` and `infrastructure/helm/**` paths as deployable: a merge to `main` can sync the perpetual `main` tenant. Pushing a demo/workshop branch targets that branch's tenant; no other workflow directly invokes tenant sync. The opt-in is unset in CD. Identical default renders show this patch introduces no default manifest changes relative to the legacy path; they do not guarantee a real sync won't touch pre-existing drift, moving image tags or state outside that render. Tenant Redis and MeiliSearch do not persist state through restarts.

### Regular deploy with no canary

```sh
python3 incident/oncall/check_regular_deploy.py origin/main
```

```text
standalone: base exit 0, head exit 0; captured outputs byte-identical
tenant-main: base exit 0, head exit 0; captured outputs byte-identical
tenant-oncall: base exit 0, head exit 0; captured outputs byte-identical
cd-sync: base exit 0, head exit 0; captured outputs byte-identical
```

The harness executes `deploy-dev.sh --skip-terraform --skip-build`, `deploy-tenant.sh main --branch main --ttl never`, `deploy-tenant.sh oncall`, and the workflow's `tenant.sh sync main` invocation with an empty inherited environment and fixture inputs. It stubs all external interactions, renders the 13 local charts with real `helm template`, and compares those outputs plus inline manifests. It compares the shared-ingress Helm request and values without fetching the third-party chart. The CD mock confirms the request to redeploy the existing main tenant; no runner Job, Terraform provisioning, image build, live Kubernetes validation, or live redeploy was performed.

The check runs both trees under Bash `-u` and requires empty stderr even when a script exits zero. The reported diagnostic did not reproduce in the unmodified `cc7da5b81` deploy scripts with the no-canary fixtures on Bash 5.1.16; all four comparisons above passed. To verify the guard independently, in a disposable checkout of `cc7da5b81` append `( : "${OFFLINE_NOUNSET_PROBE}" ) || true` to `scripts/deploy-dev.sh` and run the command above with each version of the harness. The old check still exits 0 with byte-identical captures. The strengthened check exits 1:

```text
scripts/deploy-dev.sh: line 591: OFFLINE_NOUNSET_PROBE: unbound variable
standalone (head): unexpected stderr despite exit 0
```

No sync was initiated. For a future change, the owner should capture each targeted Helm release's last healthy revision and source SHA, confirm the window, and render with the actual tenant values and a verified image digest without emitting Secrets. To enable the new precedence only for an approved tenant, explicitly set `TENANT_REPLICA_OVERRIDE_CANARY` to its normalized tenant ID for that operation; leaving it unset restores the legacy render. Limit any approved sync to the authorized tenant/releases. Compare images, resources, env sources, labels, replicas and probes, including the four collaboration/search components. Stop if the sync would restart one of those state-bearing workloads, change the scoped collab pin, remove the memory increase without approval, or wake an idle tenant. After an approved rollout, compare readiness and restarts under the same workload; on regression restore the agreed healthy Helm revision (including its config). A one-shot `tenant-scale.sh up` still scales every Deployment to one and is not a substitute for the Git sync, especially for on-call.
