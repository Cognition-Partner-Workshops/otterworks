#!/usr/bin/env python3
import argparse
import fcntl
import hashlib
import http.client
import json
import math
import os
import re
import select
import signal
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


LOOPBACK = "127.0.0.1"
PROBE_PATH = "/api/announcements"
TARGET_HEADER = "X-LP-Rehearsal-Target"
GATE_FILE = Path(__file__).with_name("lp-local-gates.json").resolve()
FROZEN_GATES_SHA256 = "491896e421418d18517c0348f478c1917717d4b1d17966a5a32a31ad195909e9"
STRIP_HEADERS = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "proxy-connection",
    "te", "trailer", "transfer-encoding", "upgrade", "content-length", TARGET_HEADER.lower(),
}


def frozen_gates():
    raw = GATE_FILE.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    repo = GATE_FILE.parent.parent
    committed = subprocess.check_output(["git", "-C", repo, "show", "HEAD:scripts/lp-local-gates.json"])
    if digest != FROZEN_GATES_SHA256 or raw != committed:
        raise ValueError("gates differ from the committed freeze")
    return json.loads(raw), digest


def state_path(token):
    if not re.fullmatch(r"[A-Za-z0-9_]{3,40}", token):
        raise ValueError("RUN_TOKEN must be 3-40 letters, digits or underscores")
    return Path.home() / ".local/state/otterworks/lp-local" / token


def start_ticks(pid):
    return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]


@contextmanager
def own_state(state):
    state.parent.mkdir(parents=True, exist_ok=True)
    state.mkdir(mode=0o700)
    fd = os.open(state, os.O_RDONLY)
    owner = state / "owner.json"
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        owner.write_text(json.dumps({"pid": os.getpid(), "start_ticks": start_ticks(os.getpid()),
                                     "run_token": state.name}))
        yield
    finally:
        owner.unlink(missing_ok=True)
        state.rmdir()
        os.close(fd)


def stop_router(state):
    try:
        fd = os.open(state, os.O_RDONLY)
    except FileNotFoundError:
        return
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            owner = json.loads((state / "owner.json").read_text())
            if owner["run_token"] != state.name:
                raise ValueError("router owner does not match run token")
            pid = owner["pid"]
            try:
                pidfd = os.pidfd_open(pid)
            except ProcessLookupError:
                pidfd = None
            if pidfd is not None:
                try:
                    if start_ticks(pid) == owner["start_ticks"]:
                        signal.pidfd_send_signal(pidfd, signal.SIGTERM)
                        if not select.select([pidfd], [], [], 5)[0]:
                            raise ValueError("timed out stopping the run's router")
                except (FileNotFoundError, ProcessLookupError):
                    pass
                finally:
                    os.close(pidfd)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if state.exists() and os.fstat(fd).st_ino == state.stat().st_ino:
            owner = state / "owner.json"
            if not owner.exists():
                raise ValueError("router ownership not initialized; retry teardown")
            owner.unlink()
            state.rmdir()
    finally:
        os.close(fd)


class Route:
    def __init__(self, java_port, lambda_port):
        self.ports = {"java": java_port, "lambda": lambda_port}
        self.lock = threading.Lock()
        self.target = "java"

    def select(self, target):
        with self.lock:
            self.target = target

    def upstream(self):
        with self.lock:
            return self.target, self.ports[self.target]


def forward_headers(headers):
    excluded = STRIP_HEADERS | {
        token.strip().lower() for name, value in headers if name.lower() == "connection"
        for token in value.split(",")
    }
    return [(name, value) for name, value in headers if name.lower() not in excluded]


