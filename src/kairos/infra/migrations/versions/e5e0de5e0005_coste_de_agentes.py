"""coste por ejecución de agente (agentrun.cost_usd)

Revision ID: e5e0de5e0005
Revises: d4e0de5e0004
Create Date: 2026-12-04 01:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5e0de5e0005"
down_revision: str | None = "d4e0de5e0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("agentrun") as batch:
        batch.add_column(sa.Column("cost_usd", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("agentrun") as batch:
        batch.drop_column("cost_usd")
