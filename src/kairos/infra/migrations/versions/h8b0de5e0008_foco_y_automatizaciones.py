"""foco (plan diario por bloques hacia una fecha) y automatizaciones de email por cuenta

Revision ID: h8b0de5e0008
Revises: g7a0de5e0007
Create Date: 2026-12-09 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "h8b0de5e0008"
down_revision: str | None = "g7a0de5e0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = sqlmodel.sql.sqltypes.AutoString


def upgrade() -> None:
    with op.batch_alter_table("user") as batch:
        batch.add_column(
            sa.Column("morning_email", sa.Boolean(), nullable=False, server_default="1")
        )
        batch.add_column(sa.Column("morning_time", S(), nullable=False, server_default="07:30"))
        batch.add_column(
            sa.Column("evening_email", sa.Boolean(), nullable=False, server_default="1")
        )
        batch.add_column(sa.Column("evening_time", S(), nullable=False, server_default="21:30"))

    op.create_table(
        "focus",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("title", S(), nullable=False),
        sa.Column("target_label", S(), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=False),
        sa.Column("start", sa.Date(), nullable=False),
        sa.Column("end", sa.Date(), nullable=False),
        sa.Column("weekday_cap_min", sa.Integer(), nullable=False),
        sa.Column("weekend_cap_min", sa.Integer(), nullable=False),
        sa.Column("days", sa.JSON(), nullable=False),
        sa.Column("areas", sa.JSON(), nullable=False),
        sa.Column("rules", sa.Text(), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("created_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_focus_user_id", "focus", ["user_id"])

    op.create_table(
        "focusblock",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("focus_id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("title", S(), nullable=False),
        sa.Column("deliverable", sa.Text(), nullable=False),
        sa.Column("area", S(), nullable=False),
        sa.Column("protected", sa.Boolean(), nullable=False),
        sa.Column("status", S(), nullable=False),
        sa.Column("moved_from", sa.Date(), nullable=True),
        sa.Column("note", S(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["focus_id"], ["focus.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_focusblock_user_id", "focusblock", ["user_id"])
    op.create_index("ix_focusblock_focus_id", "focusblock", ["focus_id"])
    op.create_index("ix_focusblock_day", "focusblock", ["day"])


def downgrade() -> None:
    op.drop_table("focusblock")
    op.drop_table("focus")
    with op.batch_alter_table("user") as batch:
        for col in ("evening_time", "evening_email", "morning_time", "morning_email"):
            batch.drop_column(col)
