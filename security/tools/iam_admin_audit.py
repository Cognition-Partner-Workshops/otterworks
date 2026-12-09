import argparse
import datetime
import fnmatch
import hashlib
import json
import os
import sys
from pathlib import Path

from control_report import assertion_report, load, report

ADMIN_POLICY_ARN = "arn:aws:iam::aws:policy/AdministratorAccess"
OTTERWORKS_GROUPS = {"OtterworksAdmins"}


def pseudo_id(prefix, value):
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{digest}"


def classify_scope(user):
    groups = set(user.get("all_groups") or [])
    if groups & OTTERWORKS_GROUPS:
        return "otterworks"
    name = (user.get("user") or "").lower()
    if "otterworks" in name:
        return "otterworks"
    tags = user.get("tags") or {}
    for key, val in tags.items():
        if "otterworks" in str(key).lower() or "otterworks" in str(val).lower():
            return "otterworks"
    return "shared-account"


def key_recommendation(key, scope, max_key_age_days):
    status = key["status"]
    age = key["age_days"]
    if status == "Active" and age > max_key_age_days:
        return "rotate-and-deactivate" if scope == "otterworks" else "notify-owner-to-rotate"
    if status != "Active" and age > max_key_age_days:
        return "delete-inactive" if scope == "otterworks" else "notify-owner-to-delete-inactive"
    return "monitor"


def user_recommendation(user, scope):
    has_console = bool(user.get("has_console_login"))
    mfa_count = int(user.get("mfa_count", 0))
    if mfa_count > 0:
        return "compliant"
    if not has_console:
        if scope == "otterworks":
            return "migrate-to-short-lived-sts-role"
        return "out-of-scope-shared-account-programmatic"
    if scope == "otterworks":
        return "enforce-mfa-via-otterworks-admins-policy"
    return "out-of-scope-shared-account-human-mfa"


def audit_inventory(inventory, max_key_age_days=90, sanitize=True):
    user_rows = []
    key_rows = []
    summary = {
        "admin_users_total": 0,
        "admin_users_without_mfa": 0,
        "admin_users_otterworks": 0,
        "admin_users_shared_account": 0,
        "active_admin_keys_total": 0,
        "active_admin_keys_over_max_age": 0,
        "active_admin_keys_over_max_age_otterworks": 0,
        "inactive_admin_keys_over_max_age": 0,
        "max_key_age_days": max_key_age_days,
    }

    for user in sorted(inventory.get("users", []), key=lambda item: item["user"]):
        if not user.get("is_admin"):
            continue
        scope = classify_scope(user)
        mfa_count = int(user.get("mfa_count", 0))
        has_console = bool(user.get("has_console_login"))
        principal_type = "human-console" if has_console else "programmatic"
        user_id = pseudo_id("user", user["user"]) if sanitize else user["user"]
        admin_via = []
        if user.get("direct_admin"):
            admin_via.append("direct:AdministratorAccess")
        for group in sorted(user.get("admin_groups") or []):
            admin_via.append(f"group:{group}")

        summary["admin_users_total"] += 1
        if mfa_count == 0:
            summary["admin_users_without_mfa"] += 1
        if scope == "otterworks":
            summary["admin_users_otterworks"] += 1
        else:
            summary["admin_users_shared_account"] += 1

        stale_active_count = 0
        for key in user.get("keys") or []:
            age = int(key["age_days"])
            status = key["status"]
            if status == "Active":
                summary["active_admin_keys_total"] += 1
                if age > max_key_age_days:
                    summary["active_admin_keys_over_max_age"] += 1
                    stale_active_count += 1
                    if scope == "otterworks":
                        summary["active_admin_keys_over_max_age_otterworks"] += 1
            elif age > max_key_age_days:
                summary["inactive_admin_keys_over_max_age"] += 1

            raw_key_id = key.get("key_id") or key.get("id") or f"{user['user']}-{key.get('created', '')}-{age}"
            key_id = pseudo_id("key", raw_key_id) if sanitize else raw_key_id
            key_rows.append({
                "id": key_id,
                "user_id": user_id,
                "scope": scope,
                "principal_type": principal_type,
                "status": status,
                "age_days": age,
                "over_max_age": age > max_key_age_days,
                "created": key.get("created") or "unknown",
                "last_used": key.get("last_used") or "never",
                "last_service": key.get("last_svc") or "N/A",
                "dry_run_action": key_recommendation(key, scope, max_key_age_days),
            })

        user_rows.append({
            "user_id": user_id,
            "scope": scope,
            "principal_type": principal_type,
            "admin_via": ", ".join(admin_via),
            "mfa_devices": mfa_count,
            "mfa_compliant": mfa_count > 0,
            "stale_active_keys": stale_active_count,
            "console_last_used": user.get("console_last_used") or "none",
            "recommendation": user_recommendation(user, scope),
        })

    return summary, user_rows, key_rows


