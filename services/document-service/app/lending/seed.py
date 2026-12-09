"""Load a realistic auto and mortgage loan book into a demo tenant.

    python -m app.lending.seed --loans 1400 [--reset]

Deterministic for a given --seed, so two tenants seeded the same way match.
"""

import argparse
import asyncio
import random
import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select

from app.db.session import async_session
from app.lending.purposes import (
    CATALOG,
    CLOSING_PURPOSES,
    DocumentPurpose,
    Product,
    required_purposes,
)
from app.lending.workflow import DocumentStatus, LoanStatus
from app.models.document import Document
from app.models.loan import LoanApplication, LoanDocument, LoanEvent

FIRST = ["Dana", "Luis", "Priya", "Marcus", "Elena", "Jamal", "Hannah", "Wei", "Sofia",
         "Tyler", "Aaliyah", "Grant", "Mei", "Andre", "Kara", "Noah", "Fatima", "Owen",
         "Rosa", "Derek", "Imani", "Caleb", "Yusuf", "Brooke", "Hector", "Lena", "Malik",
         "Tessa", "Raj", "Claire"]
LAST = ["Whitfield", "Ortega", "Raman", "Bell", "Novak", "Harris", "Kim", "Zhang",
        "Alvarez", "Brooks", "Okafor", "Lindqvist", "Patel", "Dubois", "Murphy", "Reyes",
        "Nakamura", "Coleman", "Haddad", "Foster", "Sato", "Grant", "Castillo", "Weber"]
EMPLOYERS = ["Northwind Logistics", "Cedar Health", "Plano ISD", "Lone Star Energy",
             "Brightline Retail", "Summit Aerospace", "City of Frisco", "Redbird Software"]
VEHICLES = [("2024 Toyota RAV4 XLE", "2T3P1RFV"), ("2023 Honda Accord EX", "1HGCV1F3"),
            ("2024 Ford F-150 XLT", "1FTFW1E5"), ("2022 Tesla Model Y", "7SAYGDEE"),
            ("2024 Hyundai Tucson SEL", "5NMJB3DE"), ("2023 Chevrolet Silverado", "1GCUDDED"),
            ("2024 Subaru Outback", "4S4BTAFC"), ("2021 BMW X3 xDrive30i", "5UXTY5C0")]
DEALERS = ["Lakeside Honda", "Metro Toyota", "Prairie Ford", "Northgate Hyundai",
           "Ridgeway Chevrolet", "Summit Subaru", "Carvana (dealer direct)"]
STREETS = ["Willow Bend Dr", "Preston Rd", "Legacy Dr", "Cottonwood Ln", "Hillcrest Ave",
           "Coit Rd", "Maple Ridge Ct", "Stonebrook Pkwy", "Ash Hollow Way"]
CITIES = [("Plano", "75093"), ("Frisco", "75034"), ("McKinney", "75070"),
          ("Allen", "75013"), ("Richardson", "75080"), ("Denton", "76205")]
OFFICERS = [uuid.UUID(int=0x10A0 + i) for i in range(12)]
REJECTIONS = {
    DocumentPurpose.PAY_STUB: "pay period cut off at the bottom of the scan",
    DocumentPurpose.BANK_STATEMENT: "page 3 of 4 missing",
    DocumentPurpose.INSURANCE_BINDER: "lienholder not listed on binder",
    DocumentPurpose.PHOTO_ID: "ID expired",
    DocumentPurpose.APPRAISAL: "appraised value below contract, needs reconsideration",
}
DAYS = 120

# How far through the workflow a loan of a given age has usually got.
STAGE_ORDER = [LoanStatus.DOCUMENTS_PENDING, LoanStatus.IN_REVIEW,
               LoanStatus.CONDITIONALLY_APPROVED, LoanStatus.CLEAR_TO_CLOSE, LoanStatus.FUNDED]


def _at(day: date, rng: random.Random) -> datetime:
    return datetime.combine(day, time(rng.randint(8, 17), rng.randint(0, 59)), tzinfo=UTC)


def _final_status(rng: random.Random, product: Product, age: int) -> LoanStatus:
    if rng.random() < 0.07:
        return LoanStatus.DECLINED
    if rng.random() < 0.05:
        return LoanStatus.WITHDRAWN
    span = 18 if product == Product.AUTO else 40
    if age > span * 1.4:
        return LoanStatus.FUNDED if rng.random() < 0.96 else LoanStatus.CLEAR_TO_CLOSE
    progress = age / span * rng.uniform(0.5, 1.2)
    return STAGE_ORDER[min(len(STAGE_ORDER) - 1, int(progress * len(STAGE_ORDER)))]


