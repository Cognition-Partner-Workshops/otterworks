# IAM Admin MFA and Access Key Audit (Dry Run)

Source: live read-only observer scan at 2026-12-08T14:18:06Z (sanitized, no AWS writes)

## Summary

- **admin_users_total**: 17
- **admin_users_without_mfa**: 16
- **admin_users_otterworks**: 3
- **admin_users_shared_account**: 14
- **active_admin_keys_total**: 13
- **active_admin_keys_over_max_age**: 8
- **active_admin_keys_over_max_age_otterworks**: 2
- **inactive_admin_keys_over_max_age**: 3
- **max_key_age_days**: 90

## Admin Users (17 total)

| User (sanitized) | Scope | Type | Admin via | MFA | Active keys >90d | Password last used | Dry-run recommendation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| user-3f0c9b03e8e3 | shared-account | human-console | group:Partner-DEs | 2 | 0 | 2026-12-07 | compliant |
| user-1abac04ec7b1 | shared-account | programmatic | direct:AdministratorAccess | 0 | 0 | none | out-of-scope-shared-account-programmatic |
| user-af99ccc8facf | shared-account | programmatic | direct:AdministratorAccess | 0 | 0 | none | out-of-scope-shared-account-programmatic |
| user-2dae58042b86 | shared-account | programmatic | direct:AdministratorAccess | 0 | 1 | none | out-of-scope-shared-account-programmatic |
| user-bb2523eab660 | shared-account | programmatic | direct:AdministratorAccess | 0 | 1 | none | out-of-scope-shared-account-programmatic |
| user-09440e33dfda | shared-account | programmatic | direct:AdministratorAccess | 0 | 1 | none | out-of-scope-shared-account-programmatic |
| user-f3fe5a51a2be | shared-account | human-console | direct:AdministratorAccess | 0 | 0 | 2026-11-02 | out-of-scope-shared-account-human-mfa |
| user-7a1b812e3f58 | otterworks | programmatic | direct:AdministratorAccess | 0 | 0 | none | migrate-to-short-lived-sts-role |
| user-5ce9ce22af5f | otterworks | programmatic | group:OtterworksAdmins | 0 | 0 | none | migrate-to-short-lived-sts-role |
| user-38a87418e700 | shared-account | programmatic | group:Partner-DEs | 0 | 2 | none | out-of-scope-shared-account-programmatic |
| user-b668cda1acbb | shared-account | human-console | direct:AdministratorAccess, group:Partner-DEs | 0 | 0 | 2026-12-07 | out-of-scope-shared-account-human-mfa |
| user-119c9ae6f9ca | shared-account | human-console | group:Partner-DEs | 0 | 0 | 2026-07-21 | out-of-scope-shared-account-human-mfa |
| user-162094c4d871 | shared-account | human-console | direct:AdministratorAccess | 0 | 1 | 2026-12-08 | out-of-scope-shared-account-human-mfa |
| user-27511e620b42 | otterworks | human-console | group:OtterworksAdmins | 0 | 2 | 2026-08-07 | enforce-mfa-via-otterworks-admins-policy |
| user-d6a72360eeb5 | shared-account | human-console | direct:AdministratorAccess | 0 | 0 | 2026-02-04 | out-of-scope-shared-account-human-mfa |
| user-3caeb1fe9939 | shared-account | human-console | direct:AdministratorAccess | 0 | 0 | 2026-07-13 | out-of-scope-shared-account-human-mfa |
| user-837f8527e1a5 | shared-account | human-console | direct:AdministratorAccess | 0 | 0 | none | out-of-scope-shared-account-human-mfa |

## Admin Access Keys

| Key (sanitized) | User (sanitized) | Scope | Status | Age (days) | Created | Last used | Last service | Dry-run action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| key-544257eff83e | user-1abac04ec7b1 | shared-account | Active | 69 | 2026-09-30 | 2026-11-26 | s3 | monitor |
| key-91e14b3c3be8 | user-af99ccc8facf | shared-account | Active | 58 | 2026-10-11 | 2026-12-07 | ec2 | monitor |
| key-9b6d91bb270a | user-2dae58042b86 | shared-account | Inactive | 190 | 2026-05-31 | 2026-06-23 | ec2 | notify-owner-to-delete-inactive |
| key-12e92828420e | user-2dae58042b86 | shared-account | Active | 166 | 2026-06-24 | 2026-12-08 | iam | notify-owner-to-rotate |
| key-92216aaafac0 | user-bb2523eab660 | shared-account | Active | 84 | 2026-09-15 | 2026-12-01 | dynamodb | monitor |
| key-c9f098ae747b | user-bb2523eab660 | shared-account | Active | 227 | 2026-04-24 | 2026-09-15 | aws-mcp | notify-owner-to-rotate |
| key-561bcd407051 | user-09440e33dfda | shared-account | Active | 159 | 2026-07-02 | 2026-07-02 | transform-custom | notify-owner-to-rotate |
| key-16271948ccbf | user-f3fe5a51a2be | shared-account | Inactive | 412 | 2025-10-21 | 2026-07-23 | sts | notify-owner-to-delete-inactive |
| key-d3fdfdadb0ab | user-7a1b812e3f58 | otterworks | Active | 19 | 2026-11-19 | 2026-11-28 | elasticloadbalancing | monitor |
| key-405f37d552b3 | user-5ce9ce22af5f | otterworks | Active | 35 | 2026-11-02 | 2026-12-08 | s3 | monitor |
| key-585e6c42164e | user-38a87418e700 | shared-account | Active | 118 | 2026-08-11 | 2026-12-08 | sts | notify-owner-to-rotate |
| key-350f018069b1 | user-38a87418e700 | shared-account | Active | 118 | 2026-08-11 | never | N/A | notify-owner-to-rotate |
| key-e199d9e513c7 | user-b668cda1acbb | shared-account | Inactive | 224 | 2026-04-28 | 2026-04-30 | scheduler | notify-owner-to-delete-inactive |
| key-6bfb2af74b2e | user-162094c4d871 | shared-account | Active | 282 | 2026-02-28 | 2026-12-08 | sts | notify-owner-to-rotate |
| key-ea85d8fadc1a | user-27511e620b42 | otterworks | Active | 126 | 2026-08-04 | 2026-08-04 | sts | rotate-and-deactivate |
| key-478320fa4851 | user-27511e620b42 | otterworks | Active | 138 | 2026-07-22 | 2026-07-30 | sts | rotate-and-deactivate |
