#!/usr/bin/env bash
# ------------------------------------------------------------------------------
# OtterWorks - Dev Spin-up (companion to teardown-dev.sh)
#
# Brings the environment back after a teardown:
#   1. Re-applies the platform layer (VPC/EKS/ECR) -> recreates the EKS cluster
#      (SPOT, single node per environments/dev.tfvars).
#   2. Re-applies the application infra layer (refreshes IRSA trust for the new
#      OIDC provider). Requires DB_PASSWORD; resets the RDS master password in
#      place to the value you pass.
#   3. Configures kubectl and deploys the services via Helm.
#
# By default it REUSES the golden :main images in ECR (fast) and does NOT
# rebuild. Pass --build to rebuild + push all images from source.
#
# Usage:
#   AWS_ACCOUNT_ID=<id> DB_PASSWORD=<pw> ./scripts/spinup-dev.sh
#   AWS_ACCOUNT_ID=<id> DB_PASSWORD=<pw> ./scripts/spinup-dev.sh --build
#   AWS_ACCOUNT_ID=<id> DB_PASSWORD=<pw> ./scripts/spinup-dev.sh --skip-deploy
#
# Env: AWS_ACCOUNT_ID (required), DB_PASSWORD (required for app infra or deploy),
#      AWS_REGION (default us-east-1), NAMESPACE (default otterworks).
# ------------------------------------------------------------------------------
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

AWS_REGION="${AWS_REGION:-us-east-1}"
AWS_ACCOUNT_ID="${AWS_ACCOUNT_ID:?ERROR: AWS_ACCOUNT_ID must be set}"
EKS_CLUSTER="${EKS_CLUSTER:-otterworks-dev}"
NAMESPACE="${NAMESPACE:-otterworks}"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
log()  { echo -e "${GREEN}[spinup]${NC} $*"; }
warn() { echo -e "${YELLOW}[spinup]${NC} $*"; }
err()  { echo -e "${RED}[spinup]${NC} $*" >&2; }

DO_BUILD=false
SKIP_INFRA=false
SKIP_DEPLOY=false
for arg in "$@"; do
  case "$arg" in
    --build) DO_BUILD=true ;;
    --skip-infra) SKIP_INFRA=true ;;
    --skip-deploy) SKIP_DEPLOY=true ;;
    *) err "Unknown argument: $arg"; exit 1 ;;
  esac
done

for bin in aws terraform kubectl helm; do
  command -v "$bin" >/dev/null 2>&1 || { err "$bin not found"; exit 1; }
done

if [ "${SKIP_INFRA}" = false ] || [ "${SKIP_DEPLOY}" = false ]; then
  DB_PASSWORD="${DB_PASSWORD:?ERROR: DB_PASSWORD must be set when applying app infrastructure or deploying services}"
fi

# ---------- Step 1: Platform (recreate EKS) ----------
log "Applying platform layer (VPC/EKS/ECR)..."
terraform -chdir="${REPO_ROOT}/platform/terraform" init -input=false
terraform -chdir="${REPO_ROOT}/platform/terraform" apply \
  -var-file=environments/dev.tfvars -auto-approve -input=false

# ---------- Step 2: App infra (refresh IRSA for new OIDC) ----------
if [ "${SKIP_INFRA}" = false ]; then
  log "Applying application infra layer (refreshes IRSA trust; resets RDS password)..."
  terraform -chdir="${REPO_ROOT}/infrastructure/terraform" init -input=false
  terraform -chdir="${REPO_ROOT}/infrastructure/terraform" apply \
    -var="db_password=${DB_PASSWORD}" -auto-approve -input=false
else
  warn "Skipping app infra apply (--skip-infra); IRSA may be stale if OIDC changed."
fi

# ---------- Step 3: kubectl + namespace ----------
log "Configuring kubectl for ${EKS_CLUSTER}..."
aws eks update-kubeconfig --name "${EKS_CLUSTER}" --region "${AWS_REGION}" --alias "${EKS_CLUSTER}"
kubectl create namespace "${NAMESPACE}" --dry-run=client -o yaml | kubectl apply -f -

if [ "${SKIP_DEPLOY}" = true ]; then
  log "Infra is up. Skipping app deploy (--skip-deploy). Cluster ready:"
  kubectl get nodes
  exit 0
fi

# ---------- Step 4: Deploy ----------
if [ "${DO_BUILD}" = true ]; then
  log "Rebuilding + pushing all images, then deploying (delegating to deploy-dev.sh)..."
  deploy_args=(--skip-terraform)
else
  log "Deploying with golden :main ECR images (delegating to deploy-dev.sh)..."
  deploy_args=(--skip-terraform --reuse-latest)
fi

AWS_ACCOUNT_ID="${AWS_ACCOUNT_ID}" DB_PASSWORD="${DB_PASSWORD:-}" \
  exec "${REPO_ROOT}/scripts/deploy-dev.sh" "${deploy_args[@]}"