def _loan(rng: random.Random, product: Product, created: datetime, n: int) -> LoanApplication:
    first, last = rng.choice(FIRST), rng.choice(LAST)
    income = Decimal(rng.randrange(38, 260) * 1000)
    common = dict(
        id=uuid.uuid4(),
        product=product.value,
        officer_id=rng.choice(OFFICERS),
        applicant_name=f"{first} {last}",
        applicant_email=f"{first}.{last}{n % 97}@example.com".lower(),
        applicant_ssn=f"9{rng.randint(0, 99):02d}-{rng.randint(10, 99)}-{rng.randint(1000, 9999)}",
        co_applicant_name=(f"{rng.choice(FIRST)} {last}" if rng.random() < 0.3 else None),
        self_employed=rng.random() < 0.14,
        annual_income=income,
        credit_score=int(min(845, max(540, rng.gauss(715, 55)))),
        created_at=created,
        updated_at=created,
    )
    if product == Product.AUTO:
        vehicle, wmi = rng.choice(VEHICLES)
        return LoanApplication(
            loan_number=f"AL-{240000 + n}",
            amount=Decimal(rng.randrange(14, 68) * 1000 + rng.randrange(0, 999)),
            term_months=rng.choice([36, 48, 60, 72, 84]),
            interest_rate=Decimal(str(round(rng.uniform(4.9, 13.9), 3))),
            vehicle_vin=(
                f"{wmi}{rng.randint(0, 9)}{rng.choice('NPRS')}A{rng.randint(100000, 999999)}"
            ),
            vehicle_description=vehicle,
            has_trade_in=rng.random() < 0.35,
            dealer_name=rng.choice(DEALERS),
            **common,
        )
    city, zip_code = rng.choice(CITIES)
    value = Decimal(rng.randrange(220, 980) * 1000)
    return LoanApplication(
        loan_number=f"ML-{510000 + n}",
        amount=(value * Decimal(rng.choice(["0.80", "0.85", "0.90", "0.95", "0.965"]))).quantize(
            Decimal("1")),
        term_months=rng.choice([180, 360, 360, 360]),
        interest_rate=Decimal(str(round(rng.uniform(5.6, 7.4), 3))),
        property_address=f"{rng.randint(100, 9999)} {rng.choice(STREETS)}, {city}, TX {zip_code}",
        property_value=value,
        **common,
    )


def _content(purpose: DocumentPurpose, loan: LoanApplication, doc_date: date,
             rng: random.Random) -> str:
    label = CATALOG[purpose].label
    lines = [f"{label} for {loan.applicant_name} ({loan.loan_number})"]
    if purpose == DocumentPurpose.PAY_STUB:
        gross = loan.annual_income / 26
        lines.append(f"Employer: {rng.choice(EMPLOYERS)}; pay period ending {doc_date}; "
                     f"gross ${gross:,.2f}")
    elif purpose == DocumentPurpose.BANK_STATEMENT:
        lines.append(f"Statement period ending {doc_date}; ending balance "
                     f"${rng.randrange(4000, 160000):,}")
    elif purpose == DocumentPurpose.APPRAISAL:
        lines.append(f"Effective date {doc_date}; appraised value ${loan.property_value:,}")
    elif purpose == DocumentPurpose.VEHICLE_TITLE:
        lines.append(f"VIN {loan.vehicle_vin}; {loan.vehicle_description}")
    else:
        lines.append(f"Dated {doc_date}")
    return "\n".join(lines)


def _documents(rng, loan, status, received_by: datetime, today: date):
    """Checklist rows, their files and their review events for one loan."""
    product = Product(loan.product)
    stage = STAGE_ORDER.index(status) if status in STAGE_ORDER else rng.randint(0, 2)
    docs, files, events = [], [], []
    for purpose in required_purposes(product, self_employed=loan.self_employed,
                                     has_trade_in=loan.has_trade_in):
        slot = LoanDocument(id=uuid.uuid4(), loan_id=loan.id, purpose=purpose.value,
                            created_at=loan.created_at)
        docs.append(slot)
        closing_doc = purpose in CLOSING_PURPOSES
        if stage == 0 and rng.random() < 0.45:
            continue
        if closing_doc and stage < 3:
            continue
        received = min(received_by, loan.created_at + timedelta(
            days=rng.uniform(0.2, 9), hours=rng.uniform(0, 6)))
        received = max(received, loan.created_at + timedelta(minutes=20))
        rule = CATALOG[purpose]
        doc_date = received.date() - timedelta(days=rng.randint(1, 12))
        if rule.max_age_days and rng.random() < 0.06:
            # The borrower sent the one they had on hand, not the latest.
            doc_date = received.date() - timedelta(
                days=rule.max_age_days + rng.randint(9, 50))
        file = Document(id=uuid.uuid4(), title=f"{loan.loan_number} {rule.label}",
                        content=_content(purpose, loan, doc_date, rng),
                        content_type="text/plain", owner_id=loan.officer_id,
                        word_count=24, created_at=received, updated_at=received)
        files.append(file)
        slot.status = DocumentStatus.RECEIVED.value
        slot.document_id = file.id
        slot.filename = f"{purpose.value}_{loan.loan_number.lower()}.pdf"
        slot.document_date = doc_date
        slot.received_at = received
        events.append(LoanEvent(loan_id=loan.id, kind="document", to_status="received",
                                purpose=purpose.value, note=slot.filename, created_at=received))
        reviewed = received + timedelta(hours=rng.uniform(2, 70))
        if stage >= 1 and (stage >= 2 or rng.random() < 0.6) and reviewed.date() <= today:
            if stage == 1 and purpose in REJECTIONS and rng.random() < 0.12:
                decision, note = DocumentStatus.REJECTED, REJECTIONS[purpose]
            else:
                decision, note = DocumentStatus.VERIFIED, None
            slot.status = decision.value
            slot.reviewed_by = loan.officer_id
            slot.reviewed_at = reviewed
            slot.note = note
            events.append(LoanEvent(loan_id=loan.id, kind="document", from_status="received",
                                    to_status=decision.value, purpose=purpose.value,
                                    actor_id=loan.officer_id, note=note, created_at=reviewed))
    return docs, files, events


