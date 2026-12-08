"""Index the owner document listing and the recent-versions lookup.

Revision ID: 004
Revises: 003
Create Date: 2026-12-08 00:00:00.000000

Built with CREATE INDEX CONCURRENTLY so documents and document_versions keep
taking writes while the indexes build. A concurrent build that fails leaves an
INVALID index behind, which IF NOT EXISTS would then skip; such leftovers are
dropped and rebuilt. Downgrade only drops the two indexes.
"""

from collections.abc import Sequence

from sqlalchemy import text

from alembic import op

revision: str = "004"
down_revision: str | None = "003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEXES = {
    "ix_documents_owner_listing": (
        "documents (owner_id, is_deleted, is_template, updated_at)"
    ),
    "ix_document_versions_document_version": (
        "document_versions (document_id, version_number)"
    ),
}


def _is_postgres() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def upgrade() -> None:
    if not _is_postgres():
        for name, target in INDEXES.items():
            op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {target}")
        return
    with op.get_context().autocommit_block():
        bind = op.get_bind()
        for name, target in INDEXES.items():
            invalid = bind.execute(
                text(
                    "SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
                    "WHERE c.relname = :name AND NOT i.indisvalid"
                ),
                {"name": name},
            ).scalar()
            if invalid:
                op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
            op.execute(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON {target}")


def downgrade() -> None:
    if not _is_postgres():
        for name in INDEXES:
            op.execute(f"DROP INDEX IF EXISTS {name}")
        return
    with op.get_context().autocommit_block():
        for name in INDEXES:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