def _listify(value):
    return [value] if isinstance(value, str) else list(value)


def _action_matches(pattern, action):
    return fnmatch.fnmatchcase(action.lower(), pattern.lower())


def _resource_matches(pattern, resource):
    return fnmatch.fnmatchcase(resource, pattern)


def _condition_matches(condition, verified_session):
    if not condition:
        return True
    for op, checks in condition.items():
        if op not in ("Bool", "BoolIfExists"):
            raise ValueError(f"unsupported condition operator: {op}")
        for key, expected in checks.items():
            if key != "aws:MultiFactorAuthPresent":
                raise ValueError(f"unsupported condition key: {key}")
            expected_bool = str(expected).lower() == "true"
            if verified_session != expected_bool:
                return False
    return True


def _statement_applies(statement, action, resource, verified_session):
    if not _condition_matches(statement.get("Condition"), verified_session):
        return False
    resources = _listify(statement["Resource"])
    if not any(_resource_matches(pattern, resource) for pattern in resources):
        return False
    if "Action" in statement:
        return any(_action_matches(pattern, action) for pattern in _listify(statement["Action"]))
    if "NotAction" in statement:
        return not any(_action_matches(pattern, action) for pattern in _listify(statement["NotAction"]))
    raise ValueError("statement must contain Action or NotAction")


def policy_from_plan(plan, address):
    matches = [c for c in plan["resource_changes"] if c["address"] == address]
    if len(matches) != 1 or matches[0]["type"] not in ("aws_iam_policy", "aws_iam_role_policy"):
        raise ValueError(f"address must match exactly one IAM policy resource: {address}")
    change = matches[0]["change"]
    if (change.get("after_unknown") or {}).get("policy"):
        raise ValueError("policy is not known in the plan")
    return json.loads(change["after"]["policy"])


DEFAULT_ENFORCEMENT_MATRIX = [
    # Denied paths without second-factor verification
    {"category": "deny-no-mfa", "action": "ec2:RunInstances", "resource": "arn:aws:ec2:us-east-1:123456789012:instance/*", "verified_session": False, "base_admin_allow": True, "expected": "deny"},
    {"category": "deny-no-mfa", "action": "s3:DeleteBucket", "resource": "arn:aws:s3:::otterworks-example", "verified_session": False, "base_admin_allow": True, "expected": "deny"},
    {"category": "deny-no-mfa", "action": "eks:UpdateClusterConfig", "resource": "arn:aws:eks:us-east-1:123456789012:cluster/otterworks-dev", "verified_session": False, "base_admin_allow": True, "expected": "deny"},
    {"category": "deny-no-mfa", "action": "iam:CreateUser", "resource": "arn:aws:iam::123456789012:user/new-admin", "verified_session": False, "base_admin_allow": True, "expected": "deny"},
    {"category": "deny-no-mfa", "action": "iam:CreateAccessKey", "resource": "arn:aws:iam::123456789012:user/self", "verified_session": False, "base_admin_allow": True, "expected": "deny"},
    {"category": "deny-no-mfa", "action": "iam:DeactivateMFADevice", "resource": "arn:aws:iam::123456789012:user/self", "verified_session": False, "base_admin_allow": True, "expected": "deny"},
    # Approved paths without second-factor verification (self-service enrollment & credential rotation)
    {"category": "approved-self-service-no-mfa", "action": "iam:CreateVirtualMFADevice", "resource": "arn:aws:iam::123456789012:mfa/self", "verified_session": False, "base_admin_allow": False, "expected": "allow"},
    {"category": "approved-self-service-no-mfa", "action": "iam:EnableMFADevice", "resource": "arn:aws:iam::123456789012:user/${aws:username}", "verified_session": False, "base_admin_allow": False, "expected": "allow"},
    {"category": "approved-self-service-no-mfa", "action": "iam:ListMFADevices", "resource": "arn:aws:iam::123456789012:user/${aws:username}", "verified_session": False, "base_admin_allow": False, "expected": "allow"},
    {"category": "approved-self-service-no-mfa", "action": "iam:ChangePassword", "resource": "arn:aws:iam::123456789012:user/${aws:username}", "verified_session": False, "base_admin_allow": False, "expected": "allow"},
    {"category": "approved-self-service-no-mfa", "action": "sts:GetSessionToken", "resource": "*", "verified_session": False, "base_admin_allow": True, "expected": "allow"},
    # Approved paths with second-factor verification (admin operations & self key rotation keep working)
    {"category": "approved-admin-with-mfa", "action": "eks:UpdateClusterConfig", "resource": "arn:aws:eks:us-east-1:123456789012:cluster/otterworks-dev", "verified_session": True, "base_admin_allow": True, "expected": "allow"},
    {"category": "approved-admin-with-mfa", "action": "iam:CreateAccessKey", "resource": "arn:aws:iam::123456789012:user/${aws:username}", "verified_session": True, "base_admin_allow": False, "expected": "allow"},
    {"category": "approved-admin-with-mfa", "action": "iam:DeleteAccessKey", "resource": "arn:aws:iam::123456789012:user/${aws:username}", "verified_session": True, "base_admin_allow": False, "expected": "allow"},
    {"category": "approved-admin-with-mfa", "action": "iam:DeactivateMFADevice", "resource": "arn:aws:iam::123456789012:user/${aws:username}", "verified_session": True, "base_admin_allow": False, "expected": "allow"},
]


