import io
import json
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
if "boto3" not in sys.modules:
    stub = types.ModuleType("boto3")
    stub.client = lambda *_args, **_kwargs: None
    sys.modules["boto3"] = stub

import handler  # noqa: E402


class FakeCodeDeploy:
    def __init__(
        self,
        group="announcements",
        fn_name=None,
        current_v="1",
        target_v="2",
        target_ids=None,
        description="",
        get_error=None,
    ):
        self.group = group
        self.fn_name = fn_name
        self.current_v = current_v
        self.target_v = target_v
        self.target_ids = ["target-1"] if target_ids is None else target_ids
        self.description = description
        self.get_error = get_error
        self.statuses = []

    def get_deployment(self, deploymentId):
        if self.get_error is not None:
            raise self.get_error
        return {
            "deploymentInfo": {
                "deploymentId": deploymentId,
                "deploymentGroupName": self.group,
                "description": self.description,
                "revision": {"revisionType": "AppSpecContent", "appSpecContent": {"sha256": "abc"}},
            }
        }

    def list_deployment_targets(self, deploymentId):
        return {"targetIds": list(self.target_ids)}

    def get_deployment_target(self, deploymentId, targetId):
        fn_info = {}
        if self.fn_name is not None:
            fn_info["functionName"] = self.fn_name
        if self.current_v is not None:
            fn_info["currentVersion"] = self.current_v
        if self.target_v is not None:
            fn_info["targetVersion"] = self.target_v
        return {
            "deploymentTarget": {
                "deploymentTargetType": "LambdaTarget",
                "lambdaTarget": {
                    "deploymentId": deploymentId,
                    "targetId": targetId,
                    "lambdaFunctionInfo": fn_info,
                },
            }
        }

    def put_lifecycle_event_hook_execution_status(
        self, deploymentId, lifecycleEventHookExecutionId, status
    ):
        self.statuses.append(
            {
                "deploymentId": deploymentId,
                "lifecycleEventHookExecutionId": lifecycleEventHookExecutionId,
                "status": status,
            }
        )
        return {"lifecycleEventHookExecutionId": lifecycleEventHookExecutionId}


class FakeLambda:
    def __init__(self, response=None, invoke_error=None, versions=None):
        self.response = response
        self.invoke_error = invoke_error
        self.versions = ["$LATEST", "1", "2"] if versions is None else versions
        self.calls = []

    def list_versions_by_function(self, **_kwargs):
        return {"Versions": [{"Version": v} for v in self.versions]}

    def invoke(self, **kwargs):
        self.calls.append(kwargs)
        if self.invoke_error is not None:
            raise self.invoke_error
        return self.response


def _lambda_response(body, status_code=200, function_error=None):
    resp = {
        "StatusCode": status_code,
        "Payload": io.BytesIO(json.dumps(body).encode("utf-8")),
    }
    if function_error is not None:
        resp["FunctionError"] = function_error
    return resp


