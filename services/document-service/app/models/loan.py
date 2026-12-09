"""Loan application models: the loan file, its documents and its history."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class LoanApplication(Base):
    __tablename__ = "loan_applications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loan_number: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    product: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="application",
                                        index=True)
    officer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)

    applicant_name: Mapped[str] = mapped_column(String(200), nullable=False)
    applicant_email: Mapped[str] = mapped_column(String(320), nullable=False)
    applicant_ssn: Mapped[str] = mapped_column(String(11), nullable=False)
    co_applicant_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    self_employed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    annual_income: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    credit_score: Mapped[int | None] = mapped_column(Integer, nullable=True)

    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    term_months: Mapped[int] = mapped_column(Integer, nullable=False)
    interest_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 3), nullable=True)

    vehicle_vin: Mapped[str | None] = mapped_column(String(17), nullable=True)
    vehicle_description: Mapped[str | None] = mapped_column(String(120), nullable=True)
    has_trade_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dealer_name: Mapped[str | None] = mapped_column(String(200), nullable=True)

    property_address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    property_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    closing_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    disclosure_delivered_on: Mapped[date | None] = mapped_column(Date, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=_utcnow, onupdate=_utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    documents: Mapped[list["LoanDocument"]] = relationship(
        back_populates="loan", cascade="all, delete-orphan", lazy="noload"
    )
    events: Mapped[list["LoanEvent"]] = relationship(
        back_populates="loan", cascade="all, delete-orphan", lazy="noload",
        order_by="LoanEvent.created_at",
    )


class LoanDocument(Base):
    """One slot on a loan's checklist, and the file a borrower sent for it."""

    __tablename__ = "loan_documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("loan_applications.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="requested")
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    document_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=_utcnow)

    loan: Mapped["LoanApplication"] = relationship(back_populates="documents")


class LoanEvent(Base):
    """Audit trail of every stage change and document decision on a loan."""

    __tablename__ = "loan_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("loan_applications.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    purpose: Mapped[str | None] = mapped_column(String(40), nullable=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=_utcnow)

    loan: Mapped["LoanApplication"] = relationship(back_populates="events")
