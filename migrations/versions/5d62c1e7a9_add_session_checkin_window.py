"""Add configurable session check-in window

Revision ID: 5d62c1e7a9
Revises: 8f31c6d2a4
Create Date: 2026-12-20
"""

from alembic import op
import sqlalchemy as sa


revision = "5d62c1e7a9"
down_revision = "8f31c6d2a4"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("sessions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("checkin_opens_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("checkin_closes_at", sa.DateTime(), nullable=True))


def downgrade():
    with op.batch_alter_table("sessions", schema=None) as batch_op:
        batch_op.drop_column("checkin_closes_at")
        batch_op.drop_column("checkin_opens_at")
