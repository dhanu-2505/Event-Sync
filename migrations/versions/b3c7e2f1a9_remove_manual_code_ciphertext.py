"""Remove unused manual code ciphertext column

Revision ID: b3c7e2f1a9
Revises: a6b1d4c8e2
Create Date: 2026-12-20
"""

from alembic import op
import sqlalchemy as sa


revision = "b3c7e2f1a9"
down_revision = "a6b1d4c8e2"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("participant_codes")}
    if "code_encrypted" in columns:
        with op.batch_alter_table("participant_codes", schema=None) as batch_op:
            batch_op.drop_column("code_encrypted")


def downgrade():
    with op.batch_alter_table("participant_codes", schema=None) as batch_op:
        batch_op.add_column(sa.Column("code_encrypted", sa.String(length=255), nullable=True))
