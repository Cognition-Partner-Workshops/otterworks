import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import iam_admin_audit


def sample_enforce_mfa_policy():
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "AllowViewAccountInfo",
                "Effect": "Allow",
                "Action": ["iam:GetAccountPasswordPolicy", "iam:ListVirtualMFADevices"],
                "Resource": "*",
            },
            {
                "Sid": "AllowManageOwnPasswords",
                "Effect": "Allow",
                "Action": ["iam:ChangePassword", "iam:GetUser"],
                "Resource": "arn:aws:iam::*:user/${aws:username}",
            },
            {
                "Sid": "AllowManageOwnAccessKeysWithMFA",
                "Effect": "Allow",
                "Action": [
                    "iam:CreateAccessKey",
                    "iam:DeleteAccessKey",
                    "iam:GetAccessKeyLastUsed",
                    "iam:ListAccessKeys",
                    "iam:UpdateAccessKey",
                ],
                "Resource": "arn:aws:iam::*:user/${aws:username}",
                "Condition": {"Bool": {"aws:MultiFactorAuthPresent": "true"}},
            },
            {
                "Sid": "AllowManageOwnVirtualMFADevice",
                "Effect": "Allow",
                "Action": ["iam:CreateVirtualMFADevice"],
                "Resource": "arn:aws:iam::*:mfa/*",
            },
            {
                "Sid": "AllowManageOwnUserMFA",
                "Effect": "Allow",
                "Action": [
                    "iam:EnableMFADevice",
                    "iam:GetMFADevice",
                    "iam:ListMFADevices",
                    "iam:ResyncMFADevice",
                ],
                "Resource": "arn:aws:iam::*:user/${aws:username}",
            },
            {
                "Sid": "AllowDeactivateOrDeleteOwnMFAWithMFA",
                "Effect": "Allow",
                "Action": ["iam:DeactivateMFADevice", "iam:DeleteVirtualMFADevice"],
                "Resource": ["arn:aws:iam::*:mfa/*", "arn:aws:iam::*:user/${aws:username}"],
                "Condition": {"Bool": {"aws:MultiFactorAuthPresent": "true"}},
            },
            {
                "Sid": "DenyAllExceptListedIfNoMFA",
                "Effect": "Deny",
                "NotAction": [
                    "iam:ChangePassword",
                    "iam:CreateVirtualMFADevice",
                    "iam:EnableMFADevice",
                    "iam:GetAccountPasswordPolicy",
                    "iam:GetMFADevice",
                    "iam:GetUser",
                    "iam:ListMFADevices",
                    "iam:ListVirtualMFADevices",
                    "iam:ResyncMFADevice",
                    "sts:GetSessionToken",
                ],
                "Resource": "*",
                "Condition": {"BoolIfExists": {"aws:MultiFactorAuthPresent": "false"}},
            },
        ],
    }


class IamAdminAuditTests(unittest.TestCase):
    def test_scope_classification_and_stale_key_triage(self):
        inventory = {
            "users": [
                {
                    "user": "alice-otterworks",
                    "is_admin": True,
                    "has_console_login": True,
                    "console_last_used": "2026-11-01",
                    "direct_admin": False,
                    "admin_groups": ["OtterworksAdmins"],
                    "all_groups": ["OtterworksAdmins"],
                    "mfa_count": 0,
                    "keys": [
                        {"key_id": "SYNTHETIC_KEY_1", "status": "Active", "age_days": 120, "created": "2026-08-01"},
                        {"key_id": "SYNTHETIC_KEY_2", "status": "Inactive", "age_days": 200, "created": "2026-05-01"},
                    ],
                    "tags": {},
                },
                {
                    "user": "bot-otterworks",
                    "is_admin": True,
                    "has_console_login": False,
                    "console_last_used": None,
                    "direct_admin": True,
                    "admin_groups": [],
                    "all_groups": [],
                    "mfa_count": 0,
                    "keys": [
                        {"key_id": "SYNTHETIC_KEY_3", "status": "Active", "age_days": 20, "created": "2026-11-18"},
                    ],
                    "tags": {"purpose": "otterworks-ci"},
                },
                {
                    "user": "other-team-admin",
                    "is_admin": True,
                    "has_console_login": True,
                    "console_last_used": "2026-12-01",
                    "direct_admin": False,
                    "admin_groups": ["Partner-DEs"],
                    "all_groups": ["Partner-DEs"],
                    "mfa_count": 1,
                    "keys": [
                        {"key_id": "SYNTHETIC_KEY_4", "status": "Active", "age_days": 150, "created": "2026-07-01"},
                    ],
                    "tags": {},
                },
            ]
        }
        summary, users, keys = iam_admin_audit.audit_inventory(inventory, max_key_age_days=90, sanitize=True)
        self.assertEqual(summary["admin_users_total"], 3)
        self.assertEqual(summary["admin_users_without_mfa"], 2)
        self.assertEqual(summary["admin_users_otterworks"], 2)
        self.assertEqual(summary["admin_users_shared_account"], 1)
        self.assertEqual(summary["active_admin_keys_over_max_age"], 2)
        self.assertEqual(summary["active_admin_keys_over_max_age_otterworks"], 1)
        self.assertEqual(summary["inactive_admin_keys_over_max_age"], 1)

        by_rec = {row["recommendation"]: row for row in users}
        self.assertIn("enforce-mfa-via-otterworks-admins-policy", by_rec)
        self.assertIn("migrate-to-short-lived-sts-role", by_rec)
        self.assertIn("compliant", by_rec)
        self.assertTrue(all(row["user_id"].startswith("user-") for row in users))
        self.assertTrue(all(row["id"].startswith("key-") for row in keys))

    def test_mfa_policy_denies_without_mfa_and_allows_approved_paths(self):
        rows = iam_admin_audit.evaluate_enforcement_policy(sample_enforce_mfa_policy())
        self.assertTrue(all(row["passed"] for row in rows), rows)
        denied = [row for row in rows if row["expected"] == "deny"]
        allowed = [row for row in rows if row["expected"] == "allow"]
        self.assertGreaterEqual(len(denied), 6)
        self.assertGreaterEqual(len(allowed), 9)

    def test_mfa_policy_flags_missing_deny_statement(self):
        broken_policy = {"Version": "2012-10-17", "Statement": sample_enforce_mfa_policy()["Statement"][:-1]}
        rows = iam_admin_audit.evaluate_enforcement_policy(broken_policy)
        deny_failures = [row for row in rows if row["expected"] == "deny" and not row["passed"]]
        self.assertEqual(len(deny_failures), 6)

    def test_policy_from_plan_and_report_output(self):
        address = "module.iam_admin_governance[0].aws_iam_policy.enforce_mfa"
        plan = {
            "resource_changes": [
                {
                    "address": address,
                    "type": "aws_iam_policy",
                    "change": {"after": {"policy": json.dumps(sample_enforce_mfa_policy())}},
                }
            ]
        }
        policy = iam_admin_audit.policy_from_plan(plan, address)
        rows = iam_admin_audit.evaluate_enforcement_policy(policy)
        self.assertTrue(all(row["passed"] for row in rows))

        with tempfile.TemporaryDirectory() as tmp:
            stem = Path(tmp) / "audit"
            summary, users, keys = iam_admin_audit.audit_inventory({"users": []}, sanitize=True)
            iam_admin_audit.write_audit_report(stem, summary, users, keys, "synthetic test")
            self.assertTrue((Path(tmp) / "audit.json").exists())
            self.assertTrue((Path(tmp) / "audit.md").exists())


if __name__ == "__main__":
    unittest.main()
