"""Store encrypted manual participant check-in codes

Revision ID: a6b1d4c8e2
Revises: 5d62c1e7a9
"""

from alembic import op
import sqlalchemy as sa


revision = "a6b1d4c8e2"
down_revision = "5d62c1e7a9"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("participant_codes", schema=None) as batch_op:
        batch_op.add_column(sa.Column("code_encrypted", sa.String(length=255), nullable=True))


def downgrade():
    with op.batch_alter_table("participant_codes", schema=None) as batch_op:
        batch_op.drop_column("code_encrypted")
