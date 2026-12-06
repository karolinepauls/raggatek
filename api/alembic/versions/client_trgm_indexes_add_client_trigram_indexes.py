"""Add client trigram indexes

Revision ID: client_trgm_indexes
Revises: add_document_summary
Create Date: 2026-12-07 02:03:37.845261
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "client_trgm_indexes"
down_revision: str | Sequence[str] | None = "add_document_summary"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm;")
    op.create_index(
        "ix_client_email_trgm",
        "client",
        ["email"],
        postgresql_using="gin",
        postgresql_ops={"email": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_client_name_trgm",
        "client",
        ["first_name", "last_name"],
        postgresql_using="gin",
        postgresql_ops={"first_name": "gin_trgm_ops", "last_name": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_client_description_trgm",
        "client",
        ["description"],
        postgresql_using="gin",
        postgresql_ops={"description": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_client_description_trgm", table_name="client")
    op.drop_index("ix_client_name_trgm", table_name="client")
    op.drop_index("ix_client_email_trgm", table_name="client")
