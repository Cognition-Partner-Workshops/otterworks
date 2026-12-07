# Platform standards

The platform team owns this folder and its rules: an application is ready for the shared cluster when its pull request passes the pipeline template in `.github/workflows/platform-app-pipeline.yml` against a commit of this folder, and nothing reaches the cluster any other way.

## Application requirements

- A `Dockerfile` whose stages start from an image in `base-images.yaml`, written with the exact digest, or from an earlier stage alias. The published stage must ultimately use a runtime approval. For the application pipeline template, name the unit test stage `test` so `docker build --target test` runs those tests.
- A final stage that sets `USER` to a numeric uid other than 0 and bakes in no credential.
- Configuration from environment variables and mounted files. Secrets arrive as references: `secretEnv` in the chart values points at a Kubernetes Secret that External Secrets fills from AWS Secrets Manager, and the image, the chart and every ConfigMap carry only the reference.
- Logs on stdout and stderr. Nothing writes a log file inside the container.
- A `/health` endpoint that answers 200 when the service can take traffic. The chart wires it to both probes.
- A `deploy/` folder with `values.yaml` for the chart in `helm/app` (with `app`, `owner` and `costCenter` set) and `platform.yaml` with the smoke paths the pipeline calls. Optional files are `values-ci.yaml` (overrides for the kind cluster), `kind-deps/` (throwaway dependencies such as a database for the kind run) and `kind-secrets.env` (test-only values the kind run loads as Secrets).

## Rules the gate checks

| Id | Rule |
|---|---|
| BASE-01 | Every `FROM` is an approved digest-pinned image or an earlier stage alias |
| BASE-02 | The final stage runs as a numeric non-root user |
| BASE-03 | The final stage ultimately derives from an approved runtime base, not a build-only base |
| BASE-04 | Catalog bases must be supported; warn within 30 days of end of support |
| SECRET-01 to SECRET-04 | No credential as a literal in env, Secret manifests, ConfigMaps, `ENV` or `ARG` |
| SEC-01, SEC-02 | Containers run as non-root on a read-only root filesystem (writable paths are `emptyDir` mounts) |
| RES-01 | CPU and memory requests and limits are set, inside the namespace limit range of 500m and 256Mi by default |
| PROBE-01 | Long-running services have liveness and readiness probes |
| LABEL-01 | Workloads carry `app`, `owner` and `cost-center` |
| REG-01, REG-02 | Images come from the approved ECR registry with an immutable tag |
| NET-01 | Services are ClusterIP behind the shared ingress-nginx |

conftest checks the Dockerfile and the rendered chart in the pipeline (`policy/conftest`), Kyverno enforces the same manifest rules at admission (`policy/kyverno`), and Trivy adds secret rules for passwords in settings files and database URLs (`policy/trivy`). A pull request that breaks a rule fails the gate, and the runtime stage does not start.

## Pipeline stages

Unit tests, container build, Trivy image and secret scan, Syft SBOM, the policy gate, then a kind cluster on the runner with Kyverno enforcing, a Helm install and the smoke paths. The run uploads the scan, the SBOM, the policy output and the pod logs and events as one artifact, and posts a results table on the pull request. With `eks_deploy: true` and the repository variable `BANK_W1_EKS` set, the image goes to ECR and the chart to an ephemeral namespace on `otterworks-dev`, deployed by the pipeline's OIDC role.

## Changing the standard

Bump a digest or a rule through a pull request to `main`. `scripts/selftest.sh` must still pass the sample service and fail each broken rule, and the `platform-standards` workflow runs the template end to end on `examples/sample-service`. Applications move to the new standard by updating the commit they pin.

## Release image guardrail

Release approvals are maintained by PR into `demo-devops-reimage`. In the catalog,
`build_services` and `runtime_services` identify the intended rebuild bases for
each release service. The release approvals use `mirror.gcr.io` for Docker Hub
images to avoid anonymous pull throttling, and MCR directly for .NET. The pinned
manifest indexes contain linux/amd64 images. Support dates track the indicated
product ([endoflife.date](https://endoflife.date/)); `null` means the supported
line has no published end date and must be monitored for supersession.

The guardrail reads the 13 release contexts from `docker-build.yml`. A change
anywhere in a context triggers policy, Hadolint, an unmodified context build for
`linux/amd64`, and a Trivy scan of the loaded image. It reports HIGH and
CRITICAL counts and fails for any CRITICAL finding. No vulnerability or lint
exceptions are used. It does not publish an image or deploy it.

Changed `Dockerfile` and `*.Dockerfile` paths other than the release matrix's
canonical Dockerfiles receive policy and Hadolint without a build, including
additional Dockerfiles inside a release context. Unapproved bases fail with
BASE-01. Use the catalog for reusable approvals; any local-only exception must
be explicitly reviewed in `dockerfile-exceptions.yaml` with an exact path,
pinned base(s), and rationale. These exceptions are reported in CI and never
apply to release builds, Hadolint, or vulnerability scans.

Policy accepts `support_ends: null` for a product without a published date.
Otherwise the base is supported through the given UTC calendar date; the gate
warns starting 30 days before that date and fails the day after it.

Catalog, Dockerfile policy, release matrix, or guardrail changes additionally
trigger policy-only checks for untouched contexts. Existing BASE-01/BASE-02
denials on unchanged Dockerfiles are reported, not treated as new failures, only
when the same denials are reproduced with the base revision's standards. All
new denials fail. This allows the guardrail to land before the reimage PRs:
unmodified legacy Dockerfiles still fail the full gate.

The weekly and manual rescan jobs use one commit from `demo-devops-reimage`:
they scan each catalog reference directly and rebuild and scan all 13 release
images for `linux/amd64`. Rescans scan even legacy images, regardless of policy
compliance, so they do not hide existing vulnerabilities. A CRITICAL finding
fails its job and is listed with the scan counts. GitHub requires the workflow
file on the repository's default branch to activate the schedule and enable
manual dispatch. After the stack lands on the release branch, sync the workflow
file to the default branch; the scan jobs still check out the release commit.

On linux/amd64 with Docker Buildx, `curl` and `jq`:

```bash
platform/standards/scripts/install-release-image-tools.sh "$HOME/.local/bin"
PATH="$HOME/.local/bin:$PATH" platform/standards/scripts/release-image-gate.sh web-app frontend/client-app
```

## Local use

```bash
platform/standards/scripts/policy-check.sh <app-dir> 599083837640.dkr.ecr.us-east-1.amazonaws.com/otterworks/<name> <tag>
platform/standards/scripts/kind-verify.sh  <app-dir> 599083837640.dkr.ecr.us-east-1.amazonaws.com/otterworks/<name> <tag>
```
