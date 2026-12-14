"""Fictional technology-solutions concept-demo drive taxonomy."""
from __future__ import annotations

YEARS = [2024, 2025, 2026]
QUARTERS = ["Q1", "Q2", "Q3", "Q4"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
REGIONS = ["Northeast", "Mid-Atlantic", "Southeast", "Midwest", "Southwest", "West"]
CLIENTS = [
    "Harborview Logistics LLC",
    "Summit Orchard Holdings Inc",
    "Copperline Renewable Energy Co",
    "Bluehaven Medical Supply Ltd",
    "Northstar Freightworks LLC",
    "Cedar Ridge Fabrication Inc",
    "Meridian Arts and Education Foundation",
    "Silverfern Data Systems LLC",
    "Redwood Robotics Group",
    "Lakeshore Community Foods Co-op",
    "Brightwater Industrial Design LLC",
    "Moonstone Property Services Inc",
]
QUOTES = [
    "QT-2024-100231", "QT-2024-100232", "QT-2024-100233", "QT-2024-100234",
    "QT-2025-101241", "QT-2025-101242", "QT-2025-101243", "QT-2025-101244",
    "QT-2026-102251", "QT-2026-102252", "QT-2026-102253", "QT-2026-102254",
]
PRODUCTS = [
    "Cloud", "Security", "Networking", "Data Center", "Digital Workspace",
    "Collaboration", "Managed Services", "Software Licensing",
]

AXES = {
    "year": YEARS,
    "quarter": QUARTERS,
    "month": MONTHS,
    "region": REGIONS,
    "client": CLIENTS,
    "quote": QUOTES,
    "product": PRODUCTS,
}

# Axis breadth at scale 1.0; selected() further scales each axis consistently.
AXIS_BASE = {
    "year": 3,
    "quarter": 4,
    "month": 2,
    "region": 6,
    "client": 12,
    "quote": 12,
    "product": 8,
}


def _s(folder, name, type, expand=None, kind=None):
    spec = {"folder": folder, "name": name, "type": type, "expand": expand or []}
    if kind:
        spec["kind"] = kind
    return spec


DEPARTMENTS: dict[str, list[dict]] = {
    "Sales Operations": [
        _s("Quotes", "{quote} Quote Packet", "pdf", ["quote"]),
        _s("Deal Desk/Approvals", "{quote} Deal Approval Memo", "docx", ["quote"]),
        _s("Orders/Order Histories", "{quote} Order History {year}", "xlsx", ["quote", "year"]),
        _s("Price Lists", "{product} Price List {year}", "csv", ["product", "year"]),
        _s("Pipeline/Quarterly Reviews", "{quarter} {year} Pipeline Review", "xlsx", ["quarter", "year"]),
        _s("Pipeline/Charts", "{quarter} {year} Bookings Trend", "png",
           ["quarter", "year"], kind="chart"),
    ],
    "Account Management": [
        _s("Customer Onboarding/Checklists", "{client} Onboarding Checklist", "docx", ["client"]),
        _s("Customer Onboarding/Agreements", "{client} Master Services Agreement", "pdf", ["client"]),
        _s("Account Reviews", "{client} Account Review {year}", "docx", ["client", "year"]),
        _s("Portfolio/Quarterly", "{quarter} {year} Account Coverage Report", "xlsx",
           ["quarter", "year"]),
        _s("Renewals/Enrollment", "{client} Renewal Enrollment", "pdf", ["client"]),
        _s("Orders/Activity", "{region} Order Activity {year}", "csv",
           ["region", "year"]),
    ],
    "Solution Architecture": [
        _s("Customer Profiles", "{client} Technology Profile", "docx", ["client"]),
        _s("Solution Designs", "{client} Solution Design {year}", "pdf",
           ["client", "year"]),
        _s("Bills of Materials/Quarterly", "{quarter} {year} Bill of Materials Review", "xlsx",
           ["quarter", "year"]),
        _s("Bills of Materials/Charts", "{quarter} {year} Solution Mix", "png",
           ["quarter", "year"], kind="chart"),
        _s("Assessments/Monthly", "{month} {year} Infrastructure Assessment", "pdf",
           ["month", "year"]),
        _s("Reference Architectures", "{product} Reference Architecture {year}", "docx",
           ["product", "year"]),
    ],
    "Contracts & Compliance": [
        _s("Vendor Due Diligence", "{client} Contract Review Checklist", "docx", ["client"]),
        _s("Delivery Risk/Quarterly", "{region} {quarter} {year} Delivery Risk Report", "xlsx",
           ["region", "quarter", "year"]),
        _s("Delivery Risk/Charts", "{quarter} {year} Delivery Risk Trend", "png",
           ["quarter", "year"], kind="chart"),
        _s("Policies", "Export and Trade Compliance Policy {year}", "pdf", ["year"]),
        _s("Training", "Data Privacy Training Deck {year}", "pptx", ["year"]),
        _s("Contract Index", "{region} Contract Index {year}", "csv", ["region", "year"]),
        _s("Controls/Testing", "{quarter} {year} Compliance Control Review", "md",
           ["quarter", "year"]),
    ],
    "Services Delivery": [
        _s("Utilization/Monthly", "{month} {year} Services Utilization Report", "xlsx",
           ["month", "year"]),
        _s("Statements of Work/Quarterly", "{quarter} {year} Statement of Work Review",
           "pdf", ["quarter", "year"]),
        _s("Capacity/Quarterly", "{quarter} {year} Delivery Capacity Forecast", "pdf",
           ["quarter", "year"]),
        _s("Project Forecasts", "{region} Project Forecast {year}", "csv", ["region", "year"]),
        _s("Rate Cards", "{product} Services Rate Card {year}", "csv", ["product", "year"]),
        _s("Runbooks", "Managed Services Escalation Procedure", "md"),
    ],
    "Distribution & Logistics": [
        _s("Shipments/Monthly", "{month} {year} Shipment Summary", "pdf",
           ["month", "year"]),
        _s("Configuration Centers", "{region} Configuration Center Procedure", "docx", ["region"]),
        _s("Inventory/Reconciliation", "{month} {year} Inventory Reconciliation", "xlsx",
           ["month", "year"]),
        _s("Inventory/Controls", "{quarter} {year} Asset Tagging Control Review", "pdf",
           ["quarter", "year"]),
        _s("Exceptions", "{region} Fulfillment Exception Log", "csv", ["region"]),
    ],
    "Human Resources": [
        _s("Policies", "People Operations Handbook {year}", "pdf", ["year"]),
        _s("Training", "{quarter} {year} Conduct and Privacy Training", "pptx",
           ["quarter", "year"]),
        _s("Workforce Planning", "{region} Workforce Plan {year}", "xlsx",
           ["region", "year"]),
        _s("Role Guides", "Account Manager Role Guide", "docx"),
        _s("Role Guides", "Solution Architect Role Guide", "docx"),
        _s("Role Guides", "Services Engineer Role Guide", "docx"),
        _s("Role Guides", "Configuration Technician Role Guide", "docx"),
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
    "Sales Operations": [
        "Deal Desk Policy Summary",
        "Quote-to-Order Checklist",
        "Pricing and Discount Standards",
        "Order Quality Review",
    ],
    "Account Management": [
        "Customer Onboarding Standard",
        "Account Planning Framework",
        "Renewals Playbook",
        "Account Coverage Summary",
    ],
    "Solution Architecture": [
        "Solution Design Governance Summary",
        "Cloud Readiness Framework",
        "Quarterly Solution Mix Brief",
        "Reference Architecture Guide",
    ],
    "Contracts & Compliance": [
        "Contract Risk Overview",
        "Export and Trade Compliance Policy",
        "Contract Exception Escalation Guide",
        "Data Privacy Training Guide",
    ],
    "Services Delivery": [
        "Services Delivery Framework",
        "Statement of Work Overview",
        "Managed Services Escalation Playbook",
        "Capacity Forecasting Method",
    ],
    "Distribution & Logistics": [
        "Configuration Center Standard",
        "Inventory Reconciliation Guide",
        "Order Fulfillment Procedures",
        "Records Retention Guide",
    ],
    "Human Resources": [
        "People Operations Handbook",
        "Workforce Planning Summary",
        "Learning and Development Guide",
        "Privacy and Conduct Standard",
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
