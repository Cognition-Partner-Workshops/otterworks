#!/usr/bin/env bash
set -euo pipefail

run_token=${1:-}
if [[ ! $run_token =~ ^CSEC_[0-9]{8}[A-Z]$ ]]; then
    printf 'Usage: %s CSEC_YYYYMMDDL\n' "$0" >&2
    exit 2
fi
export AWS_DEFAULT_REGION=us-east-1 AWS_REGION=us-east-1 AWS_PAGER=''
prefix="${run_token,,}"
prefix="${prefix/_/-}"
account="$(aws sts get-caller-identity --query Account --output text)"
if [[ $account != 599083837640 ]]; then
    printf 'Unexpected AWS account: %s\n' "$account" >&2
    exit 2
fi

report() {
    local label=$1 output
    shift
    output="$(aws "$@" --output json)"
    jq -cn --arg name "$label" --argjson resources "$output" '{($name):$resources}'
}

printf 'Inventory for %s in account %s\n' "$run_token" "$account"
# shellcheck disable=SC2016
regions="$(aws ec2 describe-regions --all-regions \
    --query 'Regions[?OptInStatus!=`not-opted-in`].RegionName' --output text)"
for region in $regions; do
    report "tagged:$region" resourcegroupstaggingapi get-resources --region "$region" \
        --tag-filters "Key=run_token,Values=$run_token" \
        --query 'ResourceTagMappingList[].ResourceARN'
done

report iam_roles iam list-roles \
    --query "Roles[?starts_with(RoleName, '$prefix-') || starts_with(RoleName, 'otterworks-$prefix-')].Arn"
report iam_policies iam list-policies --scope Local \
    --query "Policies[?starts_with(PolicyName, '$prefix-') || starts_with(PolicyName, 'otterworks-$prefix-')].Arn"
report oidc_provider iam list-open-id-connect-providers \
    --query "OpenIDConnectProviderList[?Arn=='arn:aws:iam::$account:oidc-provider/partner-workshops.devinenterprise.com'].Arn"
report ecr_repositories ecr describe-repositories \
    --query "repositories[?starts_with(repositoryName, '$prefix/')].repositoryArn"
report rds_clusters rds describe-db-clusters \
    --query "DBClusters[?starts_with(DBClusterIdentifier, '$prefix-')].DBClusterArn"
report rds_instances rds describe-db-instances \
    --query "DBInstances[?starts_with(DBInstanceIdentifier, '$prefix-')].DBInstanceArn"
report secrets secretsmanager list-secrets --include-planned-deletion \
    --filters "Key=name,Values=$prefix/" --query 'SecretList[].ARN'
report vpcs ec2 describe-vpcs --filters "Name=tag:run_token,Values=$run_token" --query 'Vpcs[].VpcId'
report security_groups ec2 describe-security-groups --filters "Name=tag:run_token,Values=$run_token" \
    --query 'SecurityGroups[].GroupId'
# shellcheck disable=SC2016
report terraform_state s3api list-object-versions --bucket otterworks-terraform-state --prefix "$prefix/" \
    --query '{versions:not_null(Versions[].Key, `[]`),delete_markers:not_null(DeleteMarkers[].Key, `[]`)}'
