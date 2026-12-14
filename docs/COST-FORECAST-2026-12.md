# December 2026 AWS budget investigation

Read-only snapshot: December 8, 2026 UTC. The account-wide AWS Budgets alarm
shows **$318.65 forecast on a $100.00 budget** ($84.78 actual). This is not the
project-tagged budget in `demo-platform/infra/terraform/budget.tf`. For all
comparisons below, use the same Cost Explorer unblended USD forecast:
**$321.04 before → $301.59 MODELED after** an owner-approved EKS node
reduction. That would leave **$201.59 over budget**. No AWS resources changed.

## What makes up the $321.04

| Service | Nov actual | Dec 1–7 actual | Dec 8–31 AWS forecast | Dec before |
| --- | ---: | ---: | ---: | ---: |
| EC2 compute | $75.32 | $12.53 | $69.70 | $82.23 |
| EKS | $72.00 | $20.94 | $57.60 | $78.54 |
| EC2 - Other | $41.87 | $8.56 | $28.40 | $36.96 |
| VPC | $31.93 | $10.12 | $25.37 | $35.49 |
| Elastic Load Balancing | $30.28 | $5.02 | $12.96 | $17.98 |
| Bedrock AgentCore | $17.07 | $3.74 | $13.39 | $17.13 |
| RDS | $126.64 | $12.74 | $1.91 | $14.65 |
| CloudWatch | $28.75 | $2.05 | $11.59 | $13.64 |
| Cost Explorer | $5.56 | $2.46 | $7.15 | $9.60 |
| Other services (all under $5 each in December) | $28.41 | $5.55 | $9.19 | $14.74 |
| Unallocated forecast difference | — | — | $0.08 | $0.08 |
| **Account total** | **$457.83** | **$83.70** | **$237.34** | **$321.04** |

Sources: Cost Explorer daily usage grouped by `SERVICE` and `USAGE_TYPE`
(December 1–7 and November, including all pages) and daily forecasts filtered
independently by service (December 8–31). The December actual is estimated.
The aggregate forecast's 80% prediction interval is $271.88–$370.21.
Filtered service forecasts total $237.26 before the $0.08 reconciliation
line; they are independent predictions, not a partition of the AWS model.
Columns can differ by a cent from rounding. The largest other December lines
are Secrets Manager ($4.49), KMS ($4.33), Redshift ($1.74), ECR ($1.45) and
ECS/Fargate ($1.39).

**EKS and EC2 compute are $160.77 of the forecast; networking, EC2 non-compute
and load balancing are another $90.43.** The $100 limit applies across linked
accounts and projects. One continuously enabled EKS control plane and its
shared load balancer alone run about $91 per 31-day month before any worker,
database, network, or logging charges.

### Usage and resource attribution

Forecasts below use both `SERVICE` and `USAGE_TYPE` filters. A missing
forecast is not zero. Resource-level billing is not enabled; where live
inventory or telemetry doesn't identify the consumer, the dollars remain
unassigned rather than being used to justify a Terraform change.

