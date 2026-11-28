"""persist sensor-window completeness and processing state

Revision ID: b718a9f3c4d2
Revises: 91f04e82a6c3
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b718a9f3c4d2"
down_revision: str | Sequence[str] | None = "91f04e82a6c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "processing_windows",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "session_id",
            sa.BigInteger(),
            sa.ForeignKey("shift_sessions.id"),
            nullable=False,
        ),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("ppg_sample_count", sa.Integer(), nullable=False),
        sa.Column("accelerometer_sample_count", sa.Integer(), nullable=False),
        sa.Column("temperature_sample_count", sa.Integer(), nullable=False),
        sa.Column("is_calibrating", sa.Boolean(), nullable=False),
        sa.Column("failure_code", sa.String(), nullable=True),
        sa.CheckConstraint(
            "window_end > window_start",
            name="ck_processing_windows_order",
        ),
        sa.CheckConstraint(
            "status IN ('INSUFFICIENT_DATA', 'READY', 'FAILED', 'PROCESSED')",
            name="ck_processing_windows_status",
        ),
        sa.CheckConstraint(
            "ppg_sample_count >= 0",
            name="ck_processing_windows_ppg_count",
        ),
        sa.CheckConstraint(
            "accelerometer_sample_count >= 0",
            name="ck_processing_windows_accelerometer_count",
        ),
        sa.CheckConstraint(
            "temperature_sample_count >= 0",
            name="ck_processing_windows_temperature_count",
        ),
    )
    op.create_index(
        "unique_processing_window",
        "processing_windows",
        ["session_id", "window_start"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("unique_processing_window", table_name="processing_windows")
    op.drop_table("processing_windows")