def router(route, port):
    class Handler(BaseHTTPRequestHandler):
        def proxy(self):
            path = self.path
            if not re.fullmatch(r"/(?!/)(?:[A-Za-z0-9._~!$&'()*+,;=:@/?-]|%[0-9A-Fa-f]{2})*", path):
                self.send_error(400)
                return
            if self.headers.get("Transfer-Encoding"):
                self.send_error(501)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 0:
                    raise ValueError()
            except ValueError:
                self.send_error(400)
                return
            target, upstream_port = route.upstream()
            conn = http.client.HTTPConnection(LOOPBACK, upstream_port, timeout=15)
            try:
                body = self.rfile.read(length) if length else None
                conn.putrequest(self.command, path, skip_accept_encoding=True)
                for key, value in forward_headers(self.headers.items()):
                    if key.lower() != "host":
                        conn.putheader(key, value)
                if self.headers.get("Content-Length") is not None:
                    conn.putheader("Content-Length", str(length))
                conn.endheaders(body)
                response = conn.getresponse()
                status = response.status
                headers = forward_headers(response.getheaders())
                head_length = response.getheader("Content-Length")
                payload = response.read()
            except (OSError, http.client.HTTPException):
                status, headers, head_length, payload = 502, [], None, b""
            finally:
                conn.close()
            try:
                self.send_response_only(status)
                for key, value in headers:
                    self.send_header(key.replace("\r", "").replace("\n", ""),
                                     value.replace("\r", "").replace("\n", ""))
                self.send_header(TARGET_HEADER, target)
                if self.command == "HEAD":
                    if head_length is not None and re.fullmatch(r"[0-9]{1,20}", head_length):
                        self.send_header("Content-Length", str(int(head_length)))
                elif status not in (204, 304):
                    self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(payload)
            except ConnectionError:
                pass

        do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = proxy

        def log_message(self, *_args):
            pass

    return ThreadingHTTPServer((LOOPBACK, port), Handler)


def fingerprint(status, content_type, body):
    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type == "application/json" or media_type.endswith("+json"):
        body = json.dumps(json.loads(body), sort_keys=True, ensure_ascii=False,
                          separators=(",", ":")).encode()
    return {"status": status, "media_type": media_type,
            "body_sha256": hashlib.sha256(body).hexdigest()}


def probe(port, timeout):
    conn = http.client.HTTPConnection(LOOPBACK, port, timeout=timeout)
    try:
        conn.request("GET", PROBE_PATH, headers={"Accept": "application/json", "Cache-Control": "no-cache"})
        response = conn.getresponse()
        target = response.getheader(TARGET_HEADER)
        return target, fingerprint(response.status, response.getheader("Content-Type", ""), response.read())
    except (OSError, http.client.HTTPException, ValueError):
        return None, None
    finally:
        conn.close()


def summarize(samples, elapsed_ms, gates):
    errors = sum(not sample["good"] for sample in samples)
    latencies = sorted(sample["latency_ms"] for sample in samples if sample["latency_ms"] is not None)
    p95 = latencies[math.ceil(0.95 * len(latencies)) - 1] if latencies else None
    return {"samples": len(samples), "errors": errors, "p95_ms": p95, "elapsed_ms": elapsed_ms,
            "estimated_downtime_ms": errors * gates["interval_ms"],
            "passed": errors <= gates["max_errors"] and p95 is not None and p95 <= gates["max_p95_ms"]}


