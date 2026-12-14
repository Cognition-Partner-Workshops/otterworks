"""Loan processing API: auto and mortgage loan files and their documents."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.documents import _extract_user_id
from app.db.session import get_db
from app.lending.purposes import CATALOG, Product
from app.lending.workflow import LoanStatus, WorkflowError
from app.schemas.loan import (
    DocumentReview,
    DocumentUpload,
    LoanCreate,
    LoanDetailResponse,
    LoanDocumentResponse,
    LoanEventResponse,
    LoanListResponse,
    LoanResponse,
    PipelineResponse,
    PurposeResponse,
    ScheduleClosing,
    TransitionRequest,
)
from app.services.loan_service import LoanNotFoundError, LoanService

router = APIRouter()


def _conflict(exc: WorkflowError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={"message": str(exc), "blockers": exc.blockers},
    )


def _not_found(exc: LoanNotFoundError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"not found: {exc}")


@router.get("/purposes", response_model=list[PurposeResponse])
async def list_purposes():
    return [
        PurposeResponse(
            purpose=rule.purpose,
            label=rule.label,
            products=sorted(rule.products),
            max_age_days=rule.max_age_days,
            self_employed_only=rule.self_employed_only,
            trade_in_only=rule.trade_in_only,
        )
        for rule in CATALOG.values()
    ]


@router.get("/pipeline", response_model=PipelineResponse)
async def pipeline(db: AsyncSession = Depends(get_db)):
    return await LoanService(db).pipeline()


@router.post("/", response_model=LoanResponse, status_code=status.HTTP_201_CREATED)
async def create_loan(body: LoanCreate, request: Request, db: AsyncSession = Depends(get_db)):
    officer_id = _extract_user_id(request)
    if officer_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Missing or invalid authentication")
    return await LoanService(db).create_loan(body, officer_id)


@router.get("/", response_model=LoanListResponse)
async def list_loans(
    product: Product | None = None,
    loan_status: LoanStatus | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    items, total = await LoanService(db).list_loans(product, loan_status, limit, offset)
    return {"items": items, "total": total}


@router.get("/{loan_id}", response_model=LoanDetailResponse)
async def get_loan(loan_id: UUID, db: AsyncSession = Depends(get_db)):
    try:
        return await LoanService(db).detail(loan_id)
    except LoanNotFoundError as exc:
        raise _not_found(exc) from exc


@router.get("/{loan_id}/events", response_model=list[LoanEventResponse])
async def loan_events(loan_id: UUID, db: AsyncSession = Depends(get_db)):
    try:
        return await LoanService(db).events(loan_id)
    except LoanNotFoundError as exc:
        raise _not_found(exc) from exc


@router.post("/{loan_id}/documents", response_model=LoanDocumentResponse,
             status_code=status.HTTP_201_CREATED)
async def add_document(
    loan_id: UUID, body: DocumentUpload, request: Request, db: AsyncSession = Depends(get_db)
):
    try:
        return await LoanService(db).add_document(loan_id, body, _extract_user_id(request))
    except LoanNotFoundError as exc:
        raise _not_found(exc) from exc
    except WorkflowError as exc:
        raise _conflict(exc) from exc


@router.post("/{loan_id}/documents/{document_id}/review", response_model=LoanDocumentResponse)
async def review_document(
    loan_id: UUID,
    document_id: UUID,
    body: DocumentReview,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    try:
        return await LoanService(db).review_document(
            loan_id, document_id, body, _extract_user_id(request)
        )
    except LoanNotFoundError as exc:
        raise _not_found(exc) from exc
    except WorkflowError as exc:
        raise _conflict(exc) from exc


@router.put("/{loan_id}/closing", response_model=LoanResponse)
async def schedule_closing(
    loan_id: UUID, body: ScheduleClosing, request: Request, db: AsyncSession = Depends(get_db)
):
    try:
        return await LoanService(db).schedule_closing(loan_id, body, _extract_user_id(request))
    except LoanNotFoundError as exc:
        raise _not_found(exc) from exc
    except WorkflowError as exc:
        raise _conflict(exc) from exc


@router.post("/{loan_id}/transition", response_model=LoanResponse)
async def transition(
    loan_id: UUID, body: TransitionRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    try:
        return await LoanService(db).transition(
            loan_id, body.to_status, body.note, _extract_user_id(request)
        )
    except LoanNotFoundError as exc:
        raise _not_found(exc) from exc
    except WorkflowError as exc:
        raise _conflict(exc) from exc
