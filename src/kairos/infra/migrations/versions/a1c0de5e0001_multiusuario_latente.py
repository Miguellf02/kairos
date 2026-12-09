"""multiusuario latente: tabla user y user_id en todas las tablas

Todas las filas existentes pasan a ser del usuario 1. Las unicidades por día pasan a ser por
(usuario, día). Downgrade probado: vuelve exactamente al esquema v1.

Revision ID: a1c0de5e0001
Revises: e8f6e1819513
Create Date: 2026-12-03 19:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1c0de5e0001"
down_revision: str | None = "e8f6e1819513"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = [
    "calendarevent",
    "profile",
    "goal",
    "checklistitem",
    "checkentry",
    "meal",
    "workout",
    "weightentry",
    "dayplan",
    "plannedsession",
    "dailyreview",
    "strategyreview",
    "agentrun",
    "emaillog",
]
PER_DAY = ["weightentry", "dayplan", "dailyreview"]  # tenían índice único en (day)
# Las restricciones sin nombre de SQLite se reflejan con este nombre para poder borrarlas.
NAMING = {"uq": "uq_%(table_name)s_%(column_0_name)s"}


def upgrade() -> None:
    user = op.create_table(
        "user",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
    )
    op.bulk_insert(user, [{"id": 1, "name": ""}])

    for table in TABLES:
        with op.batch_alter_table(table, naming_convention=NAMING) as batch:
            batch.add_column(sa.Column("user_id", sa.Integer(), nullable=False, server_default="1"))
            batch.create_index(f"ix_{table}_user_id", ["user_id"])
            batch.create_foreign_key(f"fk_{table}_user_id_user", "user", ["user_id"], ["id"])
            if table in PER_DAY:
                batch.drop_index(f"ix_{table}_day")
                batch.create_index(f"ix_{table}_day", ["day"])
                batch.create_unique_constraint(f"uq_{table}_user_day", ["user_id", "day"])
            if table == "checkentry":
                batch.drop_constraint("uq_checkentry_day", type_="unique")
                batch.create_unique_constraint(
                    "uq_checkentry_user_day_item", ["user_id", "day", "item_id"]
                )


def downgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(table, naming_convention=NAMING) as batch:
            if table == "checkentry":
                batch.drop_constraint("uq_checkentry_user_day_item", type_="unique")
                batch.create_unique_constraint("uq_checkentry_day", ["day", "item_id"])
            if table in PER_DAY:
                batch.drop_constraint(f"uq_{table}_user_day", type_="unique")
                batch.drop_index(f"ix_{table}_day")
                batch.create_index(f"ix_{table}_day", ["day"], unique=True)
            batch.drop_constraint(f"fk_{table}_user_id_user", type_="foreignkey")
            batch.drop_index(f"ix_{table}_user_id")
            batch.drop_column("user_id")
    op.drop_table("user")
