-- M_RECON_TOTALS
select recon_id, source_count, target_count, difference_count
from {{ ref('audit_recon') }}
where business_dt = {{ business_date() }}
