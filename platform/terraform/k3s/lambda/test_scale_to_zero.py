import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import boto3
import pytest
from botocore.exceptions import ClientError


@pytest.fixture
def lambdas(monkeypatch):
    ec2, cloudwatch = Mock(), Mock()
    monkeypatch.setattr(boto3, "client", lambda name, **kwargs: {"ec2": ec2, "cloudwatch": cloudwatch}[name])
    monkeypatch.setenv("INSTANCE_ID", "i-test")
    monkeypatch.setenv("DISTRIBUTION_ID", "distribution-test")
    monkeypatch.setenv("IDLE_MINUTES", "60")
    modules = []
    for name in ("wake", "idle_stop"):
        spec = importlib.util.spec_from_file_location(name, Path(__file__).parent / name / "index.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        modules.append(module)
    return *modules, ec2, cloudwatch


def set_instance(ec2, state, minutes=61, tags=()):
    instance = {
        "State": {"Name": state},
        "LaunchTime": datetime.now(timezone.utc) - timedelta(minutes=minutes),
        "Tags": [{"Key": key, "Value": value} for key, value in tags],
    }
    ec2.describe_instances.return_value = {"Reservations": [{"Instances": [instance]}]}


@pytest.mark.parametrize("state", ["stopped", "pending", "stopping"])
def test_wake_starts_only_stopped_instance(lambdas, state):
    wake, _, ec2, _ = lambdas
    set_instance(ec2, state)
    result = wake.handler({}, None)
    assert result["statusCode"] == 503
    assert result["headers"]["Retry-After"] == "5"
    assert result["headers"]["Cache-Control"] == "no-store"
    assert "Starting EC2 instance..." in result["body"]
    assert '<meta http-equiv="refresh" content="5">' in result["body"]
    if state == "stopped":
        ec2.start_instances.assert_called_once_with(InstanceIds=["i-test"])
    else:
        ec2.start_instances.assert_not_called()


@pytest.mark.parametrize("headers", [{"Host": "api-t-main.otterworks.app"}, {"accept": "application/json"}])
def test_wake_reports_start_race_as_json(lambdas, headers):
    wake, _, ec2, _ = lambdas
    set_instance(ec2, "stopped")
    ec2.start_instances.side_effect = ClientError({"Error": {"Code": "IncorrectInstanceState"}}, "StartInstances")
    result = wake.handler({"headers": headers}, None)
    assert result["statusCode"] == 503
    assert json.loads(result["body"])["phase"] == "starting_ec2"


def test_wake_distinguishes_booting_and_ready(lambdas, monkeypatch):
    wake, _, ec2, _ = lambdas
    set_instance(ec2, "running")
    connection = Mock()
    monkeypatch.setattr(wake, "OriginConnection", connection)
    connection.return_value.getresponse.side_effect = TimeoutError()
    assert "booting k8s" in wake.handler({}, None)["body"]
    assert json.loads(wake.handler({"headers": {"host": wake.API_HOST}}, None)["body"])["phase"] == "booting_k8s"
    connection.return_value.getresponse.side_effect = None
    connection.return_value.getresponse.return_value.status = 200
    result = wake.handler({"rawPath": "/files", "rawQueryString": "id=1"}, None)
    assert result["statusCode"] == 302
    assert result["headers"]["Location"] == "/files?id=1"
    connection.assert_called_with(wake.API_HOST, timeout=2)
    connection.return_value.request.assert_called_with("GET", "/health")
    ec2.start_instances.assert_not_called()


@pytest.mark.parametrize(
    ("state", "minutes", "tags", "event", "reason"),
    [
        ("stopped", 70, (), {}, "not_running"),
        ("running", 70, (("otterworks:keep-awake", "true"),), {}, "keep_awake_tag"),
        ("running", 5, (), {"force_check": True}, "within_grace_period"),
    ],
)
def test_idle_short_circuits(lambdas, state, minutes, tags, event, reason):
    _, idle, ec2, cloudwatch = lambdas
    set_instance(ec2, state, minutes, tags)
    assert idle.handler(event, None) == {"action": "noop", "reason": reason}
    cloudwatch.get_metric_statistics.assert_not_called()
    ec2.stop_instances.assert_not_called()


def test_idle_stops_only_without_traffic(lambdas):
    _, idle, ec2, cloudwatch = lambdas
    set_instance(ec2, "running")
    cloudwatch.get_metric_statistics.return_value = {"Datapoints": [{"Sum": 7}]}
    assert idle.handler({}, None) == {"action": "noop", "reason": "active_traffic", "requests": 7}
    ec2.stop_instances.assert_not_called()
    cloudwatch.get_metric_statistics.return_value = {"Datapoints": []}
    assert idle.handler({}, None) == {"action": "stopped", "requests": 0}
    ec2.stop_instances.assert_called_once_with(InstanceIds=["i-test"])


def test_idle_force_dry_run_and_metric_failure_never_stop(lambdas):
    _, idle, ec2, cloudwatch = lambdas
    set_instance(ec2, "running", minutes=5)
    cloudwatch.get_metric_statistics.return_value = {"Datapoints": []}
    assert idle.handler({"dry_run": True, "force_check": True}, None) == {
        "action": "would_stop", "reason": "idle", "requests": 0,
    }
    set_instance(ec2, "running")
    cloudwatch.get_metric_statistics.side_effect = RuntimeError("metrics unavailable")
    with pytest.raises(RuntimeError, match="metrics unavailable"):
        idle.handler({}, None)
    ec2.stop_instances.assert_not_called()
