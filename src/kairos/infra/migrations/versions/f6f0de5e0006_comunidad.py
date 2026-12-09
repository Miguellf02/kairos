"""comunidad: fichas opt-in, propuestas, mensajes, bloqueos y denuncias (docs/COMMUNITY.md)

Revision ID: f6f0de5e0006
Revises: e5e0de5e0005
Create Date: 2026-12-04 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "f6f0de5e0006"
down_revision: str | None = "e5e0de5e0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "community_profile",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("alias", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("city", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("pace_band", sa.Integer(), nullable=False),
        sa.Column("slots", sa.JSON(), nullable=False),
        sa.Column("disciplines", sa.JSON(), nullable=False),
        sa.Column("goal_name", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.Column("goal_date", sa.Date(), nullable=True),
        sa.Column("goal_distance_km", sa.Float(), nullable=True),
        sa.Column("visible", sa.Boolean(), nullable=False),
        sa.Column("created_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
        sa.Column("updated_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["user.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("community_profile", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_community_profile_alias"), ["alias"], unique=True)
        batch_op.create_index(batch_op.f("ix_community_profile_city"), ["city"], unique=False)
        batch_op.create_index(batch_op.f("ix_community_profile_user_id"), ["user_id"], unique=True)

    op.create_table(
        "community_block",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("profile_id", sa.Integer(), nullable=False),
        sa.Column("blocked_profile_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["blocked_profile_id"],
            ["community_profile.id"],
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["community_profile.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("profile_id", "blocked_profile_id", name="uq_block_pair"),
    )
    with op.batch_alter_table("community_block", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_community_block_profile_id"), ["profile_id"], unique=False
        )

    op.create_table(
        "community_intro",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("from_profile_id", sa.Integer(), nullable=False),
        sa.Column("to_profile_id", sa.Integer(), nullable=False),
        sa.Column("note", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("status", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("created_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
        sa.Column("responded_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["from_profile_id"],
            ["community_profile.id"],
        ),
        sa.ForeignKeyConstraint(
            ["to_profile_id"],
            ["community_profile.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("from_profile_id", "to_profile_id", name="uq_intro_pair"),
    )
    with op.batch_alter_table("community_intro", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_community_intro_from_profile_id"), ["from_profile_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_community_intro_to_profile_id"), ["to_profile_id"], unique=False
        )

    op.create_table(
        "community_report",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("reporter_profile_id", sa.Integer(), nullable=True),
        sa.Column("reported_profile_id", sa.Integer(), nullable=True),
        sa.Column("reason", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("details", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("status", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("created_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["reported_profile_id"],
            ["community_profile.id"],
        ),
        sa.ForeignKeyConstraint(
            ["reporter_profile_id"],
            ["community_profile.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "community_message",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("intro_id", sa.Integer(), nullable=False),
        sa.Column("from_profile_id", sa.Integer(), nullable=False),
        sa.Column("text", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("created_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["from_profile_id"],
            ["community_profile.id"],
        ),
        sa.ForeignKeyConstraint(
            ["intro_id"],
            ["community_intro.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("community_message", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_community_message_intro_id"), ["intro_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("community_message", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_community_message_intro_id"))

    op.drop_table("community_message")
    op.drop_table("community_report")
    with op.batch_alter_table("community_intro", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_community_intro_to_profile_id"))
        batch_op.drop_index(batch_op.f("ix_community_intro_from_profile_id"))

    op.drop_table("community_intro")
    with op.batch_alter_table("community_block", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_community_block_profile_id"))

    op.drop_table("community_block")
    with op.batch_alter_table("community_profile", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_community_profile_user_id"))
        batch_op.drop_index(batch_op.f("ix_community_profile_city"))
        batch_op.drop_index(batch_op.f("ix_community_profile_alias"))

    op.drop_table("community_profile")
