"""plan por reglas: intensidad de sesión, marca de referencia y registro de cambios

Revision ID: c3e0de5e0003
Revises: b2d0de5e0002
Create Date: 2026-12-03 21:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "c3e0de5e0003"
down_revision: str | None = "b2d0de5e0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("plannedsession") as batch:
        batch.add_column(sa.Column("intensity", sqlmodel.sql.sqltypes.AutoString(), nullable=True))
    with op.batch_alter_table("profile") as batch:
        batch.add_column(sa.Column("ref_race_km", sa.Float(), nullable=True))
        batch.add_column(sa.Column("ref_race_time_s", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("ref_race_date", sa.Date(), nullable=True))
    op.create_table(
        "planchange",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("title", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("from_day", sa.Date(), nullable=False),
        sa.Column("to_day", sa.Date(), nullable=True),
        sa.Column("to_time", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.Column("reason", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], name="fk_planchange_user_id_user"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_planchange_day", "planchange", ["day"])
    op.create_index("ix_planchange_user_id", "planchange", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_planchange_user_id", table_name="planchange")
    op.drop_index("ix_planchange_day", table_name="planchange")
    op.drop_table("planchange")
    with op.batch_alter_table("profile") as batch:
        batch.drop_column("ref_race_date")
        batch.drop_column("ref_race_time_s")
        batch.drop_column("ref_race_km")
    with op.batch_alter_table("plannedsession") as batch:
        batch.drop_column("intensity")