def evaluate_enforcement_policy(policy, matrix=None):
    statements = policy["Statement"]
    if isinstance(statements, dict):
        statements = [statements]
    rows = []
    for case in matrix or DEFAULT_ENFORCEMENT_MATRIX:
        allowed = bool(case.get("base_admin_allow"))
        denied = False
        for stmt in statements:
            if _statement_applies(stmt, case["action"], case["resource"], case["verified_session"]):
                if stmt["Effect"] == "Deny":
                    denied = True
                elif stmt["Effect"] == "Allow":
                    allowed = True
        actual = "allow" if (allowed and not denied) else "deny"
        rows.append({
            "category": case["category"],
            "action": case["action"],
            "verified_session": case["verified_session"],
            "expected": case["expected"],
            "actual": actual,
            "passed": actual == case["expected"],
        })
    return rows


def scan_live_observer():
    import botocore.session

    session = botocore.session.get_session()
    region = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
    sts = session.create_client(
        "sts",
        aws_access_key_id=os.environ["CW_AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["CW_AWS_SECRET_ACCESS_KEY"],
        region_name=region,
    )
    creds = sts.assume_role(
        RoleArn=os.environ["CW_OBSERVER_ROLE_ARN"],
        RoleSessionName="otterworks-iam-admin-audit-ro",
    )["Credentials"]
    iam = session.create_client(
        "iam",
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
        region_name=region,
    )
    now = datetime.datetime.now(datetime.timezone.utc)
    admin_groups = set()
    for group in iam.list_groups()["Groups"]:
        gname = group["GroupName"]
        attached = [p["PolicyArn"] for p in iam.list_attached_group_policies(GroupName=gname)["AttachedPolicies"]]
        if ADMIN_POLICY_ARN in attached:
            admin_groups.add(gname)

    users = []
    for user in iam.list_users()["Users"]:
        uname = user["UserName"]
        attached = [p["PolicyArn"] for p in iam.list_attached_user_policies(UserName=uname)["AttachedPolicies"]]
        ugroups = [g["GroupName"] for g in iam.list_groups_for_user(UserName=uname)["Groups"]]
        is_admin = (ADMIN_POLICY_ARN in attached) or bool(set(ugroups) & admin_groups)
        mfa = iam.list_mfa_devices(UserName=uname)["MFADevices"]
        tags = {t["Key"]: t["Value"] for t in iam.list_user_tags(UserName=uname)["Tags"]}
        has_login = False
        try:
            iam.get_login_profile(UserName=uname)
            has_login = True
        except Exception:
            pass
        keys = []
        for meta in iam.list_access_keys(UserName=uname)["AccessKeyMetadata"]:
            lu = iam.get_access_key_last_used(AccessKeyId=meta["AccessKeyId"]).get("AccessKeyLastUsed", {})
            last_used = lu.get("LastUsedDate")
            keys.append({
                "key_id": meta["AccessKeyId"],
                "status": meta["Status"],
                "age_days": (now - meta["CreateDate"]).days,
                "created": meta["CreateDate"].strftime("%Y-%m-%d"),
                "last_used": last_used.strftime("%Y-%m-%d") if last_used else None,
                "last_svc": lu.get("ServiceName"),
            })
        last_console_ts = user.get("PasswordLastUsed")
        users.append({
            "user": uname,
            "is_admin": is_admin,
            "has_console_login": has_login,
            "console_last_used": last_console_ts.strftime("%Y-%m-%d") if last_console_ts else None,
            "direct_admin": ADMIN_POLICY_ARN in attached,
            "admin_groups": sorted(set(ugroups) & admin_groups),
            "all_groups": ugroups,
            "mfa_count": len(mfa),
            "keys": keys,
            "tags": tags,
        })
    return {"scanned_at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "read_only_observer": True, "users": users}


def write_audit_report(output_stem, summary, user_rows, key_rows, source_note):
    output = Path(output_stem)
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "source": source_note,
        "summary": summary,
        "admin_users": user_rows,
        "admin_keys": key_rows,
    }
    output.with_name(output.name + ".json").write_text(json.dumps(payload, indent=2) + "\n")

    from control_report import markdown_table

    user_cols = [
        ("user_id", "User (sanitized)"),
        ("scope", "Scope"),
        ("principal_type", "Type"),
        ("admin_via", "Admin via"),
        ("mfa_devices", "MFA"),
        ("stale_active_keys", "Active keys >90d"),
        ("console_last_used", "Console last used"),
        ("recommendation", "Dry-run recommendation"),
    ]
    key_cols = [
        ("id", "Key (sanitized)"),
        ("user_id", "User (sanitized)"),
        ("scope", "Scope"),
        ("status", "Status"),
        ("age_days", "Age (days)"),
        ("created", "Created"),
        ("last_used", "Last used"),
        ("last_service", "Last service"),
        ("dry_run_action", "Dry-run action"),
    ]
    md = [
        "# IAM Admin MFA and Access Key Audit (Dry Run)",
        "",
        f"Source: {source_note}",
        "",
        "## Summary",
        "",
        *(f"- **{k}**: {v}" for k, v in summary.items()),
        "",
        "## Admin Users (17 total)",
        "",
        markdown_table(user_rows, user_cols),
        "",
        "## Admin Access Keys",
        "",
        markdown_table(key_rows, key_cols),
        "",
    ]
    output.with_name(output.name + ".md").write_text("\n".join(md))


def main():
    parser = argparse.ArgumentParser(description="Audit IAM admin MFA / key age and verify offline MFA enforcement plans")
    sub = parser.add_subparsers(dest="command", required=True)

    audit_p = sub.add_parser("audit", help="Audit IAM inventory or live read-only observer scan")
    audit_p.add_argument("--input", help="Path to IAM inventory JSON/YAML")
    audit_p.add_argument("--live-observer", action="store_true", help="Run read-only Get/List/Describe scan via CW_OBSERVER_ROLE_ARN")
    audit_p.add_argument("--max-key-age-days", type=int, default=90)
    audit_p.add_argument("--output", required=True, help="Output stem for JSON and Markdown")

    mfa_p = sub.add_parser("verify-mfa-policy", help="Verify offline Terraform plan MFA enforcement policy")
    mfa_p.add_argument("plan", help="Path to Terraform plan JSON")
    mfa_p.add_argument("--address", default="module.iam_admin_governance[0].aws_iam_policy.enforce_mfa")
    mfa_p.add_argument("--output", required=True, help="Output stem for JSON and Markdown")

    args = parser.parse_args()
    try:
        if args.command == "audit":
            if args.live_observer:
                inventory = scan_live_observer()
                source_note = f"live read-only observer scan at {inventory['scanned_at_utc']} (sanitized, no AWS writes)"
            elif args.input:
                inventory = load(args.input)
                source_note = f"inventory file {args.input}"
            else:
                raise ValueError("pass --input or --live-observer")
            summary, user_rows, key_rows = audit_inventory(inventory, max_key_age_days=args.max_key_age_days, sanitize=True)
            write_audit_report(args.output, summary, user_rows, key_rows, source_note)
            return 0

        plan = load(args.plan)
        policy = policy_from_plan(plan, args.address)
        rows = evaluate_enforcement_policy(policy)
        allowed_rows = [r for r in rows if r["expected"] == "allow"]
        denied_rows = [r for r in rows if r["expected"] == "deny"]
        totals = {
            "allowed_passed": sum(r["passed"] for r in allowed_rows),
            "allowed_failed": sum(not r["passed"] for r in allowed_rows),
            "denied_passed": sum(r["passed"] for r in denied_rows),
            "denied_failed": sum(not r["passed"] for r in denied_rows),
        }
        report(
            args.output,
            "Offline IAM MFA enforcement policy verification",
            rows,
            [
                ("category", "Category"),
                ("action", "Action"),
                ("verified_session", "MFA present"),
                ("expected", "Expected"),
                ("actual", "Actual"),
                ("passed", "Passed"),
            ],
            totals,
        )
        return int(any(not r["passed"] for r in rows))
    except (KeyError, TypeError, ValueError, OSError) as error:
        print(f"IAM admin audit did not run: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
