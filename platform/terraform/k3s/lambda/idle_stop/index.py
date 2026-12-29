import os
from datetime import datetime, timedelta, timezone

import boto3


EC2 = boto3.client("ec2")
CLOUDWATCH = boto3.client("cloudwatch", region_name="us-east-1")


def handler(event, context):
    instance_id = os.environ["INSTANCE_ID"]
    result = EC2.describe_instances(InstanceIds=[instance_id])
    instance = result["Reservations"][0]["Instances"][0]
    if instance["State"]["Name"] != "running":
        return {"action": "noop", "reason": "not_running"}
    tags = {tag["Key"]: tag["Value"] for tag in instance.get("Tags", [])}
    if tags.get("otterworks:keep-awake") == "true":
        return {"action": "noop", "reason": "keep_awake_tag"}

    idle_minutes = int(os.environ["IDLE_MINUTES"])
    now = datetime.now(timezone.utc)
    since = now - timedelta(minutes=idle_minutes)
    dry_run = event.get("dry_run") is True
    if instance["LaunchTime"] > since and not (dry_run and event.get("force_check") is True):
        return {"action": "noop", "reason": "within_grace_period"}

    result = CLOUDWATCH.get_metric_statistics(
        Namespace="AWS/CloudFront",
        MetricName="Requests",
        Dimensions=[
            {"Name": "Region", "Value": "Global"},
            {"Name": "DistributionId", "Value": os.environ["DISTRIBUTION_ID"]},
        ],
        StartTime=since,
        EndTime=now,
        Period=300,
        Statistics=["Sum"],
    )
    requests = sum(point["Sum"] for point in result["Datapoints"])
    if requests > 0:
        return {"action": "noop", "reason": "active_traffic", "requests": requests}
    if dry_run:
        return {"action": "would_stop", "reason": "idle", "requests": 0}
    EC2.stop_instances(InstanceIds=[instance_id])
    return {"action": "stopped", "requests": 0}
