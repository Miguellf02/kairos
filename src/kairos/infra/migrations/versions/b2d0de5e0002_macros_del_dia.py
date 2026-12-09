"""macros del día: grasa mínima, carbohidratos y el porqué del motor

Revision ID: b2d0de5e0002
Revises: a1c0de5e0001
Create Date: 2026-12-03 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b2d0de5e0002"
down_revision: str | None = "a1c0de5e0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("dayplan") as batch:
        batch.add_column(sa.Column("fat_min_g", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("carbs_g", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("why", sa.String(), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("dayplan") as batch:
        batch.drop_column("why")
        batch.drop_column("carbs_g")
        batch.drop_column("fat_min_g")
