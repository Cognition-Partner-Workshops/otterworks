import datetime
import json
import subprocess
import tempfile
import unittest
from pathlib import Path


STANDARDS = Path(__file__).resolve().parents[1]
IMAGE = "registry/image@sha256:" + "a" * 64
EXCEPTION = "services/legacy-portal-lambda/local/function.Dockerfile"


class ReleaseImagePolicyTests(unittest.TestCase):
    def policy(self, dockerfile, entry, path=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Dockerfile").write_text(dockerfile)
            (root / "catalog.json").write_text(json.dumps({"base_images": [entry]}))
            args = []
            if path is not None:
                (root / "path.json").write_text(json.dumps({"guardrail_path": path}))
                args = ["--data", str(root / "path.json"),
                        "--data", str(STANDARDS / "dockerfile-exceptions.yaml")]
            return subprocess.run([
                "conftest", "test", "--parser", "dockerfile", "--namespace", "platform.dockerfile",
                "--policy", str(STANDARDS / "policy/conftest/dockerfile.rego"),
                "--data", str(root / "catalog.json"), "--no-color", *args, str(root / "Dockerfile"),
            ], text=True, capture_output=True)

    def test_catalog_support_dates(self):
        today = datetime.datetime.now(datetime.timezone.utc).date()
        initial = {"image": IMAGE, "stage": "runtime"}
        dockerfile = f"FROM {IMAGE} AS base\nFROM base\nUSER 10001\n"
        for days, code, message in [
            (-1, 1, "ended on"),
            (0, 0, "0 days remaining"),
            (30, 0, "30 days remaining"),
            (31, 0, None),
        ]:
            with self.subTest(days=days):
                end = (today + datetime.timedelta(days=days)).isoformat()
                result = self.policy(dockerfile, {**initial, "support_ends": end})
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                if message:
                    self.assertIn(message, result.stdout)
                else:
                    self.assertNotIn("BASE-04", result.stdout)
        for entry in [initial, {**initial, "support_ends": "2028-02-30"}]:
            result = self.policy(dockerfile, entry)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("needs an ISO support_ends date or explicit null", result.stdout)
        result = self.policy(dockerfile, {**initial, "support_ends": None})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("BASE-04", result.stdout)

    def test_emulator_exception_is_visible_and_path_and_digest_scoped(self):
        content = (STANDARDS.parents[1] / EXCEPTION).read_text()
        entry = {"image": IMAGE, "stage": "runtime", "support_ends": None}
        result = self.policy(content, entry, EXCEPTION)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("BASE-EXCEPTION", result.stdout)
        for candidate, path, message in [
            (content, "somewhere/function.Dockerfile", "BASE-01"),
            (content + "\nUSER 0\n", EXCEPTION, "BASE-02"),
            (content.replace("c434dda0", "d434dda0"), EXCEPTION, "BASE-01"),
            (f"FROM {IMAGE}\n", EXCEPTION, "BASE-02"),
        ]:
            result = self.policy(candidate, entry, path)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn(message, result.stdout)
