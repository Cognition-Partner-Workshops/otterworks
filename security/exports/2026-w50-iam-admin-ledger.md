# Cloud control ledger

closed: 0, held: 0, amber: 1

| Control | Owner | Evidence | Before | After | Approved path | Status |
| --- | --- | --- | --- | --- | --- | --- |
| aws-iam-admin-users-and-keys | None | {'plan': 'security/exports/2026-w50-iam-mfa-policy-check.json', 'read': 'security/exports/2026-w50-iam-admin-evidence.json'} | {'result': 'fail', 'reference': '16 of 17 admin IAM users lack MFA and 8 active admin access keys exceed 90 days (3 OtterWorks-scoped admin users, 2 OtterWorks active stale keys).'} | {'result': 'not-run', 'reference': 'Offline MFA policy plan verified (6/6 denials without MFA, 9/9 approved paths); live AWS apply and key rotation await owner approval.'} | {'result': 'pass', 'reference': 'security/exports/2026-w50-iam-mfa-policy-check.md (offline plan allows MFA self-enrollment without MFA and admin/key-rotation actions with MFA).'} | amber |
