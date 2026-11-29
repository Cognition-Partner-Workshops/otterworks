import http.client
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).with_name("lp-local-rehearse.py")
SPEC = importlib.util.spec_from_file_location("lp_local_rehearse", SCRIPT)
lp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lp)
GATES = {"interval_ms": 1000, "window_ms": 20000, "timeout_ms": 800,
         "max_errors": 0, "max_p95_ms": 500}


@contextmanager
def serving(server):
    with server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


class RehearsalTest(unittest.TestCase):
    def run_phases(self, response):
        route = lp.Route(18095, 18096)
        now = 100
        calls = []

        def clock():
            return now

        def sleep(seconds):
            nonlocal now
            now += seconds

        def request(_port, _timeout):
            target, _ = route.upstream()
            calls.append((round(now - 100), target))
            result = response(len(calls), target)
            sleep(0.02)
            return target, result

        return lp.rehearse(route, 18097, GATES, clock, sleep, request), calls, route

    def test_uses_one_sampling_clock_across_transitions(self):
        result, calls, _ = self.run_phases(lambda n, t: lp.fingerprint(200, "application/json", b"[]"))
        self.assertTrue(result["passed"])
        self.assertEqual(calls, [(i, "lambda" if 20 <= i < 40 else "java") for i in range(60)])
        self.assertEqual(result["rollback_reason"], "planned-drill")
        for phase in result["phases"].values():
            self.assertEqual((phase["samples"], phase["errors"], phase["estimated_downtime_ms"]), (20, 0, 0))
            self.assertAlmostEqual(phase["elapsed_ms"], 20000)
        self.assertAlmostEqual(result["switch_ms"], 20)
        self.assertAlmostEqual(result["rollback_ms"], 20)

    def test_gate_failure_still_rolls_back_and_verifies_java(self):
        result, _, route = self.run_phases(
            lambda n, t: lp.fingerprint(503 if t == "lambda" else 200, "application/json", b"[]"))
        self.assertFalse(result["passed"])
        self.assertIsNone(result["switch_ms"])
        self.assertEqual(result["phases"]["lambda"]["estimated_downtime_ms"], 20000)
        self.assertEqual(result["rollback_reason"], "gate-trip")
        self.assertTrue(result["java_response_restored"])
        self.assertEqual(route.upstream()[0], "java")

    def test_unhealthy_baseline_prevents_switch(self):
        result, calls, _ = self.run_phases(lambda n, t: None)
        self.assertFalse(result["passed"])
        self.assertEqual(len(calls), 20)
        self.assertEqual(list(result["phases"]), ["java_baseline"])

    def test_rollback_checks_normalized_body_status_and_media_type(self):
        result, _, _ = self.run_phases(
            lambda n, t: lp.fingerprint(200, "application/json", b"[1]" if n > 40 else b"[]"))
        self.assertFalse(result["java_response_restored"])
        self.assertIsNone(result["rollback_ms"])
        first = lp.fingerprint(200, "Application/JSON; charset=utf-8", b'{"z": 1, "a": 2}')
        self.assertEqual(first, lp.fingerprint(200, "application/json", b'{ "a": 2, "z": 1 }'))
        self.assertNotEqual(first, lp.fingerprint(201, "application/json", b'{"a":2,"z":1}'))
        self.assertNotEqual(first, lp.fingerprint(200, "text/plain", b'{"a":2,"z":1}'))

    def test_p95_is_nearest_rank_and_threshold_is_inclusive(self):
        samples = [{"good": True, "latency_ms": value} for value in [500] * 19 + [999]]
        self.assertTrue(lp.summarize(samples, 20000, GATES)["passed"])
        samples[18]["latency_ms"] = 501
        self.assertEqual(lp.summarize(samples, 20000, GATES)["p95_ms"], 501)
        self.assertFalse(lp.summarize(samples, 20000, GATES)["passed"])

    def test_gates_must_match_committed_freeze(self):
        self.assertEqual(lp.frozen_gates(), (GATES, lp.FROZEN_GATES_SHA256))
        with patch.object(lp, "FROZEN_GATES_SHA256", "different"):
            with self.assertRaisesRegex(ValueError, "gates differ"):
                lp.frozen_gates()

    def test_rollback_on_sampler_exception(self):
        route = lp.Route(18095, 18096)

        def request(_port, _timeout):
            target, _ = route.upstream()
            if target == "lambda":
                raise RuntimeError("unexpected probe failure")
            return target, lp.fingerprint(200, "application/json", b"[]")

        with self.assertRaisesRegex(RuntimeError, "unexpected probe failure"):
            lp.rehearse(route, 18097, GATES, lambda: 0, lambda _: None, request)
        self.assertEqual(route.upstream()[0], "java")


