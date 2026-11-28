"""enforce one shift session per roster assignment

Revision ID: 6c4a0f75b2d1
Revises: 2fcd72e1f7a7
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "6c4a0f75b2d1"
down_revision: str | Sequence[str] | None = "2fcd72e1f7a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "one_session_per_assignment",
        "shift_sessions",
        ["assignment_id"],
        unique=True,
        postgresql_where=sa.text("assignment_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("one_session_per_assignment", table_name="shift_sessions")
