{#
  11_reconciliation and the ad hoc storage reconcile: one row per table comparing the landed
  row count with the loaded row count for the business date, appended to the landed recon feed.
#}
{% set checks = [
    (20000000001, 'app_user'), (20000000002, 'user_profile'), (20000000003, 'team'),
    (20000000004, 'team_member'), (20000000005, 'role_grant'), (20000000006, 'sso_identity'),
    (20000000007, 'user_status_hist'), (20000000008, 'login_event'), (20000000009, 'user_activity_daily'),
    (20000000010, 'customer_account'), (20000000011, 'plan_catalog'), (20000000012, 'tax_rate'),
    (20000000013, 'subscription'), (20000000014, 'invoice_hdr'), (20000000015, 'invoice_line'),
    (20000000016, 'payment'), (20000000017, 'credit_note'), (20000000018, 'billing_adj'),
    (20000000019, 'usage_daily'), (20000000020, 'folder'), (20000000021, 'document'),
    (20000000022, 'doc_version'), (20000000023, 'doc_share'), (20000000024, 'doc_tag'),
    (20000000025, 'file_object'), (20000000026, 'doc_comment'), (20000000027, 'collab_session'),
    (20000000028, 'storage_usage_daily'), (20000000029, 'audit_event'), (20000000030, 'access_review'),
    (20000000031, 'retention_policy'), (20000000032, 'data_export_req'), (20000000033, 'compliance_flag'),
    (20000000034, 'security_alert'), (20000000035, 'legal_hold'), (20000000036, 'audit_daily_summary'),
    (21000000001, 'storage_usage_daily'),
] %}
{% set generated_ids = checks | map(attribute=0) | list + [20000000037] %}

with landed as (
    select recon_id, business_dt, customer_id, source_count, target_count, difference_count
    from {{ source('landing', 'audit_recon') }}
    where (recon_id in ({{ generated_ids | join(', ') }})) is not true
),

counts as (
    {% for recon_id, table in checks %}
    select {{ recon_id }}::bigint as recon_id,
        (select count(*) from {{ source('landing', table) }}) as source_count,
        (select count(*) from {{ ref(table) }}) as target_count
    union all
    {% endfor %}
    select 20000000037::bigint,
        (select count(*) from {{ source('landing', 'audit_recon') }}),
        (select count(*) from landed where recon_id < 10000000000)
),

combined as (
    select * from landed
    union all
    select recon_id, {{ business_date() }}, 0::bigint, source_count, target_count, source_count - target_count
    from counts
)

select recon_id, business_dt, customer_id, source_count, target_count,
    case when business_dt = {{ business_date() }} then source_count - target_count
         else difference_count end as difference_count
from combined
