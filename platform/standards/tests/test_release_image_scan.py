import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "release-image-scan.sh"


class ReleaseImageScanTests(unittest.TestCase):
    def test_scanner_reports_findings_and_fails_only_for_critical(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scanner = root / "trivy"
            scanner.write_text(
                '#!/usr/bin/env bash\n'
                'printf "%s\\n" "$@" > "$SCAN_ARGS"\n'
                'while [[ "$1" != --output ]]; do shift; done\n'
                'printf "%s\\n" "$SCAN_JSON" > "$2"\n'
            )
            scanner.chmod(0o755)
            args = root / "args"
            summary = root / "summary"
            image = "registry/base@sha256:" + "1" * 64
            for source, severities, code in [
                ("remote", ["CRITICAL", "HIGH"], 1),
                ("docker", ["HIGH"], 0),
            ]:
                with self.subTest(source=source):
                    summary.write_text("")
                    report = {
                        "SchemaVersion": 2, "ArtifactType": "container_image",
                        "Results": [{
                            "Target": "fixture",
                            "Vulnerabilities": [
                                {"Severity": severity, "VulnerabilityID": "CVE-EXAMPLE"}
                                for severity in severities
                            ],
                        }],
                    }
                    result = subprocess.run(
                        ["bash", str(SCRIPT), source, image, "fixture"],
                        env={**os.environ, "PATH": f"{root}:{os.environ['PATH']}",
                             "SCAN_ARGS": str(args), "SCAN_JSON": json.dumps(report),
                             "GITHUB_STEP_SUMMARY": str(summary)},
                        capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                    self.assertIn(f"CRITICAL={code} HIGH=1", result.stdout)
                    self.assertEqual("CVE-EXAMPLE" in result.stdout, bool(code))
                    self.assertIn(f"| fixture | {code} | 1 |", summary.read_text())
                    invocation = args.read_text().splitlines()
                    self.assertIn(source, invocation)
                    self.assertIn(image, invocation)
                    self.assertEqual("--platform" in invocation, source == "remote")
