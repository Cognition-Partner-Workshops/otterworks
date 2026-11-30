import json
import logging
import os
from urllib.parse import parse_qs, urlsplit

import boto3

LOG = logging.getLogger(__name__)
LOG.setLevel(logging.INFO)

DEFAULT_PROBE_PATHS = {
    "announcements": "/api/announcements",
    "preferences": "/api/preferences/pre-traffic-probe",
    "feedback": "/api/feedback?userId=pre-traffic-probe",
}
DEFAULT_PROBE_PATH = "/health"


def _latest_published_version(lambda_client, function_name):
    versions = []
    marker = None
    while True:
        kwargs = {"FunctionName": function_name}
        if marker:
            kwargs["Marker"] = marker
        page = lambda_client.list_versions_by_function(**kwargs)
        for item in page.get("Versions") or []:
            ver = str(item.get("Version") or "")
            if ver.isdigit():
                versions.append(int(ver))
        marker = page.get("NextMarker")
        if not marker:
            break
    if not versions:
        raise ValueError(f"No published numeric versions found for {function_name}")
    return str(max(versions))


def _resolve_lambda_target(codedeploy_client, lambda_client, deployment_id):
    listed = codedeploy_client.list_deployment_targets(deploymentId=deployment_id)
    target_ids = listed.get("targetIds") or []
    if not target_ids:
        raise ValueError(f"No deployment targets found for deployment {deployment_id}")
    target_id = target_ids[0]
    target = codedeploy_client.get_deployment_target(
        deploymentId=deployment_id, targetId=target_id
    )
    lambda_target = (target.get("deploymentTarget") or {}).get("lambdaTarget") or {}
    fn_info = lambda_target.get("lambdaFunctionInfo") or {}

    name = str(fn_info.get("functionName") or "").strip()
    if not name and ":" in str(target_id):
        name = str(target_id).split(":", 1)[0].strip()
    if not name:
        raise ValueError("Unable to determine Lambda function name from CodeDeploy target")

    target_version = str(fn_info.get("targetVersion") or "").strip()
    if not target_version:
        target_version = _latest_published_version(lambda_client, name)
    return name, target_version


def _select_probe_target(deployment_group, function_name, env):
    probe_paths = dict(DEFAULT_PROBE_PATHS)
    override = (env.get("PROBE_PATHS_JSON") or "").strip()
    if override:
        parsed = json.loads(override)
        if isinstance(parsed, dict):
            probe_paths.update({str(k): str(v) for k, v in parsed.items()})
    if deployment_group and deployment_group in probe_paths:
        return probe_paths[deployment_group]
    for ctx, path in probe_paths.items():
        if function_name.endswith(f"-{ctx}"):
            return path
    return env.get("DEFAULT_PROBE_PATH") or DEFAULT_PROBE_PATH


def _build_probe_event(raw_target):
    parts = urlsplit(raw_target)
    path = parts.path or "/"
    raw_query = parts.query or ""
    query_params = {k: v[0] for k, v in parse_qs(raw_query, keep_blank_values=True).items()}
    return {
        "version": "2.0",
        "routeKey": f"GET {path}",
        "rawPath": path,
        "rawQueryString": raw_query,
        "httpMethod": "GET",
        "path": path,
        "headers": {"Accept": "application/json"},
        "queryStringParameters": query_params or None,
        "requestContext": {
            "http": {
                "method": "GET",
                "path": path,
                "protocol": "HTTP/1.1",
                "sourceIp": "127.0.0.1",
                "userAgent": "codedeploy-pre-traffic-hook",
            }
        },
        "isBase64Encoded": False,
    }


def _evaluate_target_version(codedeploy_client, lambda_client, deployment_id, env):
    deployment = codedeploy_client.get_deployment(deploymentId=deployment_id)
    info = deployment.get("deploymentInfo") or {}
    function_name, target_version = _resolve_lambda_target(
        codedeploy_client, lambda_client, deployment_id
    )

    allowed_prefix = (env.get("ALLOWED_FUNCTION_PREFIX") or "").strip()
    if allowed_prefix and not function_name.startswith(allowed_prefix):
        raise ValueError(
            f"Target function {function_name!r} does not match allowed prefix {allowed_prefix!r}"
        )

    probe_target = _select_probe_target(info.get("deploymentGroupName"), function_name, env)
    probe_event = _build_probe_event(probe_target)
    qualifier_ref = f"{function_name}:{target_version}"

    response = lambda_client.invoke(
        FunctionName=qualifier_ref,
        InvocationType="RequestResponse",
        Payload=json.dumps(probe_event).encode("utf-8"),
    )
    invoke_status = response.get("StatusCode")
    if invoke_status != 200:
        return False, f"lambda invoke status {invoke_status} for {qualifier_ref}"
    if response.get("FunctionError"):
        return False, f"lambda FunctionError={response['FunctionError']} for {qualifier_ref}"

    raw_payload = response["Payload"].read()
    if isinstance(raw_payload, bytes):
        raw_payload = raw_payload.decode("utf-8")
    payload = json.loads(raw_payload)
    if not isinstance(payload, dict):
        return False, f"non-object response payload from {qualifier_ref}"

    status_code = payload.get("statusCode")
    if not isinstance(status_code, int) or isinstance(status_code, bool):
        return False, f"missing integer statusCode from {qualifier_ref}: {status_code!r}"
    if 200 <= status_code < 300:
        return True, f"probe GET {probe_target} on {qualifier_ref} returned {status_code}"
    return False, f"probe GET {probe_target} on {qualifier_ref} returned {status_code}"


def handle(event, _context, codedeploy_client=None, lambda_client=None, env=None):
    env = os.environ if env is None else env
    codedeploy_client = codedeploy_client or boto3.client("codedeploy")
    lambda_client = lambda_client or boto3.client("lambda")

    deployment_id = event.get("DeploymentId")
    execution_id = event.get("LifecycleEventHookExecutionId")
    if not deployment_id or not execution_id:
        raise ValueError("Event must contain DeploymentId and LifecycleEventHookExecutionId")

    status = "Failed"
    detail = "uninitialized"
    try:
        ok, detail = _evaluate_target_version(codedeploy_client, lambda_client, deployment_id, env)
        status = "Succeeded" if ok else "Failed"
    except Exception as exc:  # noqa: BLE001
        detail = f"hook exception: {exc}"
        LOG.exception("Pre-traffic hook failed for deployment %s", deployment_id)
    finally:
        LOG.info(
            "Pre-traffic hook result deployment=%s execution=%s status=%s detail=%s",
            deployment_id,
            execution_id,
            status,
            detail,
        )
        codedeploy_client.put_lifecycle_event_hook_execution_status(
            deploymentId=deployment_id,
            lifecycleEventHookExecutionId=execution_id,
            status=status,
        )

    return {"deploymentId": deployment_id, "status": status, "detail": detail}


def handler(event, context):
    return handle(event, context)
