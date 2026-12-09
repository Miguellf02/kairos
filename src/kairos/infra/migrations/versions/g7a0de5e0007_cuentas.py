"""cuentas: usuario y contraseña, invitaciones y preferencias del plan por persona

La cuenta que ya existía (id 1) pasa a ser `admin`, administradora, con el programa a medida
(`maraton2027`). Su contraseña se guarda con hash en el primer arranque, a partir de la del .env.

Revision ID: g7a0de5e0007
Revises: f6f0de5e0006
Create Date: 2026-12-09 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "g7a0de5e0007"
down_revision: str | None = "f6f0de5e0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = sqlmodel.sql.sqltypes.AutoString


def upgrade() -> None:
    with op.batch_alter_table("user") as batch:
        batch.add_column(sa.Column("username", S(), nullable=True))
        batch.add_column(sa.Column("password_hash", S(), nullable=False, server_default=""))
        batch.add_column(sa.Column("is_admin", sa.Boolean(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("email", S(), nullable=False, server_default=""))
        batch.add_column(sa.Column("last_login_at", sqlmodel.sql.sqltypes.UTCDateTime()))
        batch.create_index("ix_user_username", ["username"], unique=True)
    op.execute("UPDATE user SET username = 'admin', is_admin = 1 WHERE id = 1")

    op.create_table(
        "invite",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("token_hash", S(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
        sa.Column("expires_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
        sa.Column("used_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=True),
        sa.Column("used_by", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["created_by"], ["user.id"]),
        sa.ForeignKeyConstraint(["used_by"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_invite_token_hash", "invite", ["token_hash"], unique=True)

    with op.batch_alter_table("profile") as batch:
        batch.add_column(sa.Column("program", S(), nullable=False, server_default="general"))
        batch.add_column(sa.Column("goal_type", S(), nullable=False, server_default="fitness"))
        batch.add_column(
            sa.Column("days_per_week", sa.Integer(), nullable=False, server_default="3")
        )
        batch.add_column(
            sa.Column("activities", sa.JSON(), nullable=False, server_default='["run", "strength"]')
        )
        batch.add_column(sa.Column("level", S(), nullable=False, server_default="new"))
        batch.add_column(sa.Column("train_time", S(), nullable=False, server_default="18:30"))
        batch.add_column(sa.Column("race_name", S(), nullable=False, server_default=""))
        batch.add_column(sa.Column("race_date", sa.Date(), nullable=True))
        batch.add_column(sa.Column("race_km", sa.Float(), nullable=True))
        batch.add_column(sa.Column("plan_start", sa.Date(), nullable=True))
    # El perfil que ya existía es el del plan a medida (maratón de primavera 2027).
    op.execute(
        "UPDATE profile SET program = 'maraton2027', goal_type = 'race', level = 'regular', "
        "race_name = 'Maratón de primavera', race_date = '2027-04-25', race_km = 42.195 "
        "WHERE user_id = 1"
    )


def downgrade() -> None:
    with op.batch_alter_table("profile") as batch:
        for c in (
            "plan_start",
            "race_km",
            "race_date",
            "race_name",
            "train_time",
            "level",
            "activities",
            "days_per_week",
            "goal_type",
            "program",
        ):
            batch.drop_column(c)
    op.drop_index("ix_invite_token_hash", table_name="invite")
    op.drop_table("invite")
    with op.batch_alter_table("user") as batch:
        batch.drop_index("ix_user_username")
        for c in ("last_login_at", "email", "is_admin", "password_hash", "username"):
            batch.drop_column(c)
