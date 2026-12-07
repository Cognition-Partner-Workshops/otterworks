import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "release-image-plan.py"
module = runpy.run_path(str(SCRIPT))
plan = module["plan"]
changed_paths = module["changed_paths"]
rescan_plan = module["rescan_plan"]


class ReleaseImagePlanTests(unittest.TestCase):
    services = [
        {"name": "web-app", "context": "frontend/client-app"},
        {"name": "api-gateway", "context": "services/api-gateway"},
    ]

    def test_context_changes_and_sibling_prefixes(self):
        changed = {"frontend/client-app/src/index.ts", "services/api-gateway-tools/Dockerfile"}
        self.assertEqual(plan(self.services, changed), [
            {**self.services[0], "mode": "full"},
            {"name": "services/api-gateway-tools/Dockerfile",
             "dockerfile": "services/api-gateway-tools/Dockerfile", "mode": "static"},
        ])

    def test_static_dockerfiles_are_independent_of_release_context(self):
        paths = {"Dockerfile", "frontend/client-app/nested/Dockerfile", "tools/local.Dockerfile"}
        canonical = "services/api-gateway/Dockerfile"
        ignored = {"tools/Dockerfile.deleted", "tools/local.Dockerfile.dockerignore"}
        deleted = "tools/deleted.Dockerfile"
        present = paths | ignored | {canonical}
        self.assertEqual(plan(self.services, present | {deleted}, present), [
            *[{**service, "mode": "full"} for service in self.services],
            *[{"name": p, "dockerfile": p, "mode": "static"} for p in sorted(paths)],
        ])

    def test_rescan_includes_every_release_and_catalog_reference(self):
        digest = "sha256:" + "a" * 64
        first = {"name": "primary", "image": f"registry/image@{digest}"}
        mirror = {"name": "mirror", "image": f"mirror/image@{digest}"}
        catalog = {"base_images": [first, mirror, {**first, "name": "duplicate"}]}
        self.assertEqual(rescan_plan(self.services, catalog), [
            *[{**service, "mode": "rescan"} for service in self.services],
            {**first, "mode": "base"}, {**mirror, "mode": "base"},
        ])
        with self.assertRaisesRegex(ValueError, "not digest-pinned"):
            rescan_plan(self.services, {"base_images": [{"image": "registry/image:tag"}]})

    def test_catalog_change_keeps_full_gate_for_modified_context(self):
        changed = {"platform/standards/base-images.yaml", "services/api-gateway/Dockerfile"}
        self.assertEqual(
            plan(self.services, changed),
            [{**self.services[0], "mode": "policy"}, {**self.services[1], "mode": "full"}],
        )

    def test_policy_only_and_unrelated_paths(self):
        for path in module["GUARDRAIL_PATHS"]:
            with self.subTest(path=path):
                self.assertEqual(plan(self.services, {path}), [
                    {**service, "mode": "policy"} for service in self.services
                ])
        self.assertEqual(plan(self.services, {"README.md"}), [])

    def test_git_diff_includes_both_sides_of_a_rename_and_handles_new_branch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

            git("init", "--quiet")
            git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit",
                "--quiet", "--allow-empty", "-m", "empty")
            (root / "service.yml").write_text("contents\n")
            git("add", "service.yml")
            git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit",
                "--quiet", "-m", "add original")
            git("mv", "service.yml", "other service.yml")
            self.assertEqual(
                changed_paths("HEAD", "--cached", root), {"service.yml", "other service.yml"}
            )
            self.assertEqual(changed_paths("0" * 40, "HEAD", root), {"service.yml"})
