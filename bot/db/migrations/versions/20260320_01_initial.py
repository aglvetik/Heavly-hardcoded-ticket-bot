"""minimal rise schema

Revision ID: 20260320_01
Revises:
Create Date: 2026-03-20 00:00:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20260320_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "guilds",
        sa.Column("id", sa.String(length=32), primary_key=True),
    )
    op.create_table(
        "counters",
        sa.Column("key", sa.String(length=16), primary_key=True),
        sa.Column("value", sa.Integer(), nullable=False),
    )
    op.create_table(
        "tickets",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("guild_id", sa.String(length=32), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("creator_id", sa.String(length=32), nullable=False),
        sa.Column("channel_id", sa.String(length=32), nullable=False, unique=True),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tickets_guild_id", "tickets", ["guild_id"])
    op.create_index("ix_tickets_number", "tickets", ["number"])
    op.create_index("ix_tickets_type", "tickets", ["type"])
    op.create_index("ix_tickets_channel_id", "tickets", ["channel_id"])
    op.create_index("ix_tickets_state", "tickets", ["state"])


def downgrade() -> None:
    op.drop_index("ix_tickets_state", table_name="tickets")
    op.drop_index("ix_tickets_channel_id", table_name="tickets")
    op.drop_index("ix_tickets_type", table_name="tickets")
    op.drop_index("ix_tickets_number", table_name="tickets")
    op.drop_index("ix_tickets_guild_id", table_name="tickets")
    op.drop_table("tickets")
    op.drop_table("counters")
    op.drop_table("guilds")