| Usage | Nov actual | Dec 1–7 actual | Dec 8–31 forecast | Resource evidence and decision |
| --- | ---: | ---: | ---: | --- |
| EKS control plane, standard / extended | $72.00 / $0.00 | $16.80 / $4.14 | $57.60 / $0.02 | 168 standard hours plus 8.28 extended-support hours billed as a surcharge. The observer found one cluster across enabled regions, `otterworks-dev`, and CloudTrail records its December 2 upgrade to 1.35. It has live `STANDARD` support policy; the $57.60 forecast matches the $0.10/h standard rate exactly. The $0.02 independent extended-support prediction isn't included in the EKS service total. No ongoing premium claimed as savings. |
| EC2 Spot `t3.xlarge` / `t3a.xlarge` | $54.28 / $6.08 | $1.67 / $1.62 | $32.48 / $6.67 | 36.09 and 37.36 billed hours. The two running us-east-1 instances are the default managed group, both Spot; no on-demand node group is deployed. Terraform already declares one node. |
| EC2 on-demand east `t3.large` / west `t3.micro` | $5.64 / $0.09 | $4.60 / $3.94 | $6.55 / unavailable | 55.30 east hours; billing stopped after Dec 3 and no live match was found. 378.93 west hours in a different linked account; partial Dec 8 still showed charges. No instance owner or utilization can be verified with the allowed role. |
| Other EC2 compute | — | $0.70 | ~$24.00 not attributed | December actual includes 0.18 hours ($0.68) of the us-east-2 `c5n.metal`, now stopped ($0.01 filtered forecast). The rest of the EC2 service forecast is not allocated to an instance type by the usable filters above; a plausible contributor is the linked-account compute lacking a forecast, not a verified assignment. |
| EBS us-east-2 gp3 / snapshots | $1.38 / $7.38 | $3.48 / $1.71 | $12.38 / $6.41 | The only east-2 volume found was a 200 GiB gp3 root disk still attached to the stopped Teradata demo; one hour had read/write activity, none was observed afterward. Eleven completed east-2 snapshots include demo restore points, some without tags. Review owner and retention before cleanup; snapshots are billed by incremental storage, not by their listed disk sizes. |
| Other gp3 / NAT gateway hours | $3.47 / $27.27 | $0.39 / $2.52 | $2.45 / $0.02 | Two 20 GiB gp3 boot disks are attached to the live nodes. No unattached volumes or live NATs in the three billed compute regions. CloudTrail records a us-east-1 NAT deletion December 3; the active repo VPC already has NAT disabled. No future NAT savings assumed. |
| VPC west interface endpoints | $0.27 | $5.04 | unavailable | 504 endpoint-hours. Billing ties them to the separate linked account, not this Terraform stack; partial December 8 still showed charges. The observer found no west endpoints in its own account. |
| Public IPv4 east-1 in use / east-2 idle | $29.53 / $0.24 | $4.27 / $0.81 | $8.64 / $2.88 | 854.45 and 161.02 address-hours. Currently observed: east-2 EIP associated with the stopped Teradata instance; east-1 allocation associated with an untagged endpoint ENI in a different VPC from OtterWorks. The two worker nodes and ingress also use the public network. Do not equate historical address-hours with a count of unused EIPs. |
| Load balancer hours | $30.24 | $5.02 | $12.96 | 223 billed hours (more than the 168 hours possible for one December-to-date LB). Live inventory in the billed regions shows one NLB, no ALB or Classic ELB. Tags identify shared `ingress-nginx`; both targets are healthy in each group, with 1,940 new flows in seven days. Keep it; historical excess hours cannot be attributed to a second live LB. |
| RDS t3 surplus credits | $68.60 | $8.54 | unavailable | CloudWatch shows 3,016 combined surplus credits in December for the historical bookstore and SQL Server databases; CloudTrail confirms both were deleted December 3 and billing stops after that date. The shared OtterWorks database had zero in the available series. No future savings claimed. |
| RDS `db.t3.small` / `db.t3.micro` / gp2 | $25.97 / $24.51 / $5.86 | $0.89 / $2.44 / $0.86 | $0.02 / $0.02 / $1.76 | 24.68 small and 110.80 micro instance-hours. The only live instance in the three billed compute regions is the 20 GiB gp2, single-AZ `otterworks-postgres-dev` small. It was stopped December 2–8; its low instance forecast is not the continuously running list price. |
| CloudWatch vended log ingestion | $22.01 | $1.97 | $11.26 | 7.89 billed ingestion units in December; the EKS control-plane log group received 8.47 GB in the same dates and keeps seven days of API and audit logs. The observer cannot isolate the bill by stream or confirm either stream can be disabled. |
| Bedrock AgentCore runtime memory | $16.13 | $3.56 | $12.81 | Consumption, not an instance class. AgentCore lists ready runtimes, including one with a matching CloudWatch runtime log group; no account-level usage-to-runtime allocation or matching Terraform in this repo. Route to runtime owner to check idle/session usage. |
| Cost Explorer paid requests | $5.28 | $2.38 | $6.81 | 238 billed API requests in December 1–7; owner should check polling and batching. No infrastructure capacity knob. |
| Data transfer, ElastiCache | — | <$0.10 related transfer; $0 cache | no material service line | Regional EC2 transfer was $0.04 in December 1–7 ($2.27 in November); cross-region ECR egress was $0.03. No provisioned or serverless cache in the three billed compute regions; shared cache/search defaults are off in the application Terraform. |

The other amounts inside large service forecasts are not all attributable:
the VPC forecast has about $13.85 beyond the two IPv4 filters and EC2 - Other
about $7.13 beyond the EBS/NAT filters. Together with EC2 compute's $24.00,
these are explicitly accounted for in the service table, not verified
rightsizing opportunities. The linked account incurred **$9.64** of the
December-to-date total, including the west endpoint and `t3.micro` charges;
its independent account-level forecast returned insufficient history.

## Terraform and rollout decisions

