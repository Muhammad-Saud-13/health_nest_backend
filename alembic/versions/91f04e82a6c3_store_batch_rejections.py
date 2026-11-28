"""store rejected packet details for idempotent batch retries

Revision ID: 91f04e82a6c3
Revises: 6c4a0f75b2d1
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "91f04e82a6c3"
down_revision: str | Sequence[str] | None = "6c4a0f75b2d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ingestion_batches",
        sa.Column(
            "rejected_items",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("ingestion_batches", "rejected_items")
