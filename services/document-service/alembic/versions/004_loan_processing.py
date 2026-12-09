"""Loan applications, their document checklist and stage history.

Revision ID: 004
Revises: 003
Create Date: 2026-12-09 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "004"
down_revision: str | None = "003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    ]


def upgrade() -> None:
    op.create_table(
        "loan_applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("loan_number", sa.String(20), nullable=False, unique=True),
        sa.Column("product", sa.String(20), nullable=False, index=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="application",
                  index=True),
        sa.Column("officer_id", postgresql.UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("applicant_name", sa.String(200), nullable=False),
        sa.Column("applicant_email", sa.String(320), nullable=False),
        sa.Column("applicant_ssn", sa.String(11), nullable=False),
        sa.Column("co_applicant_name", sa.String(200), nullable=True),
        sa.Column("self_employed", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("annual_income", sa.Numeric(12, 2), nullable=False),
        sa.Column("credit_score", sa.Integer(), nullable=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("term_months", sa.Integer(), nullable=False),
        sa.Column("interest_rate", sa.Numeric(5, 3), nullable=True),
        sa.Column("vehicle_vin", sa.String(17), nullable=True),
        sa.Column("vehicle_description", sa.String(120), nullable=True),
        sa.Column("has_trade_in", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("dealer_name", sa.String(200), nullable=True),
        sa.Column("property_address", sa.String(300), nullable=True),
        sa.Column("property_value", sa.Numeric(12, 2), nullable=True),
        sa.Column("closing_date", sa.Date(), nullable=True),
        sa.Column("disclosure_delivered_on", sa.Date(), nullable=True),
        *_timestamps(),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "loan_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("loan_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("loan_applications.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("purpose", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="requested"),
        sa.Column("document_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("filename", sa.String(255), nullable=True),
        sa.Column("document_date", sa.Date(), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        *_timestamps(),
    )
    op.create_table(
        "loan_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("loan_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("loan_applications.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("from_status", sa.String(32), nullable=True),
        sa.Column("to_status", sa.String(32), nullable=False),
        sa.Column("purpose", sa.String(40), nullable=True),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        *_timestamps(),
    )


def downgrade() -> None:
    op.drop_table("loan_events")
    op.drop_table("loan_documents")
    op.drop_table("loan_applications")
