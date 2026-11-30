#!/usr/bin/env python3
"""Arm or disarm faults in the isolated on-call tenant."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import threading
import time

from load_document import document_token

NAMESPACE = "otterworks-oncall"
ROOT = Path(__file__).resolve().parent
OOM = {"document-service": 8083, "collab-service": 8084}
CONFIG = {"file-service": "REDIS_HOST", "auth-service": "SPRING_DATASOURCE_URL"}
STARTUP = {"analytics-service", "report-service"}
ROLLOUT_MARKER = "oncall.otterworks.app/rollout"
CACHE_FLAG = "chaos:document-service:render_cache"


class Tenant:
    def __init__(self, context):
        self.context = context
        self.command = ["kubectl", "--context", context, "-n", NAMESPACE]
        namespace = self.get("namespace", NAMESPACE)
        annotations = namespace["metadata"].get("annotations", {})
        if annotations.get("demo/attendee-id") != "oncall" or not annotations.get("demo/expires-at"):
            raise ValueError(f"{NAMESPACE} is not a registered, expiring on-call tenant")

    def k(self, *args, **kwargs):
        return subprocess.check_output(self.command + list(args), text=True, **kwargs)

    def get(self, resource, name):
        return json.loads(self.k("get", resource, name, "-o", "json"))

    def patch(self, resource, name, value):
        self.k("patch", resource, name, "--type=merge", "--patch-file=/dev/stdin",
               input=json.dumps(value))

    def redis(self, *args):
        return self.k("exec", "deployment/redis", "--", "redis-cli", *args)

    def wait_ready(self, service):
        self.k("rollout", "status", f"deployment/{service}", "--timeout=120s")

    def set_armed(self, service, arm):
        name = f"oncall-armed-{service}"
        if arm:
            self.k("apply", "-f", "-", input=json.dumps({
                "apiVersion": "v1", "kind": "ConfigMap",
                "metadata": {"name": name, "namespace": NAMESPACE},
            }))
        else:
            self.k("delete", "configmap", name, "--ignore-not-found")

    @contextmanager
    def forward(self, service, port):
        with subprocess.Popen(
            self.command + ["port-forward", "--address=127.0.0.1",
                            f"deployment/{service}", f":{port}"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        ) as process:
            try:
                if not select.select([process.stdout], [], [], 15)[0]:
                    raise RuntimeError(f"Timed out opening a port-forward for {service}")
                line = process.stdout.readline().decode()
                match = re.match(r"Forwarding from 127\.0\.0\.1:(\d+)", line)
                if not match:
                    raise RuntimeError(f"Could not open port-forward for {service}: {line.strip()}")
                def drain():
                    for _ in process.stdout:
                        pass
                threading.Thread(target=drain, daemon=True).start()
                yield f"http://127.0.0.1:{match.group(1)}"
            finally:
                process.terminate()


def config_rollout(tenant, service, arm):
    key = CONFIG[service]
    name = f"{service}-config"
    current = tenant.get("configmap", name)
    tenant.set_armed(service, arm)
    if arm and key in current["data"]:
        tenant.patch("configmap", name, {"data": {key: None}})
    elif not arm and key not in current["data"]:
        desired = json.loads(subprocess.check_output(
            ["helm", "--kube-context", tenant.context, "-n", NAMESPACE, "get",
             "values", service, "-o", "json"], text=True,
        ))
        if not desired.get("config", {}).get(key):
            raise ValueError(f"Helm release {service} has no original {key} to restore")
        tenant.patch("configmap", name, {"data": {key: desired["config"][key]}})
    tenant.patch("deployment", service, {"spec": {"template": {"metadata": {
        "annotations": {ROLLOUT_MARKER: "legacy-config" if arm else None},
    }}}})
    print(f"{service}: {key} {'removed' if arm else 'restored'}")


def slow_start(tenant, service, arm):
    setting = {"name": "STARTUP_WARMUP_SECONDS"}
    setting.update({"value": "85"} if arm else {"$patch": "delete"})
    tenant.set_armed(service, arm)
    print(tenant.k("patch", "deployment", service, "--type=strategic", "--patch-file=/dev/stdin",
                   input=json.dumps({"spec": {"template": {"spec": {"containers": [{
                       "name": service, "env": [setting],
                       "livenessProbe": {"failureThreshold": 3 if arm else 6},
                   }]}}}})).strip())


def load(tenant, service, arm):
    is_document = service == "document-service"
    env = os.environ.copy()
    if is_document:
        command = [sys.executable, str(ROOT / "load_document.py")]
    else:
        command = ["node", str(ROOT / "load_collab.cjs")]

    def use_fixture_token():
        token = document_token(env) if is_document else env.get("ONCALL_ACCESS_TOKEN")
        env.pop("ONCALL_DOCUMENT_JWT_SECRET", None)
        env.pop("ONCALL_DOCUMENT_USER_ID", None)
        if token:
            env["ONCALL_ACCESS_TOKEN"] = token
        return token

    context_id = hashlib.sha256(tenant.context.encode()).hexdigest()[:12]
    state = Path.home() / ".cache" / "otterworks-oncall" / context_id / service
    state.mkdir(parents=True, exist_ok=True)
    stop, dirty = state / "stop", state / "dirty"
    if not arm:
        stop.touch()
    with (state / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (fcntl.LOCK_NB if arm else 0))
        except BlockingIOError:
            print(f"{service}: load is already running")
            return
        if not arm:
            tenant.set_armed(service, False)
            if is_document:
                tenant.redis("DEL", CACHE_FLAG)
            if dirty.exists():
                tenant.k("rollout", "restart", f"deployment/{service}")
                tenant.wait_ready(service)
                if is_document and use_fixture_token():
                    with tenant.forward(service, OOM[service]) as url:
                        subprocess.run(command + [url, "--cleanup"], check=True, env=env)
                dirty.unlink()
            print(f"{service}: load stopped and runtime cache reset")
            return
        if dirty.exists():
            print(f"{service}: disarm the previous run before starting another")
            return
        if not use_fixture_token():
            raise ValueError("Set ONCALL_ACCESS_TOKEN or configure an on-call document fixture")
        stop.unlink(missing_ok=True)
        tenant.wait_ready(service)
        deployment = tenant.get("deployment", service)
        container = deployment["spec"]["template"]["spec"]["containers"][0]
        print(f"{service}: memory limit {container['resources']['limits']['memory']}", flush=True)
        with tenant.forward(service, OOM[service]) as url:
            if is_document:
                subprocess.run(command + [url, "--check-auth"], check=True, env=env)
            dirty.touch()
            tenant.set_armed(service, True)
            if is_document:
                tenant.redis("SETEX", CACHE_FLAG, "240", "1")
            with subprocess.Popen(command + [url], env=env) as process:
                try:
                    deadline = time.monotonic() + 175
                    while process.poll() is None and not stop.exists() and time.monotonic() < deadline:
                        time.sleep(0.25)
                    if process.returncode not in (0, None):
                        raise RuntimeError(
                            f"{service} load interrupted (exit {process.returncode}); "
                            "check pod status and events for OOMKilled"
                        )
                finally:
                    if process.poll() is None:
                        process.terminate()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", required=True)
    parser.add_argument("action", choices=["arm", "disarm"])
    parser.add_argument("pattern", choices=["oom", "config", "startup"])
    parser.add_argument("service")
    args = parser.parse_args()
    functions = {"oom": (OOM, load), "config": (CONFIG, config_rollout),
                 "startup": (STARTUP, slow_start)}
    services, run = functions[args.pattern]
    if args.service not in services:
        parser.error(f"{args.pattern} services: {', '.join(sorted(services))}")
    try:
        tenant = Tenant(args.context)
        config = tenant.get("configmap", f"{args.service}-config").get("data", {})
        if config.get("ONCALL_BASELINE_ENABLED") != "true":
            raise ValueError(f"{args.service} does not have the on-call overlay enabled")
        run(tenant, args.service, args.action == "arm")
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