def _closing(rng, loan, created: date, today: date, status: LoanStatus) -> None:
    if loan.product != Product.MORTGAGE.value or status not in (
        LoanStatus.CONDITIONALLY_APPROVED, LoanStatus.CLEAR_TO_CLOSE, LoanStatus.FUNDED
    ):
        return
    closing = created + timedelta(days=rng.randint(30, 50))
    if status == LoanStatus.FUNDED:
        closing = min(closing, today - timedelta(days=rng.randint(1, 10)))
    while closing.weekday() >= 5:
        closing += timedelta(days=1)
    if rng.random() < 0.08 and closing.weekday() in (0, 1):
        # Disclosure went out on the Friday or Saturday before a Monday or Tuesday close.
        delivered = closing - timedelta(days=3)
    else:
        delivered = closing - timedelta(days=rng.randint(5, 9))
    loan.closing_date = closing
    loan.disclosure_delivered_on = delivered


def _stage_events(rng, loan, status, today: date) -> list[LoanEvent]:
    events = [LoanEvent(loan_id=loan.id, kind="stage", to_status="documents_pending",
                        actor_id=loan.officer_id, note="application received",
                        created_at=loan.created_at)]
    path = STAGE_ORDER[: STAGE_ORDER.index(status) + 1] if status in STAGE_ORDER else (
        STAGE_ORDER[: rng.randint(1, 3)] + [status])
    at = loan.created_at
    end = datetime.combine(today, time(18), tzinfo=UTC)
    for before, after in zip(path, path[1:], strict=False):
        at = min(end, at + timedelta(days=rng.uniform(1, 9 if loan.product == "auto" else 14)))
        if after == LoanStatus.FUNDED and loan.closing_date:
            at = max(at, datetime.combine(loan.closing_date, time(15), tzinfo=UTC))
        events.append(LoanEvent(loan_id=loan.id, kind="stage", from_status=before.value,
                                to_status=after.value, actor_id=loan.officer_id,
                                created_at=at))
    loan.updated_at = at
    if status in (LoanStatus.FUNDED, LoanStatus.DECLINED, LoanStatus.WITHDRAWN):
        loan.decided_at = at
    return events


async def seed(count: int, seed_value: int, reset: bool) -> None:
    rng = random.Random(seed_value)
    today = datetime.now(UTC).date()
    async with async_session() as db:
        existing = await db.scalar(select(func.count()).select_from(LoanApplication))
        if existing and not reset:
            print(f"loan book already has {existing} loans; pass --reset to reload")
            return
        if reset:
            doc_ids = select(LoanDocument.document_id).where(LoanDocument.document_id.is_not(None))
            await db.execute(delete(Document).where(Document.id.in_(doc_ids)))
            await db.execute(delete(LoanApplication))
            await db.commit()
        totals = {"loans": 0, "documents": 0, "events": 0}
        for n in range(count):
            product = Product.AUTO if rng.random() < 0.64 else Product.MORTGAGE
            age = int(DAYS * (rng.random() ** 1.6))
            created_day = today - timedelta(days=age)
            loan = _loan(rng, product, _at(created_day, rng), n)
            status = _final_status(rng, product, age)
            loan.status = status.value
            _closing(rng, loan, created_day, today, status)
            stage_events = _stage_events(rng, loan, status, today)
            docs, files, doc_events = _documents(rng, loan, status, loan.updated_at, today)
            db.add(loan)
            db.add_all(files)
            await db.flush()
            db.add_all(docs + stage_events + doc_events)
            totals["loans"] += 1
            totals["documents"] += len(files)
            totals["events"] += len(stage_events) + len(doc_events)
            if n % 100 == 99:
                await db.commit()
        await db.commit()
    print(f"seeded {totals['loans']} loans, {totals['documents']} documents, "
          f"{totals['events']} workflow events")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--loans", type=int, default=1400)
    parser.add_argument("--seed", type=int, default=20261209)
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    asyncio.run(seed(args.loans, args.seed, args.reset))


if __name__ == "__main__":
    main()
