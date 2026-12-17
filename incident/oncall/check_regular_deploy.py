#!/usr/bin/env python3
import difflib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


TOOLS = ("aws", "kubectl", "terraform", "docker", "helm", "curl", "date")
CD_COMMAND = 'demo-platform/scripts/tenant.sh sync "${GITHUB_REF_NAME}"'


def capture(name, content):
    with (Path(os.environ["CAPTURE"]) / name).open("a") as output:
        output.write(content)


def stub(tool, args):
    if tool == "aws":
        if args[:2] == ["ecr", "get-login-password"]:
            print("fixture")
        elif args[:2] == ["ecr", "describe-images"]:
            print("sha256:" + "a" * 64)
        elif args[:2] != ["eks", "update-kubeconfig"]:
            raise ValueError((tool, args[:2]))
    elif tool == "docker" and args[0] == "login":
        sys.stdin.read()
    elif tool == "terraform":
        if "output" in args:
            print({"irsa_role_arns": "{}", "rds_endpoint": "db.example.invalid:5432",
                   "redis_endpoint": "", "oidc_provider_url": "https://oidc.example.invalid"
                   }.get(args[-1], "fixture"))
        elif "init" not in args:
            raise ValueError((tool, args))
    elif tool == "kubectl":
        command = args.copy()
        namespace = "default"
        if "-n" in command:
            idx = command.index("-n")
            namespace = command[idx + 1]
            del command[idx:idx + 2]
        if command[:2] == ["create", "namespace"]:
            print(f"apiVersion: v1\nkind: Namespace\nmetadata:\n  name: {command[2]}")
        elif command == ["apply", "-f", "-"]:
            capture("kubectl.yaml", f"---\n# kubectl namespace: {namespace}\n" + sys.stdin.read())
        elif command[0] not in ("get", "rollout", "delete", "wait", "label"):
            raise ValueError((tool, command))
    elif tool == "date":
        print("1796284800" if args[-1] == "+%s" else "2026-12-03T08:00:00Z")
    elif tool == "curl":
        url = next(arg for arg in args if arg.startswith("https://"))
        if url == "https://ops.example.invalid/api/auth/login":
            sys.stdin.read()
            print("200", end="")
        elif url == "https://ops.example.invalid/api/tenants/main":
            capture("dashboard.txt", "GET /api/tenants/main\n")
            print('{"id":"main","status":"active","persistent":true}\n200')
        elif url == "https://ops.example.invalid/api/tenants/main/redeploy":
            request = json.loads(sys.stdin.read())
            capture("dashboard.txt", f"POST /api/tenants/main/redeploy {json.dumps(request)}\n")
            print('{"job":"offline-runner"}\n200')
        else:
            raise ValueError((tool, url))
    elif tool == "helm":
        if args[0] in ("status", "repo"):
            return
        if args[:2] != ["upgrade", "--install"]:
            raise ValueError((tool, args[:2]))
        release, chart, *values = args[2:]
        if chart == "ingress-nginx/ingress-nginx":
            fixture_values = Path(values[values.index("-f") + 1])
            values[values.index("-f") + 1] = fixture_values.name
            capture("shared-ingress.txt", json.dumps(values) + "\n" + fixture_values.read_text())
            return
        if not Path(chart, "Chart.yaml").is_file():
            raise ValueError(f"Expected a local chart for {release}")
        values = iter(values)
        template_args = []
        for arg in values:
            if arg == "--timeout":
                next(values)
            elif arg != "--wait":
                template_args.append(arg)
        result = subprocess.check_output(
            [Path(__file__).with_name("real-helm"), "template", release, chart, *template_args],
            text=True,
        )
        capture(f"helm-{release}.yaml", result)
    else:
        raise ValueError((tool, args))


