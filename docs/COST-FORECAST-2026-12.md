# December 2026 AWS budget investigation

**Read-only snapshot: December 8, 2026 UTC.** AWS Budgets shows the account-wide
`My Monthly Cost Budget` forecast alarm at 100%: **$318.65 forecast on a $100.00
budget** ($84.78 actual in Budgets). This is not the project-tagged budget
defined in `demo-platform/infra/terraform/budget.tf`. No AWS resources changed.

## Before forecast and drivers

AWS Cost Explorer (unblended USD) reports **$321.04 for December** (80%
prediction interval **$271.88–$370.21**). Its $83.70 estimated actual for
December 1–7 plus its $237.34 daily forecast for December 8–31 reconciles to
that total at full precision. The AWS Budgets and Cost Explorer forecasts are
separate snapshots; the model below uses Cost Explorer only.

| Account-wide driver | Dec 1–7 | What the observer verified |
| --- | ---: | --- |
| EKS | $20.94 | $16.80 standard control plane and $4.14 extended support. CloudTrail records the December 2 upgrade to 1.35, the live version; Cost Explorer projects $57.60 more EKS spend, exactly the $0.10/h standard support rate over the remaining 24 days. Don't count the already-ended surcharge as future savings. |
| RDS | $12.74 | $8.54 was `CPUCredits:db.t3` ($68.60 in November). The CloudWatch `CPUSurplusCreditsCharged` series for the historical bookstore and SQL Server instances had 3,016 credits combined in December through the 3rd, when the billed usage ceased; the shared OtterWorks database had zero in its available samples through the 2nd. Neither historical instance appeared in current us-east-1 inventory or repo definitions. The metrics distinguish likely sources but don't reconcile every dollar to a resource. |
| EC2 compute | $12.53 | $4.60 of us-east-1 on-demand `t3.large` stopped appearing after December 3 and $3.94 of us-west-2 `t3.micro` has no current running match. Running us-east-1 EC2 inventory showed only the two default EKS Spot nodes, relaunched December 8 after six days at zero desired. Independent Cost Explorer daily service forecasts for December 8–31 put EC2 compute ($69.70) and EKS ($57.60) first among the three largest accrued services; RDS was $1.91. Filtered forecasts are not additive. |
| VPC, EC2 - Other, and ELB | $23.70 combined | Includes $5.04 of us-west-2 interface endpoint-hours, $5.02 of load balancer hours, $4.27 of us-east-1 in-use IPv4, and $3.48 of us-east-2 gp3 storage. No current west-region endpoints or east-region NAT matched the billed line items. Don't infer deletable assets from dated charges. |

Cost Explorer resource-level data was not enabled, so the service and
usage-type breakdown is billing evidence; resource attributions use AWS
describe, CloudWatch, and CloudTrail evidence instead. No ElastiCache clusters
were returned in us-east-1, us-east-2, or us-west-2; the optional shared cache
in `infrastructure/terraform/main.tf` already defaults off.

## Sizing decision

| Resource and Terraform | Current → proposed | Utilization and rollout gate | Monthly run rate before → after (modeled, 744 hours) |
| --- | --- | --- | ---: |
| `otterworks-dev/default`; `platform/terraform/environments/dev.tfvars` → `platform/terraform/modules/eks/main.tf` | 2 × Spot xlarge → restore the declared 1 × Spot xlarge after capacity approval | ASG CPU averaged 11.1% (14.0% p95 hourly average; 100.0% rounded peak) over 577 hourly buckets from Nov 8–Dec 2, with changing group size. Current nodes have only three five-minute CPU buckets each and peaked at 71.4% and 68.6%; no node memory metric was available in Container Insights. On Dec 8 CloudTrail and ASG history show an explicit change from 0 to 2. Before restoring one, confirm why two were requested, verify one-node pod CPU/memory/IP capacity and disruption budgets under representative load, and agree on the existing single-node outage tradeoff. Don't shrink the instance type on this evidence. | $71.28 → $35.49–$35.79 compute only |
| `otterworks-postgres-dev`; `infrastructure/terraform/main.tf` → `infrastructure/terraform/modules/database/main.tf` | `db.t3.small` → keep `db.t3.small` | 577 hourly buckets through Dec 2: 5.4% average CPU, 65.9% peak, minimum 680 MiB free, nonzero swap (157 MiB max), and 110 peak connections. It was stopped Dec 2 and started Dec 8, so the gap is not evidence of idle CPU. Halving RAM could reduce connection headroom; a same-memory `db.t4g.small` would save only $0.004/h and would first require moving off deprecated PostgreSQL 15.7 (that version isn't orderable for the class). Don't change the class or engine to address this alert. | $29.08 → $29.08, including 20 GiB gp2, before backups/IO or credit charges |
| `otterworks-dev` control plane; `platform/terraform/environments/dev.tfvars` → `platform/terraform/modules/eks/main.tf` | live 1.35 → keep 1.35 in standard support | No sizing knob for the control-plane fee. The repo still says 1.34; have the platform owner align the version and review the plan before applying the already-declared node count. Do not apply stale cluster configuration. | $74.40 → $74.40 at $0.10/h |

## After forecast — MODELED, not applied

Cost Explorer's $321.04 baseline follows the recent period in which the node
group was off. The independently filtered forecast for the two active xlarge
usage types totals **$0.024** for December 8–31; it does not support subtracting
a full extra node from the AWS forecast as if that node were already in it.
Instead, the following scenario rebases those projected Spot usage lines from
December 9 onward and assumes continuous operation for 552 hours. It keeps
other spend, including December 8, unchanged.

| December full-month scenario | Forecast | Over $100 budget |
| --- | ---: | ---: |
| AWS Cost Explorer baseline (observed forecast) | $321.04 | $221.04 |
| **MODELED before:** both current Spot nodes remain running | $373.90 | $273.90 |
| **MODELED after:** restore one Spot node, with rollout gates met | **$347.35–$347.57** | **$247.35–$247.57** |

For both modeled scenarios, start with $321.0438993790187, subtract $0.023
of filtered Spot forecast for December 9–31, then add 552 h times the modeled
hourly rate. The December 8 EC2 Spot price history snapshot for the live
placements was $0.0481/h for `t3.xlarge` in us-east-1a and $0.0477/h for
`t3a.xlarge` in us-east-1b. Use both rates for the two-node case and one or
the other for the one-node case. **Modeled savings are $26.33–$26.55 against
the same-uptime two-node baseline.** This is a scenario, not a new prediction
interval: Spot price and instance mix can change, independent forecasts need
not reconcile to the aggregate, and it excludes secondary EBS, IP, or
replacement tenant-capacity changes.

Even with the reduction, the account-wide budget stays over. The next action
is for the platform owner to check the two-node requirement and reconcile the
existing Terraform one-node target if safe; the account budget owner should
separately review cross-project and cross-region spend. No new Terraform size
is proposed solely to force a lower forecast.