| Asset | Current → proposed | Monthly run rate (modeled, 744 hours) | Owner / Terraform |
| --- | --- | ---: | --- |
| EKS system group | 2 Spot xlarge → 1 Spot xlarge, after approval | $71.28 → $35.49–$35.79 for compute | `platform/terraform/environments/dev.tfvars` already declares desired/min/max 1/1/2; live is 2/0/4. The PR updates the same file's EKS version from stale 1.34 to live 1.35, which is in standard support until 2027-03-27. This removes the stale-version conflict from a later platform plan; the version edit itself generates no December savings. The resource is `module.eks.aws_eks_node_group.default` in `platform/terraform/modules/eks/main.tf`. |
| One EKS control plane | Standard support, 1.35 → unchanged | $74.40 → $74.40 | `module.eks.aws_eks_cluster.main` in the platform EKS module. Schedule the next bump before the support deadline. |
| Shared PostgreSQL | `db.t3.small`, 20 GiB gp2, single-AZ → unchanged | $29.08 → $29.08 before backups/IO/credits | `module.database.aws_db_instance.postgres` in `infrastructure/terraform/modules/database/main.tf`, class set by `infrastructure/terraform/main.tf`. CPU averaged 5.4%, peaked 65.9%; 680 MiB minimum free, 157 MiB peak swap, 110 peak connections in 577 hourly buckets through Dec 2. Don't halve RAM. A same-memory `db.t4g.small` saves only $0.004/h and requires a minor upgrade from deprecated 15.7, which isn't orderable for that class. |
| Shared ingress NLB | One active NLB → unchanged | $16.74 → $16.74 before LCU charges | Kubernetes-owned, created by `scripts/lib/ingress-nginx.sh`, not a Terraform LB. It serves healthy targets. |
| Teradata east-2 persistent storage and EIP | Stopped instance, 200 GiB gp3 and one idle IPv4 → owner review only | ~$19.72 while retained, excluding snapshots | AWS tags say Terraform but no matching resource definition in this repo. Demo owner should confirm restart/restore needs, then retire via its owning Terraform, or handle unowned snapshots manually after retention/dependency checks. No EBS volume can be shrunk in place. |
| West linked-account EC2 and endpoints | Unknown resource sizes → owner review only | Not verified | The payer must route to that account's owner for EC2 utilization, any redundant endpoints and source configuration. No resource write or estimate included. |

**Gate the node reconciliation:** CloudTrail and ASG history show that an
operator explicitly requested two nodes on December 8 after six days at
zero. The prior group's CPU averaged 11.1% across 577 hourly buckets with
varying group size, and reached 100% instantaneous peak. The current nodes
had just three five-minute CPU buckets each, peaking at 71.4% and 68.6%; no
node memory datapoints were available. Before reconciling to the existing
one-node target, confirm why two were requested, check pod CPU/memory/IP
capacity and disruption budgets under representative load, and agree to
the single-node ingress outage tradeoff. Do not change the instance type
or schedule a scale-in solely from the historical average. Review the
whole platform plan before any approved deployment.

## Before and after on one basis

| December Cost Explorer basis | Dec 1–7 actual | Dec 8–31 forecast | December total | Over budget |
| --- | ---: | ---: | ---: | ---: |
| **Before — AWS forecast** | $83.70 | $237.34 | **$321.04** | $221.04 |
| **After — MODELED, if one-node target is approved for Dec 9 onward** | $83.70 | $217.90 | **$301.59** | $201.59 |

Only subtract savings already covered by the AWS forecast: separately
filtering the two Spot usage lines gives $39.15 for Dec 8–31, of which
**$38.90** is in Dec 9–31. Assuming that forecast usage belongs to the
current group and halving the group's node count halves its projected
Spot cost at the forecast instance mix, the modeled reduction is
`$38.898986 / 2 = $19.449493`. Apply that change only to EC2 compute
($82.23 → $62.78 for December); all other lines and December 8 are unchanged.
No savings are booked for owner-review items, related IP/EBS, or future
EKS support policy. If the capacity gate isn't met, use the unadjusted
$321.04 forecast. Spot prices and usage mix can change.

The separate **continuous-operation run rate** uses the observed
December 8 Spot rates of $0.0481/h for `t3.xlarge` in us-east-1a and
$0.0477/h for `t3a.xlarge` in us-east-1b. The second node would cost
$26.33–$26.55 over 552 hours if running continuously, or $35.49–$35.79
per 744-hour month. Those physical run rates are not the cut to the
AWS forecast, which already reflects varying utilization and uptime.

The budget owner should use the service breakdown to prioritize broader
decisions: first review the off-repo/linked-account assets and operational
retention, then decide whether a continuously available EKS stack and
the other account workloads can fit the $100 limit. The EKS node change
alone cannot do that.