class PreTrafficHookTest(unittest.TestCase):
    def test_healthy_target_reports_succeeded(self):
        cd = FakeCodeDeploy("announcements", "lp-20261130-c7-announcements", "2", "3")
        lam = FakeLambda(_lambda_response({"statusCode": 200, "body": "[]"}))

        result = handler.handle(
            {"DeploymentId": "d-1", "LifecycleEventHookExecutionId": "exec-1"},
            None,
            codedeploy_client=cd,
            lambda_client=lam,
            env={"ALLOWED_FUNCTION_PREFIX": "lp-20261130-c7-"},
        )

        self.assertEqual(result["status"], "Succeeded")
        self.assertEqual(
            cd.statuses,
            [{"deploymentId": "d-1", "lifecycleEventHookExecutionId": "exec-1", "status": "Succeeded"}],
        )
        self.assertEqual(len(lam.calls), 1)
        self.assertEqual(lam.calls[0]["FunctionName"], "lp-20261130-c7-announcements:3")
        payload = json.loads(lam.calls[0]["Payload"].decode("utf-8"))
        self.assertEqual(payload["rawPath"], "/api/announcements")
        self.assertEqual(payload["httpMethod"], "GET")

    def test_faulty_500_response_reports_failed(self):
        cd = FakeCodeDeploy("announcements", "lp-20261130-c7-announcements", "2", "4")
        lam = FakeLambda(_lambda_response({"statusCode": 500, "body": "{\"error\":\"Internal Server Error\"}"}))

        result = handler.handle(
            {"DeploymentId": "d-2", "LifecycleEventHookExecutionId": "exec-2"},
            None,
            codedeploy_client=cd,
            lambda_client=lam,
            env={},
        )

        self.assertEqual(result["status"], "Failed")
        self.assertEqual(cd.statuses[-1]["status"], "Failed")

    def test_function_error_reports_failed(self):
        cd = FakeCodeDeploy("preferences", "lp-20261130-c7-preferences", "1", "2")
        lam = FakeLambda(_lambda_response({"errorMessage": "boom"}, function_error="Unhandled"))

        result = handler.handle(
            {"DeploymentId": "d-3", "LifecycleEventHookExecutionId": "exec-3"},
            None,
            codedeploy_client=cd,
            lambda_client=lam,
            env={},
        )

        self.assertEqual(result["status"], "Failed")
        self.assertEqual(cd.statuses[-1]["status"], "Failed")
        payload = json.loads(lam.calls[0]["Payload"].decode("utf-8"))
        self.assertEqual(payload["rawPath"], "/api/preferences/pre-traffic-probe")

    def test_feedback_probe_includes_query_string(self):
        cd = FakeCodeDeploy("feedback", "lp-20261130-c7-feedback", "1", "2")
        lam = FakeLambda(_lambda_response({"statusCode": 200, "body": "[]"}))

        result = handler.handle(
            {"DeploymentId": "d-4", "LifecycleEventHookExecutionId": "exec-4"},
            None,
            codedeploy_client=cd,
            lambda_client=lam,
            env={},
        )

        self.assertEqual(result["status"], "Succeeded")
        payload = json.loads(lam.calls[0]["Payload"].decode("utf-8"))
        self.assertEqual(payload["rawPath"], "/api/feedback")
        self.assertEqual(payload["rawQueryString"], "userId=pre-traffic-probe")
        self.assertEqual(payload["queryStringParameters"], {"userId": "pre-traffic-probe"})

    def test_invoke_exception_still_reports_failed(self):
        cd = FakeCodeDeploy("announcements", "lp-20261130-c7-announcements", "1", "2")
        lam = FakeLambda(invoke_error=RuntimeError("network timeout"))

        result = handler.handle(
            {"DeploymentId": "d-5", "LifecycleEventHookExecutionId": "exec-5"},
            None,
            codedeploy_client=cd,
            lambda_client=lam,
            env={},
        )

        self.assertEqual(result["status"], "Failed")
        self.assertEqual(cd.statuses[-1]["status"], "Failed")

    def test_prefix_mismatch_reports_failed_without_invoking(self):
        cd = FakeCodeDeploy("announcements", "other-run-announcements", "1", "2")
        lam = FakeLambda(_lambda_response({"statusCode": 200}))

        result = handler.handle(
            {"DeploymentId": "d-6", "LifecycleEventHookExecutionId": "exec-6"},
            None,
            codedeploy_client=cd,
            lambda_client=lam,
            env={"ALLOWED_FUNCTION_PREFIX": "lp-20261130-c7-"},
        )

        self.assertEqual(result["status"], "Failed")
        self.assertEqual(lam.calls, [])
        self.assertEqual(cd.statuses[-1]["status"], "Failed")

    def test_missing_deployment_targets_reports_failed(self):
        cd = FakeCodeDeploy("announcements", "lp-20261130-c7-announcements", "1", "2", target_ids=[])
        lam = FakeLambda(_lambda_response({"statusCode": 200}))

        result = handler.handle(
            {"DeploymentId": "d-7", "LifecycleEventHookExecutionId": "exec-7"},
            None,
            codedeploy_client=cd,
            lambda_client=lam,
            env={},
        )

        self.assertEqual(result["status"], "Failed")
        self.assertEqual(lam.calls, [])

    def test_resolves_target_from_target_id_and_description_when_fn_info_omitted(self):
        cd = FakeCodeDeploy(
            "announcements",
            fn_name=None,
            current_v=None,
            target_v=None,
            target_ids=["lp-20261130-c7-announcements:live"],
            description="lp-deploy announcements v2 target_version=2",
        )
        lam = FakeLambda(_lambda_response({"statusCode": 200, "body": "[]"}))

        result = handler.handle(
            {"DeploymentId": "d-8", "LifecycleEventHookExecutionId": "exec-8"},
            None,
            codedeploy_client=cd,
            lambda_client=lam,
            env={"ALLOWED_FUNCTION_PREFIX": "lp-20261130-c7-"},
        )

        self.assertEqual(result["status"], "Succeeded")
        self.assertEqual(lam.calls[0]["FunctionName"], "lp-20261130-c7-announcements:2")

    def test_missing_target_version_fails_closed_without_invoking(self):
        cd = FakeCodeDeploy(
            "announcements",
            fn_name=None,
            current_v=None,
            target_v=None,
            target_ids=["lp-20261130-c7-announcements:live"],
            description="no version tag here",
        )
        lam = FakeLambda(_lambda_response({"statusCode": 200, "body": "[]"}))

        result = handler.handle(
            {"DeploymentId": "d-9", "LifecycleEventHookExecutionId": "exec-9"},
            None,
            codedeploy_client=cd,
            lambda_client=lam,
            env={"ALLOWED_FUNCTION_PREFIX": "lp-20261130-c7-"},
        )

        self.assertEqual(result["status"], "Failed")
        self.assertEqual(lam.calls, [])
        self.assertEqual(cd.statuses[-1]["status"], "Failed")

    def test_missing_event_ids_raises_value_error(self):
        cd = FakeCodeDeploy()
        lam = FakeLambda()
        with self.assertRaises(ValueError):
            handler.handle({}, None, codedeploy_client=cd, lambda_client=lam, env={})


if __name__ == "__main__":
    unittest.main()