def compare(older, newer):
    assert sorted(p.name for p in older.iterdir()) == sorted(p.name for p in newer.iterdir())
    for before in sorted(older.iterdir()):
        after = newer / before.name
        if before.read_bytes() != after.read_bytes():
            sys.stderr.writelines(difflib.unified_diff(
                before.read_text().splitlines(keepends=True), after.read_text().splitlines(keepends=True),
                fromfile=str(before), tofile=str(after),
            ))
            raise ValueError(f"changed output: {before.name}")


def main(base):
    root = Path(__file__).resolve().parents[2]
    helm = shutil.which("helm")
    if not helm:
        raise SystemExit("Local Helm is required")
    with tempfile.TemporaryDirectory(prefix="regular-deploy-") as directory:
        scratch = Path(directory)
        older = scratch / "baseline"
        binary = scratch / "bin"
        older.mkdir()
        binary.mkdir()
        archive = subprocess.check_output(
            ["git", "archive", base, "scripts", "infrastructure/helm", "demo-platform/scripts",
             ".github/workflows/cd-tenant.yml"], cwd=root,
        )
        subprocess.run(["tar", "-x", "-C", str(older)], input=archive, check=True)
        shim = binary / "offline"
        shutil.copyfile(__file__, shim)
        shim.chmod(0o700)
        (binary / "real-helm").symlink_to(Path(helm).resolve())
        for tool in TOOLS:
            (binary / tool).symlink_to(shim)

        cases = [
            ("standalone", "scripts/deploy-dev.sh", "--skip-terraform", "--skip-build"),
            ("tenant-main", "scripts/deploy-tenant.sh", "main", "--branch", "main", "--ttl", "never"),
            ("tenant-oncall", "scripts/deploy-tenant.sh", "oncall"),
            ("cd-sync", "demo-platform/scripts/tenant.sh", "sync", "main"),
        ]
        for name, *command in cases:
            outputs = []
            for label, tree in (("base", older), ("head", root)):
                if name == "cd-sync":
                    workflow = (tree / ".github/workflows/cd-tenant.yml").read_text()
                    if f"run: {CD_COMMAND}" not in workflow:
                        raise ValueError("CD invocation changed; update the offline fixture")
                output = scratch / f"{name}-{label}"
                output.mkdir()
                outputs.append(output)
                env = {
                    "PATH": f"{binary}{os.pathsep}{os.defpath}",
                    "HOME": str(scratch), "CAPTURE": str(output),
                    "AWS_ACCOUNT_ID": "000000000000", "IMAGE_TAG": "fixture",
                    "DB_PASSWORD": "fixture", "JWT_SECRET": "fixture", "SECRET_KEY_BASE": "fixture",
                    "HOST_SUFFIX": "example.invalid", "DASHBOARD_PASSCODE": "fixture",
                    "OPS_HOST": "https://ops.example.invalid",
                }
                run = subprocess.run(
                    ["bash", "--noprofile", "--norc", "-u", *command],
                    cwd=tree, env=env, capture_output=True, text=True,
                )
                if run.returncode:
                    sys.stderr.write(run.stdout + run.stderr)
                    raise SystemExit(run.returncode)
                if run.stderr:
                    sys.stderr.write(run.stderr)
                    raise SystemExit(f"{name} ({label}): unexpected stderr despite exit 0")
                if name == "cd-sync":
                    assert (output / "dashboard.txt").read_text().endswith(
                        'POST /api/tenants/main/redeploy {"branch": "main"}\n'
                    )
                else:
                    assert len(list(output.glob("helm-*.yaml"))) == 13
                    assert all(f"name: {service}" in (output / "kubectl.yaml").read_text()
                               for service in ("redis", "meilisearch"))
            compare(*outputs)
            print(f"{name}: base exit 0, head exit 0; captured outputs byte-identical")


if __name__ == "__main__":
    invoked_as = Path(sys.argv[0]).name
    if invoked_as in TOOLS:
        stub(invoked_as, sys.argv[1:])
    else:
        main(sys.argv[1] if len(sys.argv) > 1 else "origin/main")
