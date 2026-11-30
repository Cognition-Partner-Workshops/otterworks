# Fleet drift sweep — criterion 5

**RED / HELD.** The [fleet board](fleet-board.md) lists all six workloads. This is a Deployment drift check, not an API, add-on or capacity check. No live object was changed. No drift was converged, and the local fixture was not used to infer AWS state.

## Linux capture (2026-11-29 UTC)

Git inputs: `95273d7c5ce14ced2f4d43e5376edf76262292eb` on `demo-devops`; kind v0.31.0, kubectl v1.34.2, Helm v3.19.0. Run from the repo root with tools on `PATH` and `out` pointing to an existing working directory. AWS CLI v2 uses an isolated kubeconfig and the authorized dev credentials.

```bash
export KUBECONFIG="$out/live.kubeconfig"
aws eks update-kubeconfig --name otterworks-dev --alias otterworks-dev --kubeconfig "$KUBECONFIG"
kubectl --context otterworks-dev -n devops-20261128 get deployments \
  api-gateway auth-service collab-service document-service file-service search-service \
  --ignore-not-found --request-timeout=15s \
  -o custom-columns='NAME:.metadata.name,READY:.status.readyReplicas,IMAGE:.spec.template.spec.containers[*].image,OWNER:.metadata.labels.owner'
kubectl --context otterworks-dev -n devops-20261128 get deployment api-gateway \
  --request-timeout=15s -o json > "$out/live-raw.json"
helm --kube-context otterworks-dev -n devops-20261128 history api-gateway -o json
helm --kube-context otterworks-dev -n devops-20261128 get values api-gateway --revision 1 -o json
helm --kube-context otterworks-dev -n devops-20261128 get manifest api-gateway --revision 1 > "$out/live-known-good.yaml"
helm template api-gateway platform/standards/helm/app --namespace devops-20261128 \
  -f demos/devops/values/common.yaml -f demos/devops/values/api-gateway.yaml \
  --set image.repository=599083837640.dkr.ecr.us-east-1.amazonaws.com/otterworks/devops-workload-20261128 \
  --set image.pullPolicy=IfNotPresent --show-only templates/deployment.yaml > "$out/live-desired.yaml"
```

Only `api-gateway` was returned by the six-name live lookup. It had one desired replica and one ready, and Helm history showed `1 superseded (known-good fixture-v1)`, `2 superseded (Upgrade complete)`, and `3 deployed (Rollback to 1)`. The environment-specific repository and pull policy come from **revision 1 Helm values**, not the current Deployment. The Git render and the stored revision 1 manifest agree on every compared field, including the exact ECR image reference. The local image name would not be an appropriate desired image for EKS.

```bash
export KUBECONFIG="$out/kind.kubeconfig"
demos/devops/kind/up.sh
demos/devops/kind/render.sh --deployments > "$out/desired.yaml"
kubectl --context kind-devops-20261128-1-34 -n devops-fleet get deployments \
  auth-service collab-service document-service file-service search-service -o json > "$out/kind-raw.json"
```

The other five observations are fresh reads from disposable **local kind** after `deployment "collab-service" successfully rolled out`, not live AWS. The five returned Deployments had ready/spec replicas of `1/1`, `1/1`, `2/2`, `1/1` and `1/1` respectively; Helm reported each release at revision 1. The existing `fixtures/observed-deployments.json` was not used.

The archived [desired](fleet-drift-desired.json) and [observed](fleet-drift-observed.json) inputs retain `apiVersion`, `kind`, name, namespace, Deployment and pod-template `owner` labels, spec replicas, and each container name, image, requests and limits. Other fields are out of scope. The namespace identifies the source of each observed row: `devops-20261128` is live EKS capture; `devops-fleet` is local kind capture. The input files now record those captures; replay does not read either cluster.

## Linux drift output

```bash
python3 -m pip install -r platform/standards/fleet/requirements.txt
evidence=demos/devops/evidence
python3 platform/standards/fleet/fleet.py drift "$evidence/fleet-drift-desired.json" \
  --observed "$evidence/fleet-drift-observed.json" --json "$evidence/fleet-drift-linux.json"
echo "$?"
```

[Linux JSON output](fleet-drift-linux.json): exit **1** (drift), **6 Deployments** checked, **3 differences**, all `collab-service`:

| Field | State | Desired | Observed |
| --- | --- | --- | --- |
| `/spec/template/metadata/labels/owner` | missing | `collaboration` | absent |
| `/spec/template/spec/containers/collab-service/resources/requests/cpu` | changed | `100m` | `320m` |
| `/metadata/labels/owner` | missing | `collaboration` | absent |

## Windows replay

Run from the root of the same checkout in PowerShell, with Python 3 on `PATH`. No Bash, Helm, kind, kubectl or AWS credentials are needed. The commands reuse the Linux inputs so the comparison isolates OS differences rather than changes in the cluster.

```powershell
python --version
python -m pip install -r platform/standards/fleet/requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
$evidence = 'demos/devops/evidence'
$out = Join-Path $HOME 'fleet-drift-sweep'
New-Item -ItemType Directory -Force $out | Out-Null
$windows = Join-Path $out 'fleet-drift-windows.json'
python platform/standards/fleet/fleet.py drift "$evidence/fleet-drift-desired.json" --observed "$evidence/fleet-drift-observed.json" --json $windows
$driftExit = $LASTEXITCODE
Write-Output "Windows drift exit: $driftExit"
if ($driftExit -ne 1) { throw 'Expected drift exit 1' }
python -c 'import json, sys; from pathlib import Path; sys.exit(int(json.loads(Path(sys.argv[1]).read_bytes()) != json.loads(Path(sys.argv[2]).read_bytes())))' "$evidence/fleet-drift-linux.json" $windows
if ($LASTEXITCODE -ne 0) { throw 'Windows and Linux drift results differ' }
Write-Output 'Windows and Linux JSON results match'
Get-Content $windows
```

The [Windows session](https://partner-workshops.devinenterprise.com/sessions/154276a4d1a24432bc55931096bce451) ran that block verbatim from a fresh clone at `4f50818a2534f2e0ad4b76694226a827f9ab9bf0` with Windows Server 2022 `10.0.20348.5622`, Windows PowerShell `5.1.20348.5622`, Python `3.13.12`, and PyYAML `6.0.3`.

```text
Windows drift exit: 1
Windows and Linux JSON results match
```

The [Windows JSON](fleet-drift-windows.json) matches the [Linux JSON](fleet-drift-linux.json) after parsing: six Deployments, the same three `collab-service` differences, and no differences attributable to OS. The files differ only in line endings. The Windows artifact retains CRLF because no `.gitattributes` rule normalizes it.

## Cleanup

`demos/devops/kind/down.sh` deleted `devops-20261128-1-34`. `kind get clusters` returned empty stdout and printed `No kind clusters found`.

## Recommendations to the requester

- **collab-service:** Keep RED / HELD. Confirm collaboration ownership, the intended CPU request and restart conditions before authorizing any convergence. If approved later, start with a reversible server-side dry run in dev.
- **document-service:** Keep the PDB and the maintenance-window-only constraint. Approve a window before any restart; none is needed for this check.
- **Shared add-ons / 1.35:** Preserve the CoreDNS and kube-proxy 1.34 deferral and the api-gateway 1.35 hold. Revisit shared changes only with an approved window and confirmed owner. No owner outreach was performed; the team labels are fixtures.
- **search-service:** Keep capacity RED; a config match does not clear the capacity result.
