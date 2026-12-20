"""Add capacity entity and check-in idempotency

Revision ID: 4c8f1a2b7d60
Revises: 2c2bd4a51163
Create Date: 2026-12-17
"""
from alembic import op
import sqlalchemy as sa


revision = "4c8f1a2b7d60"
down_revision = "2c2bd4a51163"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "capacities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.Integer(), nullable=True),
        sa.Column("session_id", sa.Integer(), nullable=True),
        sa.Column("capacity_limit", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("capacity_limit >= 1", name="ck_capacity_limit_positive"),
        sa.CheckConstraint("(event_id IS NULL) <> (session_id IS NULL)", name="ck_capacity_exactly_one_owner"),
        sa.ForeignKeyConstraint(["event_id"], ["events.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["session_id"], ["sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id", name="uq_capacity_event"),
        sa.UniqueConstraint("session_id", name="uq_capacity_session"),
    )

    with op.batch_alter_table("checkins", schema=None) as batch_op:
        batch_op.add_column(sa.Column("idempotency_key", sa.String(length=128), nullable=True))
        batch_op.create_index("ix_checkins_idempotency_key", ["idempotency_key"], unique=True)


def downgrade():
    with op.batch_alter_table("checkins", schema=None) as batch_op:
        batch_op.drop_index("ix_checkins_idempotency_key")
        batch_op.drop_column("idempotency_key")
    op.drop_table("capacities")
