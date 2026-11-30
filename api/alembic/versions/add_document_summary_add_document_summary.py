"""Add document summary

Revision ID: add_document_summary
Revises: client_document
Create Date: 2026-11-30 21:14:02.893054
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "add_document_summary"
down_revision: str | Sequence[str] | None = "client_document"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("document", sa.Column("summary", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("document", "summary")
