"""Request and response shapes for the loan processing API."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.lending.purposes import DocumentPurpose, Product
from app.lending.workflow import DocumentStatus, LoanStatus


class LoanCreate(BaseModel):
    product: Product
    applicant_name: str = Field(..., min_length=1, max_length=200)
    applicant_email: str = Field(..., min_length=3, max_length=320)
    applicant_ssn: str = Field(..., pattern=r"^\d{3}-\d{2}-\d{4}$")
    co_applicant_name: str | None = None
    self_employed: bool = False
    annual_income: Decimal = Field(..., gt=0)
    credit_score: int | None = Field(None, ge=300, le=850)
    amount: Decimal = Field(..., gt=0)
    term_months: int = Field(..., gt=0, le=480)
    interest_rate: Decimal | None = None
    vehicle_vin: str | None = Field(None, min_length=17, max_length=17)
    vehicle_description: str | None = None
    has_trade_in: bool = False
    dealer_name: str | None = None
    property_address: str | None = None
    property_value: Decimal | None = None

    @model_validator(mode="after")
    def collateral_matches_product(self) -> "LoanCreate":
        if self.product == Product.AUTO and not self.vehicle_vin:
            raise ValueError("auto loans need a vehicle_vin")
        if self.product == Product.MORTGAGE and not self.property_address:
            raise ValueError("mortgages need a property_address")
        return self


class LoanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    loan_number: str
    product: Product
    status: LoanStatus
    officer_id: UUID
    applicant_name: str
    applicant_email: str
    applicant_ssn: str
    co_applicant_name: str | None
    self_employed: bool
    annual_income: Decimal
    credit_score: int | None
    amount: Decimal
    term_months: int
    interest_rate: Decimal | None
    vehicle_vin: str | None
    vehicle_description: str | None
    has_trade_in: bool
    dealer_name: str | None
    property_address: str | None
    property_value: Decimal | None
    closing_date: date | None
    disclosure_delivered_on: date | None
    created_at: datetime
    updated_at: datetime
    decided_at: datetime | None


class LoanDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    purpose: DocumentPurpose
    status: DocumentStatus
    document_id: UUID | None
    filename: str | None
    document_date: date | None
    received_at: datetime | None
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    note: str | None


class ChecklistItemResponse(BaseModel):
    purpose: DocumentPurpose
    label: str
    status: DocumentStatus
    current: bool
    satisfied: bool


class LoanDetailResponse(LoanResponse):
    documents: list[LoanDocumentResponse]
    checklist: list[ChecklistItemResponse]
    next_stages: list[LoanStatus]
    blockers: dict[str, list[str]]


class LoanListResponse(BaseModel):
    items: list[LoanResponse]
    total: int


class DocumentUpload(BaseModel):
    purpose: DocumentPurpose
    filename: str = Field(..., min_length=1, max_length=255)
    document_date: date | None = None
    content: str = ""


class DocumentReview(BaseModel):
    decision: DocumentStatus
    note: str | None = None


class ScheduleClosing(BaseModel):
    closing_date: date
    disclosure_delivered_on: date | None = None


class TransitionRequest(BaseModel):
    to_status: LoanStatus
    note: str | None = None


class LoanEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: str
    from_status: str | None
    to_status: str
    purpose: str | None
    actor_id: UUID | None
    note: str | None
    created_at: datetime


class PurposeResponse(BaseModel):
    purpose: DocumentPurpose
    label: str
    products: list[Product]
    max_age_days: int | None
    self_employed_only: bool
    trade_in_only: bool


class PipelineStage(BaseModel):
    product: Product
    status: LoanStatus
    count: int
    blocked: int
    amount: Decimal


class PipelineResponse(BaseModel):
    stages: list[PipelineStage]
    open_loans: int
    blocked_loans: int
