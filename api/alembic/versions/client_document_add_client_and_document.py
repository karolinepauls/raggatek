"""Add client and document

Revision ID: client_document
Revises:
Create Date: 2026-11-30 21:05:36.901759
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "client_document"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "client",
        sa.Column("priv_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("pub_id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("first_name", sa.String(), nullable=False),
        sa.Column("last_name", sa.String(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("social_links", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("priv_id"),
    )
    op.create_index(op.f("ix_client_email"), "client", ["email"], unique=True)
    op.create_index(op.f("ix_client_pub_id"), "client", ["pub_id"], unique=True)
    op.create_table(
        "document",
        sa.Column("priv_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("pub_id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("client_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("content", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("embedding_failure_count", sa.Integer(), nullable=False),
        sa.Column("summary_failure_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["client_id"], ["client.priv_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("priv_id"),
    )
    op.create_index(op.f("ix_document_client_id"), "document", ["client_id"], unique=False)
    op.create_index(op.f("ix_document_pub_id"), "document", ["pub_id"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_document_pub_id"), table_name="document")
    op.drop_index(op.f("ix_document_client_id"), table_name="document")
    op.drop_table("document")
    op.drop_index(op.f("ix_client_pub_id"), table_name="client")
    op.drop_index(op.f("ix_client_email"), table_name="client")
    op.drop_table("client")
