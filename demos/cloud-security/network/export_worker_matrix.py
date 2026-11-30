"""Check the G1 security groups using a Terraform mock plan, never AWS."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "security/tools"))
from control_report import assertion_report


NETWORK = "module.network"
MATRIX = [
    ("export Lambda", "database", "TCP/5432", "allow"),
    ("reconciliation worker", "database", "TCP/5432", "allow"),
    ("export Lambda", "database", "all except TCP/5432", "deny"),
    ("export Lambda", "other VPC destinations", "any", "deny"),
    ("export Lambda", "internet", "any", "deny"),
    ("unapproved VPC sources", "database", "any", "deny"),
    ("internet", "database", "any", "deny"),
]


def mock_plan(root):
    fixture, separator, _ = (root / "tests/platform.tftest.hcl").read_text().partition(
        'run "production_topology_plans"'
    )
    if not separator:
        raise ValueError("base mock fixture not found")
    resources = [
        "aws_vpc.reconciliation",
        "aws_security_group.app",
        "aws_security_group.cache",
        "aws_security_group.database",
        "aws_security_group.operations",
        "aws_security_group.vpc_endpoints",
        "aws_security_group.worker",
        "aws_security_group.export_worker",
        "aws_route_table.export_worker",
        "aws_subnet.export_worker[0]",
        "aws_subnet.export_worker[1]",
    ]
    for index, resource in enumerate(resources):
        fixture += (
            "\noverride_resource {\n"
            f"  target = {NETWORK}.{resource}\n"
            "  override_during = plan\n"
            f'  values = {{ id = "matrix-{index}" }}\n'
            "}\n"
        )
    with tempfile.TemporaryDirectory(dir=root) as directory:
        path = Path(directory)
        (path / "matrix.tftest.hcl").write_text(fixture + 'run "matrix" { command = plan }\n')
        result = subprocess.run(
            ["terraform", "test", f"-test-directory={path.name}", "-verbose", "-json"],
            cwd=root, capture_output=True, text=True, check=True,
        )
    events = [json.loads(line) for line in result.stdout.splitlines()]
    plan, = [event["test_plan"] for event in events if event["type"] == "test_plan"]
    return {item["address"]: item["change"]["after"] for item in plan["resource_changes"]}


def evaluate(resources):
    def get(resource):
        return resources[f"{NETWORK}.{resource}"]

    def rules(sg, direction):
        return [
            rule for address, rule in resources.items()
            if f"aws_vpc_security_group_{direction}_rule" in address.split(".")
            and rule["security_group_id"] == sg
        ]

    def postgres_peer(rule):
        if (
            rule["ip_protocol"] == "tcp" and rule["from_port"] == rule["to_port"] == 5432
            and not any(rule.get(key) for key in ("cidr_ipv4", "cidr_ipv6", "prefix_list_id"))
        ):
            return rule["referenced_security_group_id"]
        return None

    db = resources["module.encryption.aws_db_instance.reconciliation"]
    worker = get("aws_security_group.worker")
    database = get("aws_security_group.database")
    db_id = database["id"]
    worker_id = worker["id"]
    if any("aws_security_group_rule" in address.split(".") for address in resources):
        raise ValueError("legacy security group rules are not supported by this fixture")
    if not db_id or not worker_id or db["vpc_security_group_ids"] != [db_id] or db["publicly_accessible"]:
        raise ValueError("expected the #3515 private database topology")
    incoming = rules(db_id, "ingress")
    db_peers = [postgres_peer(rule) for rule in incoming]
    approved = {worker_id}
    config = resources["module.encryption.aws_lambda_function.export_worker"]["vpc_config"]
    export_access = broad_egress = public_route = False
    if config:
        config, = config
        export = get("aws_security_group.export_worker")
        lambda_id = export["id"]
        if not lambda_id or config["security_group_ids"] != [lambda_id]:
            raise ValueError("unexpected Lambda security group attachment")
        approved.add(lambda_id)
        outgoing = rules(lambda_id, "egress")
        broad_egress = bool(export.get("egress")) or any(postgres_peer(rule) != db_id for rule in outgoing)
        subnets = [get(f"aws_subnet.export_worker[{i}]") for i in range(2)]
        route_table = get("aws_route_table.export_worker")
        associations = [get(f"aws_route_table_association.export_worker[{i}]") for i in range(2)]
        expected_subnets = {subnet["id"] for subnet in subnets}
        if (
            None in expected_subnets or len(expected_subnets) != 2
            or set(config["subnet_ids"]) != expected_subnets
            or len({subnet["availability_zone"] for subnet in subnets}) != 2
            or any(subnet["vpc_id"] != database["vpc_id"] for subnet in subnets)
            or {assoc["subnet_id"] for assoc in associations} != expected_subnets
            or any(assoc["route_table_id"] != route_table["id"] for assoc in associations)
        ):
            raise ValueError("Lambda subnet, route table or database VPC wiring did not match")
        public_route = (
            bool(route_table.get("route")) or any(subnet["map_public_ip_on_launch"] for subnet in subnets)
            or any(
                "aws_route" in address.split(".") and route["route_table_id"] == route_table["id"]
                for address, route in resources.items()
            )
        )
        export_access = lambda_id in db_peers and any(postgres_peer(rule) == db_id for rule in outgoing)
    worker_access = worker_id in db_peers and any(
        postgres_peer(rule) == db_id for rule in rules(worker_id, "egress")
    )
    broad_ingress = bool(database.get("ingress")) or not set(db_peers) <= approved
    return [export_access, worker_access, broad_egress, broad_egress,
            broad_egress or public_route, broad_ingress, broad_ingress]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Initialized platform production Terraform root")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        results = evaluate(mock_plan(args.root.resolve()))
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"G1 matrix not-run: {error}", file=sys.stderr)
        print(f"runner errors: 1; not-run: {len(MATRIX)} offline assertions, AWS and kind", file=sys.stderr)
        return 2
    rows = []
    for (source, destination, protocol_port, expected), allowed in zip(MATRIX, results, strict=True):
        rows.append(dict(source=source, destination=destination, protocol_port=protocol_port, expected=expected,
                         actual="allowed" if allowed else "denied", passed=allowed == (expected == "allow")))
    for expected in ("allow", "deny"):
        passed = sum(row["expected"] == expected and row["passed"] for row in rows)
        print(f"{expected}: {passed} passed, {sum(row['expected'] == expected for row in rows) - passed} failed")
    print("runner errors: 0; not-run: AWS and kind (AWS SGs are outside the Kubernetes policy fixture)")
    return assertion_report(args.output, "G1 mock Terraform connectivity matrix", rows, [
        ("source", "Source"), ("destination", "Destination"), ("protocol_port", "Protocol/port"),
        ("expected", "Expected"), ("actual", "Observed in model"), ("passed", "Passed"),
    ])


if __name__ == "__main__":
    sys.exit(main())
