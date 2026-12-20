"""Bind participant QR tickets to registrations

Revision ID: 8f31c6d2a4
Revises: 4c8f1a2b7d60
Create Date: 2026-12-20
"""

from alembic import op
import sqlalchemy as sa


revision = "8f31c6d2a4"
down_revision = "4c8f1a2b7d60"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("participant_codes", schema=None) as batch_op:
        batch_op.add_column(sa.Column("registration_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("session_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_participant_codes_registration",
            "registrations",
            ["registration_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_participant_codes_session",
            "sessions",
            ["session_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade():
    with op.batch_alter_table("participant_codes", schema=None) as batch_op:
        batch_op.drop_constraint("fk_participant_codes_registration", type_="foreignkey")
        batch_op.drop_constraint("fk_participant_codes_session", type_="foreignkey")
        batch_op.drop_column("session_id")
        batch_op.drop_column("registration_id")
