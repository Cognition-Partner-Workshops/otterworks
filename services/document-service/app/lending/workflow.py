"""Loan stages, document review states, and the rules for moving between them."""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from app.lending.purposes import (
    CLOSING_PURPOSES,
    DocumentPurpose,
    Product,
    is_current,
    required_purposes,
)


class LoanStatus(StrEnum):
    APPLICATION = "application"
    DOCUMENTS_PENDING = "documents_pending"
    IN_REVIEW = "in_review"
    CONDITIONALLY_APPROVED = "conditionally_approved"
    CLEAR_TO_CLOSE = "clear_to_close"
    FUNDED = "funded"
    DECLINED = "declined"
    WITHDRAWN = "withdrawn"


class DocumentStatus(StrEnum):
    REQUESTED = "requested"
    RECEIVED = "received"
    VERIFIED = "verified"
    REJECTED = "rejected"
    WAIVED = "waived"


TERMINAL = frozenset({LoanStatus.FUNDED, LoanStatus.DECLINED, LoanStatus.WITHDRAWN})

TRANSITIONS: dict[LoanStatus, frozenset[LoanStatus]] = {
    LoanStatus.APPLICATION: frozenset({LoanStatus.DOCUMENTS_PENDING}),
    LoanStatus.DOCUMENTS_PENDING: frozenset({LoanStatus.IN_REVIEW}),
    LoanStatus.IN_REVIEW: frozenset(
        {LoanStatus.CONDITIONALLY_APPROVED, LoanStatus.DOCUMENTS_PENDING}
    ),
    LoanStatus.CONDITIONALLY_APPROVED: frozenset(
        {LoanStatus.CLEAR_TO_CLOSE, LoanStatus.IN_REVIEW}
    ),
    LoanStatus.CLEAR_TO_CLOSE: frozenset({LoanStatus.FUNDED}),
}

DOCUMENT_TRANSITIONS: dict[DocumentStatus, frozenset[DocumentStatus]] = {
    DocumentStatus.REQUESTED: frozenset({DocumentStatus.RECEIVED, DocumentStatus.WAIVED}),
    DocumentStatus.RECEIVED: frozenset({DocumentStatus.VERIFIED, DocumentStatus.REJECTED}),
    DocumentStatus.REJECTED: frozenset({DocumentStatus.RECEIVED, DocumentStatus.WAIVED}),
    DocumentStatus.VERIFIED: frozenset(),
    DocumentStatus.WAIVED: frozenset(),
}

# Days a borrower must hold the Closing Disclosure before a mortgage can close.
DISCLOSURE_WAITING_DAYS = 3


class WorkflowError(ValueError):
    """A move the loan workflow does not allow, with the reasons why."""

    def __init__(self, message: str, blockers: list[str] | None = None):
        super().__init__(message)
        self.blockers = blockers or []


@dataclass(frozen=True)
class ChecklistItem:
    purpose: DocumentPurpose
    status: DocumentStatus
    current: bool

    @property
    def satisfied(self) -> bool:
        if self.status == DocumentStatus.WAIVED:
            return True
        return self.status == DocumentStatus.VERIFIED and self.current

    @property
    def received(self) -> bool:
        return self.status in (
            DocumentStatus.RECEIVED, DocumentStatus.VERIFIED, DocumentStatus.WAIVED
        )


@dataclass(frozen=True)
class LoanFile:
    """What the workflow needs to know about a loan to judge a move."""

    product: Product
    status: LoanStatus
    self_employed: bool
    has_trade_in: bool
    closing_date: date | None
    disclosure_delivered_on: date | None
    documents: list[ChecklistItem]


def build_checklist(
    product: Product,
    self_employed: bool,
    has_trade_in: bool,
    slots: list[tuple[str, str, object, date | None]],
    as_of: date,
) -> list[ChecklistItem]:
    """Line up a loan's document slots against what its product requires.

    ``slots`` is (purpose, status, received_at, document_date) per document.
    """
    latest: dict[str, tuple[str, object, date | None]] = {}
    for purpose, status, received_at, document_date in slots:
        latest[purpose] = (status, received_at, document_date)
    items = []
    for purpose in required_purposes(
        product, self_employed=self_employed, has_trade_in=has_trade_in
    ):
        status, received_at, document_date = latest.get(
            purpose.value, (DocumentStatus.REQUESTED.value, None, None)
        )
        items.append(
            ChecklistItem(
                purpose=purpose,
                status=DocumentStatus(status),
                current=is_current(purpose, received_at, document_date, as_of),
            )
        )
    return items


def blockers_for(loan: LoanFile, target: LoanStatus) -> list[str]:
    """Reasons the loan cannot move to ``target`` yet; empty means it can."""
    intake = [d for d in loan.documents if d.purpose not in CLOSING_PURPOSES]
    blockers: list[str] = []
    if target == LoanStatus.IN_REVIEW:
        blockers += [f"{d.purpose.value} not received" for d in intake if not d.received]
    elif target == LoanStatus.CONDITIONALLY_APPROVED:
        blockers += [_unsatisfied(d) for d in intake if not d.satisfied]
    elif target == LoanStatus.CLEAR_TO_CLOSE:
        blockers += [_unsatisfied(d) for d in loan.documents if not d.satisfied]
        if loan.product == Product.MORTGAGE:
            blockers += _disclosure_blockers(loan)
    return blockers


def _unsatisfied(item: ChecklistItem) -> str:
    if item.status == DocumentStatus.VERIFIED and not item.current:
        return f"{item.purpose.value} is out of date"
    return f"{item.purpose.value} is {item.status.value}"


def _disclosure_blockers(loan: LoanFile) -> list[str]:
    if loan.closing_date is None:
        return ["closing date not scheduled"]
    if loan.disclosure_delivered_on is None:
        return ["closing disclosure not delivered"]
    if (loan.closing_date - loan.disclosure_delivered_on).days < DISCLOSURE_WAITING_DAYS:
        return [
            f"closing disclosure delivered {loan.disclosure_delivered_on.isoformat()}, "
            f"needs {DISCLOSURE_WAITING_DAYS} days before closing on "
            f"{loan.closing_date.isoformat()}"
        ]
    return []


def check_transition(loan: LoanFile, target: LoanStatus) -> None:
    """Raise WorkflowError unless the loan can move to ``target`` now."""
    if loan.status in TERMINAL:
        raise WorkflowError(f"loan is already {loan.status.value}")
    if target in (LoanStatus.DECLINED, LoanStatus.WITHDRAWN):
        return
    if target not in TRANSITIONS.get(loan.status, frozenset()):
        raise WorkflowError(f"cannot move from {loan.status.value} to {target.value}")
    blockers = blockers_for(loan, target)
    if blockers:
        raise WorkflowError(f"loan is not ready for {target.value}", blockers)


def check_document_transition(current: DocumentStatus, target: DocumentStatus) -> None:
    if target not in DOCUMENT_TRANSITIONS[current]:
        raise WorkflowError(f"document cannot move from {current.value} to {target.value}")
