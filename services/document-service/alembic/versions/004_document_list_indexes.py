"""Add composite indexes for document listing and batched recent versions lookup.

Revision ID: 004
Revises: 003
Create Date: 2026-12-15 00:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "004"
down_revision: str | None = "003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_documents_owner_active_updated",
        "documents",
        ["owner_id", "is_deleted", "is_template", "updated_at"],
        if_not_exists=True,
    )
    op.create_index(
        "ix_document_versions_doc_version",
        "document_versions",
        ["document_id", "version_number"],
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_document_versions_doc_version",
        table_name="document_versions",
        if_exists=True,
    )
    op.drop_index(
        "ix_documents_owner_active_updated",
        table_name="documents",
        if_exists=True,
    )
