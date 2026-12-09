"""alimentos (BD local + caché) y cumplimiento ponderado

- checklistitem.weight (peso en la puntuación; NULL = por defecto del tipo).
- Los ítems de sueño y de "0 alcohol" pasan a kind sleep / alcohol (alimentan las desviaciones).
  El downgrade los devuelve a manual.
- Tablas foods y food_cache. La semilla de alimentos la carga la app (services/foods.py), no
  la migración, para poder actualizarla sin migraciones nuevas.

Revision ID: d4e0de5e0004
Revises: c3e0de5e0003
Create Date: 2026-12-03 23:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "d4e0de5e0004"
down_revision: str | None = "c3e0de5e0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("checklistitem") as batch:
        batch.add_column(sa.Column("weight", sa.Float(), nullable=True))
    op.execute(
        "UPDATE checklistitem SET kind = 'sleep' WHERE kind = 'manual' AND "
        "(lower(label) LIKE '%sueño%' OR lower(label) LIKE '%sueno%' OR "
        "lower(label) LIKE '%dormir%')"
    )
    op.execute(
        "UPDATE checklistitem SET kind = 'alcohol' WHERE kind = 'manual' AND "
        "lower(label) LIKE '%alcohol%'"
    )
    op.create_table(
        "foods",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=True),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("aliases", sa.JSON(), nullable=False),
        sa.Column("portion", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("portion_g", sa.Float(), nullable=True),
        sa.Column("kcal", sa.Float(), nullable=False),
        sa.Column("protein_g", sa.Float(), nullable=False),
        sa.Column("category", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("source", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"], name="fk_foods_owner_id_user"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "name", name="uq_foods_owner_name"),
    )
    op.create_index("ix_foods_owner_id", "foods", ["owner_id"])
    op.create_table(
        "food_cache",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("key", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("hits", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], name="fk_food_cache_user_id_user"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "key", name="uq_food_cache_user_key"),
    )
    op.create_index("ix_food_cache_key", "food_cache", ["key"])
    op.create_index("ix_food_cache_user_id", "food_cache", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_food_cache_user_id", table_name="food_cache")
    op.drop_index("ix_food_cache_key", table_name="food_cache")
    op.drop_table("food_cache")
    op.drop_index("ix_foods_owner_id", table_name="foods")
    op.drop_table("foods")
    op.execute("UPDATE checklistitem SET kind = 'manual' WHERE kind IN ('sleep', 'alcohol')")
    with op.batch_alter_table("checklistitem") as batch:
        batch.drop_column("weight")