def rehearse(route, port, gates, clock=time.monotonic, sleep=time.sleep, request=probe):
    interval = gates["interval_ms"] / 1000
    window = gates["window_ms"] / 1000
    timeout = gates["timeout_ms"] / 1000
    count = gates["window_ms"] // gates["interval_ms"]
    origin = clock()
    phases = {}

    def wait_until(deadline):
        sleep(max(0, deadline - clock()))

    def phase(name, index, target, issued=None, expected=None):
        start = clock()
        samples = []
        first_good = None
        for tick in range(count):
            deadline = origin + index * window + tick * interval
            wait_until(deadline)
            started = clock()
            budget = min(timeout, deadline + interval - started)
            observed, response = request(port, budget) if budget > 0 else (None, None)
            finished = clock()
            latency = finished - started
            good = (budget > 0 and latency <= budget and observed == target
                    and response is not None and response["status"] == 200
                    and (expected is None or response == expected))
            if good and first_good is None:
                first_good = finished
            samples.append({"tick": index * count + tick, "target": observed, "response": response,
                            "offset_ms": (started - origin) * 1000,
                            "latency_ms": latency * 1000 if budget > 0 else None, "good": good})
        wait_until(origin + (index + 1) * window)
        phases[name] = {**summarize(samples, (clock() - start) * 1000, gates), "probes": samples}
        return (first_good - issued) * 1000 if issued is not None and first_good is not None else None

    phase("java_baseline", 0, "java")
    baseline = phases["java_baseline"]["probes"][0]["response"]
    baseline_matches = baseline is not None and all(
        row["response"] == baseline for row in phases["java_baseline"]["probes"])
    switch_ms = rollback_ms = None
    restored = False
    if phases["java_baseline"]["passed"] and baseline_matches:
        try:
            issued = clock()
            route.select("lambda")
            switch_ms = phase("lambda", 1, "lambda", issued)
        finally:
            issued = clock()
            route.select("java")
        rollback_ms = phase("java_recovered", 2, "java", issued, baseline)
        restored = rollback_ms is not None and all(
            row["response"] == baseline for row in phases["java_recovered"]["probes"])
    return {"phases": phases, "switch_ms": switch_ms, "rollback_ms": rollback_ms,
            "java_baseline_response": baseline, "java_response_restored": restored,
            "rollback_reason": (("planned-drill" if phases["lambda"]["passed"] else "gate-trip")
                                if "lambda" in phases else None),
            "passed": restored and all(phase["passed"] for phase in phases.values())}


def print_summary(result):
    def ms(value):
        return "n/a" if value is None else f"{value:.2f} ms"

    print(f'{result["run_token"]}: {"PASS" if result["passed"] else "FAIL"} '
          f'(frozen gates sha256: {result["gates_sha256"]})', file=sys.stderr)
    for name, phase in result["phases"].items():
        print(f'{name}: {phase["errors"]}/{phase["samples"]} errors; '
              f'p95 {ms(phase["p95_ms"])}; estimated downtime {ms(phase["estimated_downtime_ms"])}; '
              f'elapsed {ms(phase["elapsed_ms"])}', file=sys.stderr)
    print(f'Switch: {ms(result["switch_ms"])}; rollback: {ms(result["rollback_ms"])}; '
          f'Java fingerprint restored: {result["java_response_restored"]}', file=sys.stderr)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("rehearse", "down", "verify-clean"))
    parser.add_argument("run_token")
    parser.add_argument("--java-port", type=int, default=18095)
    parser.add_argument("--lambda-port", type=int, default=18096)
    parser.add_argument("--router-port", type=int, default=18097)
    args = parser.parse_args()
    state = state_path(args.run_token)
    if args.command == "down":
        stop_router(state)
        return 0
    if args.command == "verify-clean":
        remaining = state.exists()
        print(f"router state for {args.run_token}: {'remaining at ' + str(state) if remaining else 'none'}")
        return int(remaining)
    ports = (args.java_port, args.lambda_port, args.router_port)
    if len(set(ports)) != len(ports) or any(not 0 < port < 65536 for port in ports):
        parser.error("Java, Lambda, and router need three distinct ports in 1–65535")
    gates, digest = frozen_gates()
    route = Route(args.java_port, args.lambda_port)

    def interrupted(*_args):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupted)
    with own_state(state), router(route, args.router_port) as server:
        for name, port in route.ports.items():
            _, response = probe(port, 15)
            if response is None or response["status"] != 200:
                raise ValueError(f"{name} did not pass the unmeasured readiness probe at {PROBE_PATH}: {response}")
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        try:
            result = rehearse(route, args.router_port, gates)
        finally:
            server.shutdown()
            thread.join()
    result.update(run_token=args.run_token, gates=gates, gates_sha256=digest, probe_path=PROBE_PATH,
                  router=f"http://{LOOPBACK}:{args.router_port}", upstream_ports=route.ports)
    print(json.dumps(result, indent=2))
    print_summary(result)
    return int(not result["passed"])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("lp-local-rehearse: interrupted")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"lp-local-rehearse: {error}")
