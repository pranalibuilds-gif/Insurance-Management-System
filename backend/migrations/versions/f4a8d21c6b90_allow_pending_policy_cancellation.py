"""allow cancellation before first policy payment

Revision ID: f4a8d21c6b90
Revises: e9d479147999
Create Date: 2026-11-23 00:00:00
"""

from alembic import op


revision = "f4a8d21c6b90"
down_revision = "e9d479147999"
branch_labels = None
depends_on = None


_CANCELLED_POLICY_CHECK = (
    "(status = 'CANCELLED' AND cancelled_at IS NOT NULL AND "
    "((start_date IS NULL AND end_date IS NULL) OR "
    "(start_date IS NOT NULL AND end_date IS NOT NULL "
    "AND end_date > start_date)))"
)


def upgrade():
    with op.batch_alter_table("policies") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_policies_lifecycle_dates"), type_="check"
        )
        batch_op.create_check_constraint(
            op.f("ck_policies_lifecycle_dates"),
            "(status = 'PENDING_PAYMENT' AND start_date IS NULL AND end_date IS NULL "
            "AND cancelled_at IS NULL) OR "
            "(status = 'ACTIVE' AND start_date IS NOT NULL AND end_date IS NOT NULL "
            "AND end_date > start_date AND cancelled_at IS NULL) OR "
            + _CANCELLED_POLICY_CHECK,
        )


def downgrade():
    with op.batch_alter_table("policies") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_policies_lifecycle_dates"), type_="check"
        )
        batch_op.create_check_constraint(
            op.f("ck_policies_lifecycle_dates"),
            "(status = 'PENDING_PAYMENT' AND start_date IS NULL AND end_date IS NULL "
            "AND cancelled_at IS NULL) OR "
            "(status = 'ACTIVE' AND start_date IS NOT NULL AND end_date IS NOT NULL "
            "AND end_date > start_date AND cancelled_at IS NULL) OR "
            "(status = 'CANCELLED' AND start_date IS NOT NULL AND end_date IS NOT NULL "
            "AND end_date > start_date AND cancelled_at IS NOT NULL)",
        )
