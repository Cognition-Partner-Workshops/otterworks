"""Tests for the loan checklist and stage rules."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.lending.purposes import DocumentPurpose, Product, is_current, required_purposes
from app.lending.workflow import (
    ChecklistItem,
    DocumentStatus,
    LoanFile,
    LoanStatus,
    WorkflowError,
    blockers_for,
    check_document_transition,
    check_transition,
)

TODAY = date(2026, 12, 9)


def _verified(product: Product, **kwargs) -> list[ChecklistItem]:
    return [
        ChecklistItem(purpose=p, status=DocumentStatus.VERIFIED, current=True)
        for p in required_purposes(product, **kwargs)
    ]


def _loan(product: Product, status: LoanStatus, docs=None, **kwargs) -> LoanFile:
    return LoanFile(
        product=product,
        status=status,
        self_employed=False,
        has_trade_in=False,
        closing_date=kwargs.get("closing_date"),
        disclosure_delivered_on=kwargs.get("disclosure_delivered_on"),
        documents=docs if docs is not None else _verified(product),
    )


def test_auto_checklist_has_vehicle_documents_and_no_appraisal():
    purposes = required_purposes(Product.AUTO)
    assert DocumentPurpose.VEHICLE_TITLE in purposes
    assert DocumentPurpose.INSURANCE_BINDER in purposes
    assert DocumentPurpose.APPRAISAL not in purposes
    assert DocumentPurpose.TRADE_IN_PAYOFF not in purposes


def test_trade_in_and_self_employed_add_documents():
    auto = required_purposes(Product.AUTO, has_trade_in=True, self_employed=True)
    assert DocumentPurpose.TRADE_IN_PAYOFF in auto
    assert DocumentPurpose.TAX_RETURN in auto


def test_mortgage_checklist_includes_disclosures():
    purposes = required_purposes(Product.MORTGAGE)
    assert DocumentPurpose.LOAN_ESTIMATE in purposes
    assert DocumentPurpose.CLOSING_DISCLOSURE in purposes
    assert DocumentPurpose.VEHICLE_TITLE not in purposes


def test_documents_without_an_age_limit_never_expire():
    old = datetime(2020, 1, 1, tzinfo=UTC)
    assert is_current(DocumentPurpose.PHOTO_ID, old, None, TODAY)


def test_recent_pay_stub_is_current():
    received = datetime.combine(TODAY - timedelta(days=5), datetime.min.time(), tzinfo=UTC)
    assert is_current(DocumentPurpose.PAY_STUB, received, TODAY - timedelta(days=7), TODAY)


def test_missing_document_blocks_review():
    docs = _verified(Product.AUTO)
    docs[0] = ChecklistItem(docs[0].purpose, DocumentStatus.REQUESTED, current=False)
    loan = _loan(Product.AUTO, LoanStatus.DOCUMENTS_PENDING, docs)
    with pytest.raises(WorkflowError) as err:
        check_transition(loan, LoanStatus.IN_REVIEW)
    assert err.value.blockers == [f"{docs[0].purpose.value} not received"]


def test_closing_disclosure_does_not_hold_up_review():
    docs = [
        d if d.purpose != DocumentPurpose.CLOSING_DISCLOSURE
        else ChecklistItem(d.purpose, DocumentStatus.REQUESTED, current=False)
        for d in _verified(Product.MORTGAGE)
    ]
    loan = _loan(Product.MORTGAGE, LoanStatus.IN_REVIEW, docs)
    check_transition(loan, LoanStatus.CONDITIONALLY_APPROVED)


def test_stale_verified_document_blocks_approval():
    docs = _verified(Product.AUTO)
    docs[1] = ChecklistItem(docs[1].purpose, DocumentStatus.VERIFIED, current=False)
    blockers = blockers_for(_loan(Product.AUTO, LoanStatus.IN_REVIEW, docs),
                            LoanStatus.CONDITIONALLY_APPROVED)
    assert blockers == [f"{docs[1].purpose.value} is out of date"]


def test_mortgage_needs_closing_date_before_clear_to_close():
    loan = _loan(Product.MORTGAGE, LoanStatus.CONDITIONALLY_APPROVED)
    assert blockers_for(loan, LoanStatus.CLEAR_TO_CLOSE) == ["closing date not scheduled"]


def test_mortgage_with_disclosure_a_week_early_can_clear_to_close():
    loan = _loan(
        Product.MORTGAGE, LoanStatus.CONDITIONALLY_APPROVED,
        closing_date=date(2026, 12, 18), disclosure_delivered_on=date(2026, 12, 11),
    )
    check_transition(loan, LoanStatus.CLEAR_TO_CLOSE)


def test_disclosure_delivered_the_day_before_closing_blocks():
    loan = _loan(
        Product.MORTGAGE, LoanStatus.CONDITIONALLY_APPROVED,
        closing_date=date(2026, 12, 17), disclosure_delivered_on=date(2026, 12, 16),
    )
    assert len(blockers_for(loan, LoanStatus.CLEAR_TO_CLOSE)) == 1


def test_auto_loan_clears_to_close_without_closing_date():
    check_transition(_loan(Product.AUTO, LoanStatus.CONDITIONALLY_APPROVED),
                     LoanStatus.CLEAR_TO_CLOSE)


def test_cannot_skip_stages():
    with pytest.raises(WorkflowError):
        check_transition(_loan(Product.AUTO, LoanStatus.DOCUMENTS_PENDING), LoanStatus.FUNDED)


def test_terminal_loans_do_not_move():
    with pytest.raises(WorkflowError):
        check_transition(_loan(Product.AUTO, LoanStatus.FUNDED), LoanStatus.WITHDRAWN)


def test_any_open_loan_can_be_declined():
    check_transition(_loan(Product.AUTO, LoanStatus.IN_REVIEW), LoanStatus.DECLINED)


def test_verified_document_cannot_be_rejected_later():
    with pytest.raises(WorkflowError):
        check_document_transition(DocumentStatus.VERIFIED, DocumentStatus.REJECTED)
