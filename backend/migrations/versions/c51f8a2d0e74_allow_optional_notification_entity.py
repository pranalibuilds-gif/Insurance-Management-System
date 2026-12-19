"""allow optional notification entity references

Revision ID: c51f8a2d0e74
Revises: 7c1d9a4f2b60
Create Date: 2026-12-20 00:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = "c51f8a2d0e74"
down_revision = "7c1d9a4f2b60"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("notifications") as batch_op:
        batch_op.alter_column(
            "entity_type",
            existing_type=sa.String(length=64),
            nullable=True,
        )


def downgrade():
    op.execute(
        "UPDATE notifications SET entity_type = 'UNKNOWN' "
        "WHERE entity_type IS NULL"
    )
    with op.batch_alter_table("notifications") as batch_op:
        batch_op.alter_column(
            "entity_type",
            existing_type=sa.String(length=64),
            nullable=False,
        )