class RouterTest(unittest.TestCase):
    ENCODED_PATH = "/api/preferences/user%20with%20space?value=%2F"

    class Backend(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"backend": self.server.server_port}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header(lp.TARGET_HEADER, "forged-by-upstream")
            self.end_headers()
            self.wfile.write(body)

        def do_HEAD(self):
            self.send_response(200)
            self.send_header("Content-Length", "42")
            self.send_header("X-Upstream-Note", "line one\r\n line two")
            self.send_header("X-Path-Match", "yes" if self.path == RouterTest.ENCODED_PATH else "no")
            self.end_headers()

        def log_message(self, *_args):
            pass

    def test_same_loopback_listener_routes_all_three_phases(self):
        with serving(ThreadingHTTPServer((lp.LOOPBACK, 0), self.Backend)) as java, \
                serving(ThreadingHTTPServer((lp.LOOPBACK, 0), self.Backend)) as candidate:
            route = lp.Route(java, candidate)
            with serving(lp.router(route, 0)) as port:
                baseline = lp.probe(port, 1)
                self.assertEqual(baseline[0], "java")
                route.select("lambda")
                target, response = lp.probe(port, 1)
                self.assertEqual(target, "lambda")
                self.assertNotEqual(response, baseline[1])
                route.select("java")
                self.assertEqual(lp.probe(port, 1), baseline)

    def test_proxy_preserves_origin_form_path_and_normalizes_upstream_headers(self):
        with serving(ThreadingHTTPServer((lp.LOOPBACK, 0), self.Backend)) as backend, \
                serving(lp.router(lp.Route(backend, backend), 0)) as port:
            conn = http.client.HTTPConnection(lp.LOOPBACK, port, timeout=1)
            try:
                conn.request("HEAD", self.ENCODED_PATH)
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader("Content-Length"), "42")
                self.assertEqual(response.getheader("X-Upstream-Note"), "line one line two")
                self.assertEqual(response.getheader("X-Path-Match"), "yes")
                self.assertEqual(response.read(), b"")
                conn.request("HEAD", "http://127.0.0.1/api/announcements")
                self.assertEqual(conn.getresponse().status, 400)
            finally:
                conn.close()

    def test_token_teardown_stops_running_router_and_removes_state(self):
        with tempfile.TemporaryDirectory() as home, \
                serving(ThreadingHTTPServer((lp.LOOPBACK, 0), self.Backend)) as java, \
                serving(ThreadingHTTPServer((lp.LOOPBACK, 0), self.Backend)) as candidate:
            with lp.router(lp.Route(java, candidate), 0) as reserved:
                port = reserved.server_port
            env = {**os.environ, "HOME": home}
            token = "LP_TEST"
            command = [sys.executable, SCRIPT]
            state = Path(home) / ".local/state/otterworks/lp-local" / token
            with subprocess.Popen([*command, "rehearse", token, "--java-port", str(java),
                                   "--lambda-port", str(candidate), "--router-port", str(port)],
                                  env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
                try:
                    deadline = time.monotonic() + 5
                    while lp.probe(port, 0.1)[0] != "java":
                        if time.monotonic() >= deadline or process.poll() is not None:
                            self.fail("router failed to start")
                        time.sleep(0.02)
                    self.assertEqual(json.loads((state / "owner.json").read_text())["pid"], process.pid)
                    self.assertEqual(subprocess.run([*command, "verify-clean", token], env=env,
                                                    capture_output=True).returncode, 1)
                    subprocess.run([*command, "down", token], env=env, check=True, timeout=6)
                    self.assertNotEqual(process.wait(timeout=5), 0)
                    subprocess.run([*command, "verify-clean", token], env=env, check=True, capture_output=True)
                    self.assertEqual(lp.probe(port, 0.1), (None, None))
                finally:
                    if process.poll() is None:
                        process.kill()


if __name__ == "__main__":
    unittest.main()
