"""Initial schema: market_events table

Revision ID: 001
Revises:
Create Date: 2026-03-09
"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "market_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("symbol", sa.String(20), nullable=False),
        sa.Column("event_type", sa.String(20), nullable=False),
        sa.Column("event_date", sa.Date, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("details", postgresql.JSONB, nullable=True),
        sa.Column("provider_a_id", sa.String(255), nullable=True),
        sa.Column("provider_b_id", sa.String(255), nullable=True),
        sa.Column("dedup_key", sa.String(255), nullable=False, unique=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
        ),
    )

    op.create_index("ix_market_events_symbol", "market_events", ["symbol"])
    op.create_index("ix_market_events_event_date", "market_events", ["event_date"])
    op.create_index("ix_market_events_event_type", "market_events", ["event_type"])
    op.create_index(
        "ix_market_events_symbol_event_date",
        "market_events",
        ["symbol", "event_date"],
    )


def downgrade() -> None:
    op.drop_index("ix_market_events_symbol_event_date", table_name="market_events")
    op.drop_index("ix_market_events_event_type", table_name="market_events")
    op.drop_index("ix_market_events_event_date", table_name="market_events")
    op.drop_index("ix_market_events_symbol", table_name="market_events")
    op.drop_table("market_events")
