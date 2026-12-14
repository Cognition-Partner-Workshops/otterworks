"""Fictional aerospace engine manufacturing and services concept-demo drive taxonomy."""
from __future__ import annotations

YEARS = [2024, 2025, 2026]
QUARTERS = ["Q1", "Q2", "Q3", "Q4"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
REGIONS = ["Americas", "Europe", "Middle East", "Africa", "Asia Pacific", "Greater China"]
OPERATORS = [
    "Harborview Air Cargo",
    "Summit Regional Airways",
    "Copperline Air Charter",
    "Bluehaven Airlines",
    "Northstar Freight Air",
    "Cedar Ridge Aviation Leasing",
    "Meridian Atlantic Airways",
    "Silverfern Pacific Air",
    "Redwood Express",
    "Lakeshore Commuter Air",
    "Brightwater Aero Leasing",
    "Moonstone Air Services",
]
ENGINES = [
    "ESN-2024-700231", "ESN-2024-700232", "ESN-2024-700233", "ESN-2024-700234",
    "ESN-2025-701241", "ESN-2025-701242", "ESN-2025-701243", "ESN-2025-701244",
    "ESN-2026-702251", "ESN-2026-702252", "ESN-2026-702253", "ESN-2026-702254",
]
PROGRAMS = [
    "AX-100 Narrowbody Turbofan", "AX-300 Widebody Turbofan", "AX-500 Regional Turbofan",
    "TP-40 Turboprop", "TS-700 Turboshaft", "MX-20 Military Turbofan",
    "AD-9 Marine Gas Turbine", "HX Hybrid Electric Demonstrator",
]

AXES = {
    "year": YEARS,
    "quarter": QUARTERS,
    "month": MONTHS,
    "region": REGIONS,
    "operator": OPERATORS,
    "engine": ENGINES,
    "program": PROGRAMS,
}

# Axis breadth at scale 1.0; selected() further scales each axis consistently.
AXIS_BASE = {
    "year": 3,
    "quarter": 4,
    "month": 2,
    "region": 6,
    "operator": 12,
    "engine": 12,
    "program": 8,
}


def _s(folder, name, type, expand=None, kind=None):
    spec = {"folder": folder, "name": name, "type": type, "expand": expand or []}
    if kind:
        spec["kind"] = kind
    return spec


DEPARTMENTS: dict[str, list[dict]] = {
    "Commercial Engines": [
        _s("Engine Build Records", "{engine} Build Record Packet", "pdf", ["engine"]),
        _s("Acceptance Tests", "{engine} Test Cell Acceptance Report", "docx", ["engine"]),
        _s("Fleet/Utilization", "{engine} Flight Hours and Cycles {year}", "xlsx",
           ["engine", "year"]),
        _s("Programs/Performance", "{program} Performance Summary {year}", "csv",
           ["program", "year"]),
        _s("Fleet/Quarterly Reviews", "{quarter} {year} Fleet Reliability Review", "xlsx",
           ["quarter", "year"]),
        _s("Fleet/Charts", "{quarter} {year} Commercial Fleet Reliability", "png",
           ["quarter", "year"], kind="chart"),
    ],
    "Services & MRO": [
        _s("Operator Onboarding/Service Agreements", "{operator} Service Agreement Checklist",
           "docx", ["operator"]),
        _s("Operator Onboarding/Fleet Plans", "{operator} Fleet Maintenance Plan", "pdf",
           ["operator"]),
        _s("Shop Visits", "{operator} Shop Visit Report {year}", "docx", ["operator", "year"]),
        _s("Shop Load/Quarterly", "{quarter} {year} Shop Load and Turnaround Report", "xlsx",
           ["quarter", "year"]),
        _s("On-Wing Support/Enrollment", "{operator} On-Wing Support Enrollment", "pdf",
           ["operator"]),
        _s("Removals/Activity", "{region} Engine Removal Activity {year}", "csv",
           ["region", "year"]),
    ],
    "Defense & Systems": [
        _s("Program Profiles", "{operator} Program Support Profile", "docx", ["operator"]),
        _s("Readiness Reviews", "{operator} Readiness Checklist {year}", "pdf",
           ["operator", "year"]),
        _s("Programs/Quarterly", "{quarter} {year} Program Milestone Review", "xlsx",
           ["quarter", "year"]),
        _s("Programs/Charts", "{quarter} {year} Program Delivery Trend", "png",
           ["quarter", "year"], kind="chart"),
        _s("Deliveries/Monthly", "{month} {year} Engine Delivery Statement", "pdf",
           ["month", "year"]),
        _s("Product Specifications", "{program} Specification Summary {year}", "docx",
           ["program", "year"]),
    ],
    "Quality & Airworthiness": [
        _s("Release Certificates", "{operator} Authorized Release Checklist", "docx",
           ["operator"]),
        _s("Non-Conformance/Quarterly", "{region} {quarter} {year} Non-Conformance Report",
           "xlsx", ["region", "quarter", "year"]),
        _s("Non-Conformance/Charts", "{quarter} {year} Non-Conformance Trend", "png",
           ["quarter", "year"], kind="chart"),
        _s("Airworthiness/Policies", "Continued Airworthiness Policy {year}", "pdf", ["year"]),
        _s("Safety Training", "Safety Management System Training Deck {year}", "pptx",
           ["year"]),
        _s("Service Bulletin Index", "{region} Service Bulletin Index {year}", "csv",
           ["region", "year"]),
        _s("Audits/Testing", "{quarter} {year} Quality System Audit Review", "md",
           ["quarter", "year"]),
    ],
    "Supply Chain": [
        _s("Materials/Castings", "{month} {year} Casting and Forging Supply Report", "xlsx",
           ["month", "year"]),
        _s("Materials/Quarterly Review", "{quarter} {year} Critical Parts Coverage Review",
           "pdf", ["quarter", "year"]),
        _s("Materials/Quarterly", "{quarter} {year} Delivery Forecast", "pdf",
           ["quarter", "year"]),
        _s("Spares Forecasts", "{region} Spare Parts Forecast {year}", "csv",
           ["region", "year"]),
        _s("Lead Times", "{program} Supplier Lead Time Sheet {year}", "csv",
           ["program", "year"]),
        _s("Policies", "Supplier Disruption Recovery Procedure", "md"),
    ],
    "Manufacturing Operations": [
        _s("Production Statements/Monthly", "{month} {year} Assembly Output Statement", "pdf",
           ["month", "year"]),
        _s("Site Procedures", "{region} Assembly Site Operating Procedure", "docx", ["region"]),
        _s("Parts/Reconciliation", "{month} {year} Serialized Parts Reconciliation", "xlsx",
           ["month", "year"]),
        _s("Parts/Controls", "{quarter} {year} Life-Limited Parts Control Review", "pdf",
           ["quarter", "year"]),
        _s("Exceptions", "{region} Production Exception Log", "csv", ["region"]),
    ],
    "Human Resources": [
        _s("Policies", "People Operations Handbook {year}", "pdf", ["year"]),
        _s("Training", "{quarter} {year} Safety and Conduct Training", "pptx",
           ["quarter", "year"]),
        _s("Workforce Planning", "{region} Workforce Plan {year}", "xlsx",
           ["region", "year"]),
        _s("Role Guides", "Assembly Technician Role Guide", "docx"),
        _s("Role Guides", "Field Service Engineer Role Guide", "docx"),
        _s("Role Guides", "Quality Inspector Role Guide", "docx"),
        _s("Role Guides", "Shop Planner Role Guide", "docx"),
    ],
    "Technology": [
        _s("Runbooks", "Technology Incident Response Runbook", "md"),
        _s("Security/Access Reviews", "{region} Access Review {year}", "xlsx",
           ["region", "year"]),
        _s("Change Management", "{quarter} {year} Change Calendar", "csv",
           ["quarter", "year"]),
        _s("Service Continuity", "{region} Service Continuity Test {year}", "pdf",
           ["region", "year"]),
        _s("Security/Assessments", "{year} Security Control Assessment", "docx", ["year"]),
    ],
}

ASSET_PLACEMENTS: list[tuple[str, tuple[str, ...]]] = []

DEPARTMENT_DOCS: dict[str, list[str]] = {
    "Commercial Engines": [
        "Engine Build Standard Summary",
        "Final Assembly Checklist",
        "Test Cell Acceptance Standards",
        "Fleet Reliability Review",
    ],
    "Services & MRO": [
        "Operator Onboarding Standard",
        "Shop Visit Workscope Framework",
        "On-Wing Support Guide",
        "Turnaround Time Monitoring Summary",
    ],
    "Defense & Systems": [
        "Program Governance Summary",
        "Readiness Review Framework",
        "Quarterly Milestone Brief",
        "Export Control Handling Guide",
    ],
    "Quality & Airworthiness": [
        "Quality System Overview",
        "Continued Airworthiness Policy",
        "Non-Conformance Escalation Guide",
        "Safety Management System Training Guide",
    ],
    "Supply Chain": [
        "Critical Parts Risk Framework",
        "Casting and Forging Supply Overview",
        "Supplier Disruption Playbook",
        "Spares Forecasting Method",
    ],
    "Manufacturing Operations": [
        "Assembly Site Operating Standard",
        "Serialized Parts Reconciliation Guide",
        "Life-Limited Parts Procedures",
        "Records Retention Guide",
    ],
    "Human Resources": [
        "People Operations Handbook",
        "Workforce Planning Summary",
        "Learning and Development Guide",
        "Safety and Conduct Standard",
    ],
    "Technology": [
        "Security Operations Overview",
        "Incident Response Runbook",
        "Service Continuity Standard",
        "Access Governance Guide",
    ],
}


def all_departments() -> list[str]:
    return list(DEPARTMENTS)
