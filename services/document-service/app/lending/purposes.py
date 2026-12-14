"""What each loan document is for, and which ones a loan file needs."""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum


class Product(StrEnum):
    AUTO = "auto"
    MORTGAGE = "mortgage"


class DocumentPurpose(StrEnum):
    PHOTO_ID = "photo_id"
    PAY_STUB = "pay_stub"
    W2 = "w2"
    TAX_RETURN = "tax_return"
    BANK_STATEMENT = "bank_statement"
    CREDIT_REPORT = "credit_report"
    PURCHASE_ORDER = "purchase_order"
    VEHICLE_TITLE = "vehicle_title"
    INSURANCE_BINDER = "insurance_binder"
    TRADE_IN_PAYOFF = "trade_in_payoff"
    PURCHASE_AGREEMENT = "purchase_agreement"
    APPRAISAL = "appraisal"
    TITLE_COMMITMENT = "title_commitment"
    HAZARD_INSURANCE = "hazard_insurance"
    FLOOD_CERTIFICATE = "flood_certificate"
    LOAN_ESTIMATE = "loan_estimate"
    CLOSING_DISCLOSURE = "closing_disclosure"


@dataclass(frozen=True)
class PurposeRule:
    purpose: DocumentPurpose
    label: str
    products: frozenset[Product]
    max_age_days: int | None = None
    self_employed_only: bool = False
    trade_in_only: bool = False


_BOTH = frozenset({Product.AUTO, Product.MORTGAGE})
_AUTO = frozenset({Product.AUTO})
_MORTGAGE = frozenset({Product.MORTGAGE})

CATALOG: dict[DocumentPurpose, PurposeRule] = {
    rule.purpose: rule
    for rule in (
        PurposeRule(DocumentPurpose.PHOTO_ID, "Government photo ID", _BOTH),
        PurposeRule(DocumentPurpose.PAY_STUB, "Most recent pay stub", _BOTH, max_age_days=30),
        PurposeRule(DocumentPurpose.W2, "W-2, last two years", _MORTGAGE),
        PurposeRule(
            DocumentPurpose.TAX_RETURN,
            "Tax returns, last two years",
            _BOTH,
            self_employed_only=True,
        ),
        PurposeRule(
            DocumentPurpose.BANK_STATEMENT, "Bank statements, last 60 days", _MORTGAGE,
            max_age_days=60,
        ),
        PurposeRule(DocumentPurpose.CREDIT_REPORT, "Tri-merge credit report", _BOTH,
                    max_age_days=120),
        PurposeRule(DocumentPurpose.PURCHASE_ORDER, "Dealer buyer's order", _AUTO),
        PurposeRule(DocumentPurpose.VEHICLE_TITLE, "Vehicle title or MSO", _AUTO),
        PurposeRule(DocumentPurpose.INSURANCE_BINDER, "Auto insurance binder", _AUTO),
        PurposeRule(
            DocumentPurpose.TRADE_IN_PAYOFF, "Trade-in payoff letter", _AUTO,
            max_age_days=10, trade_in_only=True,
        ),
        PurposeRule(DocumentPurpose.PURCHASE_AGREEMENT, "Signed purchase agreement", _MORTGAGE),
        PurposeRule(DocumentPurpose.APPRAISAL, "Property appraisal", _MORTGAGE,
                    max_age_days=120),
        PurposeRule(DocumentPurpose.TITLE_COMMITMENT, "Title commitment", _MORTGAGE),
        PurposeRule(DocumentPurpose.HAZARD_INSURANCE, "Homeowners insurance", _MORTGAGE),
        PurposeRule(DocumentPurpose.FLOOD_CERTIFICATE, "Flood zone certificate", _MORTGAGE),
        PurposeRule(DocumentPurpose.LOAN_ESTIMATE, "Loan Estimate", _MORTGAGE),
        PurposeRule(DocumentPurpose.CLOSING_DISCLOSURE, "Closing Disclosure", _MORTGAGE),
    )
}

# Collected at closing rather than at intake, so they don't hold up review.
CLOSING_PURPOSES = frozenset({DocumentPurpose.CLOSING_DISCLOSURE})


def required_purposes(
    product: Product, *, self_employed: bool = False, has_trade_in: bool = False
) -> list[DocumentPurpose]:
    """The documents a loan file of this shape has to carry, in checklist order."""
    needed = []
    for rule in CATALOG.values():
        if product not in rule.products:
            continue
        if rule.self_employed_only and not self_employed:
            continue
        if rule.trade_in_only and not has_trade_in:
            continue
        needed.append(rule.purpose)
    return needed


def is_current(
    purpose: DocumentPurpose,
    received_at: datetime | None,
    document_date: date | None,
    as_of: date,
) -> bool:
    """Whether a document is still fresh enough to underwrite on."""
    rule = CATALOG[purpose]
    if rule.max_age_days is None:
        return True
    if received_at is None:
        return False
    return (as_of - received_at.date()).days <= rule.max_age_days
