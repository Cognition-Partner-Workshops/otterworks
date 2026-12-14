"""Loan file operations: intake, document collection, review and stage moves."""

import secrets
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.lending.purposes import CATALOG, DocumentPurpose, Product, required_purposes
from app.lending.workflow import (
    TERMINAL,
    TRANSITIONS,
    ChecklistItem,
    DocumentStatus,
    LoanFile,
    LoanStatus,
    WorkflowError,
    blockers_for,
    build_checklist,
    check_document_transition,
    check_transition,
)
from app.models.document import Document
from app.models.loan import LoanApplication, LoanDocument, LoanEvent
from app.schemas.loan import DocumentReview, DocumentUpload, LoanCreate, ScheduleClosing

logger = structlog.get_logger()

_PREFIX = {Product.AUTO: "AL", Product.MORTGAGE: "ML"}


class LoanNotFoundError(LookupError):
    pass


def _today() -> date:
    return datetime.now(UTC).date()


class LoanService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_loan(self, body: LoanCreate, officer_id: UUID) -> LoanApplication:
        loan = LoanApplication(
            loan_number=f"{_PREFIX[body.product]}-{secrets.randbelow(900000) + 100000}",
            status=LoanStatus.DOCUMENTS_PENDING.value,
            officer_id=officer_id,
            **body.model_dump(exclude={"product"}),
            product=body.product.value,
        )
        self.db.add(loan)
        await self.db.flush()
        for purpose in required_purposes(
            body.product, self_employed=body.self_employed, has_trade_in=body.has_trade_in
        ):
            self.db.add(LoanDocument(loan_id=loan.id, purpose=purpose.value))
        self.db.add(LoanEvent(loan_id=loan.id, kind="stage", from_status=None,
                              to_status=LoanStatus.DOCUMENTS_PENDING.value,
                              actor_id=officer_id, note="application received"))
        await self.db.commit()
        await self.db.refresh(loan)
        logger.info("loan_created", loan_number=loan.loan_number, product=loan.product)
        return loan

    async def list_loans(
        self, product: Product | None, status: LoanStatus | None, limit: int, offset: int
    ) -> tuple[list[LoanApplication], int]:
        query = select(LoanApplication)
        if product:
            query = query.where(LoanApplication.product == product.value)
        if status:
            query = query.where(LoanApplication.status == status.value)
        total = await self.db.scalar(select(func.count()).select_from(query.subquery()))
        rows = await self.db.scalars(
            query.order_by(LoanApplication.created_at.desc()).limit(limit).offset(offset)
        )
        return list(rows), total or 0

    async def get_loan(self, loan_id: UUID) -> LoanApplication:
        loan = await self.db.get(LoanApplication, loan_id)
        if loan is None:
            raise LoanNotFoundError(str(loan_id))
        return loan

    async def documents(self, loan_id: UUID) -> list[LoanDocument]:
        rows = await self.db.scalars(
            select(LoanDocument)
            .where(LoanDocument.loan_id == loan_id)
            .order_by(LoanDocument.created_at)
        )
        return list(rows)

    async def events(self, loan_id: UUID) -> list[LoanEvent]:
        await self.get_loan(loan_id)
        rows = await self.db.scalars(
            select(LoanEvent).where(LoanEvent.loan_id == loan_id).order_by(LoanEvent.created_at)
        )
        return list(rows)

    def checklist(self, loan: LoanApplication, docs: list[LoanDocument]) -> list[ChecklistItem]:
        return build_checklist(
            Product(loan.product),
            loan.self_employed,
            loan.has_trade_in,
            [(d.purpose, d.status, d.received_at, d.document_date) for d in docs],
            _today(),
        )

    def loan_file(self, loan: LoanApplication, docs: list[LoanDocument]) -> LoanFile:
        return LoanFile(
            product=Product(loan.product),
            status=LoanStatus(loan.status),
            self_employed=loan.self_employed,
            has_trade_in=loan.has_trade_in,
            closing_date=loan.closing_date,
            disclosure_delivered_on=loan.disclosure_delivered_on,
            documents=self.checklist(loan, docs),
        )

    async def detail(self, loan_id: UUID) -> dict:
        loan = await self.get_loan(loan_id)
        docs = await self.documents(loan_id)
        loan_file = self.loan_file(loan, docs)
        next_stages = sorted(TRANSITIONS.get(loan_file.status, frozenset()))
        return {
            **{c.key: getattr(loan, c.key) for c in LoanApplication.__table__.columns},
            "documents": docs,
            "checklist": [
                {
                    "purpose": item.purpose,
                    "label": CATALOG[item.purpose].label,
                    "status": item.status,
                    "current": item.current,
                    "satisfied": item.satisfied,
                }
                for item in loan_file.documents
            ],
            "next_stages": next_stages,
            "blockers": {s.value: blockers_for(loan_file, s) for s in next_stages},
        }

    async def _slot(self, loan_id: UUID, purpose: DocumentPurpose) -> LoanDocument | None:
        return await self.db.scalar(
            select(LoanDocument)
            .where(LoanDocument.loan_id == loan_id, LoanDocument.purpose == purpose.value)
            .order_by(LoanDocument.created_at.desc())
            .limit(1)
        )

    async def add_document(
        self, loan_id: UUID, body: DocumentUpload, actor_id: UUID | None
    ) -> LoanDocument:
        loan = await self.get_loan(loan_id)
        if LoanStatus(loan.status) in TERMINAL:
            raise WorkflowError(f"loan is already {loan.status}")
        slot = await self._slot(loan_id, body.purpose)
        if slot is None:
            slot = LoanDocument(loan_id=loan_id, purpose=body.purpose.value)
            self.db.add(slot)
        else:
            check_document_transition(DocumentStatus(slot.status), DocumentStatus.RECEIVED)
        document = Document(
            title=f"{loan.loan_number} {CATALOG[body.purpose].label}",
            content=body.content,
            content_type="text/plain",
            owner_id=actor_id or loan.officer_id,
            word_count=len(body.content.split()),
        )
        self.db.add(document)
        await self.db.flush()
        slot.status = DocumentStatus.RECEIVED.value
        slot.document_id = document.id
        slot.filename = body.filename
        slot.document_date = body.document_date
        slot.received_at = datetime.now(UTC)
        slot.reviewed_by = None
        slot.reviewed_at = None
        slot.note = None
        self.db.add(LoanEvent(loan_id=loan_id, kind="document", to_status=slot.status,
                              purpose=slot.purpose, actor_id=actor_id, note=body.filename))
        await self.db.commit()
        await self.db.refresh(slot)
        return slot

    async def review_document(
        self, loan_id: UUID, document_id: UUID, body: DocumentReview, actor_id: UUID | None
    ) -> LoanDocument:
        slot = await self.db.get(LoanDocument, document_id)
        if slot is None or slot.loan_id != loan_id:
            raise LoanNotFoundError(str(document_id))
        if body.decision in (DocumentStatus.REJECTED, DocumentStatus.WAIVED) and not body.note:
            raise WorkflowError(f"a note is required to mark a document {body.decision.value}")
        before = slot.status
        check_document_transition(DocumentStatus(before), body.decision)
        slot.status = body.decision.value
        slot.reviewed_by = actor_id
        slot.reviewed_at = datetime.now(UTC)
        slot.note = body.note
        self.db.add(LoanEvent(loan_id=loan_id, kind="document", from_status=before,
                              to_status=slot.status, purpose=slot.purpose, actor_id=actor_id,
                              note=body.note))
        await self.db.commit()
        await self.db.refresh(slot)
        return slot

    async def schedule_closing(
        self, loan_id: UUID, body: ScheduleClosing, actor_id: UUID | None
    ) -> LoanApplication:
        loan = await self.get_loan(loan_id)
        if LoanStatus(loan.status) in TERMINAL:
            raise WorkflowError(f"loan is already {loan.status}")
        loan.closing_date = body.closing_date
        if body.disclosure_delivered_on is not None:
            loan.disclosure_delivered_on = body.disclosure_delivered_on
        self.db.add(LoanEvent(loan_id=loan_id, kind="closing", to_status=loan.status,
                              actor_id=actor_id, note=f"closing set for {body.closing_date}"))
        await self.db.commit()
        await self.db.refresh(loan)
        return loan

    async def transition(
        self, loan_id: UUID, target: LoanStatus, note: str | None, actor_id: UUID | None
    ) -> LoanApplication:
        loan = await self.get_loan(loan_id)
        docs = await self.documents(loan_id)
        check_transition(self.loan_file(loan, docs), target)
        before = loan.status
        loan.status = target.value
        if target in TERMINAL:
            loan.decided_at = datetime.now(UTC)
        self.db.add(LoanEvent(loan_id=loan_id, kind="stage", from_status=before,
                              to_status=target.value, actor_id=actor_id, note=note))
        await self.db.commit()
        await self.db.refresh(loan)
        logger.info("loan_stage_changed", loan_number=loan.loan_number,
                    from_status=before, to_status=target.value)
        return loan

    async def pipeline(self) -> dict:
        loans = await self.db.scalars(
            select(LoanApplication).where(
                LoanApplication.status.not_in([s.value for s in TERMINAL])
            )
        )
        stages: dict[tuple[str, str], dict] = {}
        blocked_loans = 0
        open_loans = 0
        for loan in loans:
            docs = await self.documents(loan.id)
            loan_file = self.loan_file(loan, docs)
            blocked = any(
                blockers_for(loan_file, s) for s in TRANSITIONS.get(loan_file.status, ())
            )
            key = (loan.product, loan.status)
            stage = stages.setdefault(
                key, {"product": loan.product, "status": loan.status, "count": 0,
                      "blocked": 0, "amount": Decimal("0")}
            )
            stage["count"] += 1
            stage["amount"] += loan.amount
            open_loans += 1
            if blocked:
                stage["blocked"] += 1
                blocked_loans += 1
        order = list(LoanStatus)
        return {
            "stages": sorted(
                stages.values(),
                key=lambda s: (s["product"], order.index(LoanStatus(s["status"]))),
            ),
            "open_loans": open_loans,
            "blocked_loans": blocked_loans,
        }
