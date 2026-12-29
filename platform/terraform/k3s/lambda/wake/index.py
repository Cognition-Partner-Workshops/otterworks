import http.client
import json
import os
import socket
from urllib.parse import quote

import boto3
from botocore.exceptions import ClientError


API_HOST = "api-t-main.otterworks.app"
EC2 = boto3.client("ec2")


class OriginConnection(http.client.HTTPSConnection):
    def connect(self):
        sock = socket.create_connection((os.environ["ORIGIN_IP"], self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except OSError:
            sock.close()
            raise


def origin_ready():
    connection = OriginConnection(API_HOST, timeout=2)
    try:
        connection.request("GET", "/health")
        return connection.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def waking_response(event, state):
    phase, message = (
        ("booting_k8s", "booting k8s")
        if state == "running"
        else ("starting_ec2", "Starting EC2 instance...")
    )
    headers = {key.lower(): value for key, value in (event.get("headers") or {}).items()}
    accept = headers.get("accept", "").lower()
    host = headers.get("host", "").split(":")[0].lower()
    response = {"statusCode": 503, "headers": {"Cache-Control": "no-store", "Retry-After": "5"}}
    if host == API_HOST or ("application/json" in accept and "text/html" not in accept):
        response["headers"]["Content-Type"] = "application/json"
        response["body"] = json.dumps(
            {"status": "waking", "phase": phase, "instance_state": state, "message": message}
        )
    else:
        response["headers"]["Content-Type"] = "text/html; charset=utf-8"
        response["body"] = f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="5">
<title>OtterWorks is starting</title>
<style>
body {{ margin: 0; min-height: 100vh; display: grid; place-items: center;
       background: #edf6f5; color: #153c3b; font: 1rem system-ui, sans-serif; }}
main {{ background: white; border-radius: 1rem; padding: 2rem; margin: 1rem; }}
</style>
<main><h1>{message}</h1>
<p>OtterWorks is starting. This page refreshes every 5 seconds.</p></main>
</html>"""
    return response


def redirect(event):
    path = "/" + (event.get("rawPath") or "/").lstrip("/")
    location = quote(path, safe="/%:@!$&'()*+,;=-._~")
    if query := event.get("rawQueryString"):
        location += "?" + quote(query, safe="/?%:@!$&'()*+,;=-._~")
    return {"statusCode": 302, "headers": {"Location": location, "Cache-Control": "no-store"}, "body": ""}


def handler(event, context):
    instance_id = os.environ["INSTANCE_ID"]
    result = EC2.describe_instances(InstanceIds=[instance_id])
    state = result["Reservations"][0]["Instances"][0]["State"]["Name"]
    if state == "stopped":
        try:
            EC2.start_instances(InstanceIds=[instance_id])
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "IncorrectInstanceState":
                raise
    if state == "running" and origin_ready():
        return redirect(event)
    return waking_response(event, state)
