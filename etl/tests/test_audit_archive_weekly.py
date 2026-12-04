"""Both S3 writes in audit_archive_weekly.py must pin the bucket owner (Sonar python:S7608)."""
import configparser
import importlib.util
import os
from unittest import mock

import pytest
from botocore.exceptions import ClientError

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "scripts", "audit_archive_weekly.py")
CALLER_ACCOUNT = "111122223333"
EVENTS = [{"event_id": "e1", "timestamp": "2020-01-01T00:00:00Z"}]


def loadScript():
    spec = importlib.util.spec_from_file_location("audit_archive_weekly", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def runJob(tmp_path, configuredOwner="", putError=None):
    configPath = tmp_path / "config.ini"
    configPath.write_text(
        "[aws]\naccess_key = k\nsecret_key = s\nregion = us-east-1\n"
        "[s3]\narchive_bucket = otterworks-audit-archive\n"
        f"expected_bucket_owner = {configuredOwner}\n"
    )
    realRead = configparser.ConfigParser.read

    s3Client = mock.MagicMock()
    if putError:
        s3Client.put_object.side_effect = putError
    stsClient = mock.MagicMock()
    stsClient.get_caller_identity.return_value = {"Account": CALLER_ACCOUNT}
    table = mock.MagicMock()
    table.scan.return_value = {"Items": list(EVENTS)}
    dynamodb = mock.MagicMock()
    dynamodb.Table.return_value = table

    module = loadScript()
    with mock.patch.object(
        configparser.ConfigParser, "read", lambda self, _path: realRead(self, str(configPath))
    ), mock.patch.object(
        module.boto3, "client", lambda name, **_kw: {"s3": s3Client, "sts": stsClient}[name]
    ), mock.patch.object(module.boto3, "resource", lambda *_a, **_kw: dynamodb):
        module.main()
    return s3Client, table


def test_both_writes_pin_configured_owner(tmp_path):
    s3Client, _ = runJob(tmp_path, configuredOwner="444455556666")
    calls = s3Client.put_object.call_args_list
    assert len(calls) == 2
    assert [c.kwargs.get("ExpectedBucketOwner") for c in calls] == ["444455556666"] * 2


def test_owner_defaults_to_caller_account(tmp_path):
    s3Client, _ = runJob(tmp_path)
    calls = s3Client.put_object.call_args_list
    assert [c.kwargs.get("ExpectedBucketOwner") for c in calls] == [CALLER_ACCOUNT] * 2


def test_invalid_owner_is_rejected_before_any_write(tmp_path):
    with pytest.raises(ValueError):
        runJob(tmp_path, configuredOwner="not-an-account")


def test_owner_mismatch_stops_before_dynamodb_delete(tmp_path):
    denied = ClientError({"Error": {"Code": "AccessDenied", "Message": "Access Denied"}}, "PutObject")
    table = mock.MagicMock()
    with pytest.raises(ClientError):
        _, table = runJob(tmp_path, putError=denied)
    table.batch_writer.assert_not_called()
