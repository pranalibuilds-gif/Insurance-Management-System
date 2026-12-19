"""add policy product versions and v2 support tables

Revision ID: 7c1d9a4f2b60
Revises: f4a8d21c6b90
Create Date: 2026-12-20 00:00:00
"""

from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "7c1d9a4f2b60"
down_revision = "f4a8d21c6b90"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "policy_product_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("policy_type", sa.String(length=8), nullable=False),
        sa.Column("coverage_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("base_premium", sa.Numeric(12, 2), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=False),
        sa.Column(
            "is_current",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "version_number > 0",
            name=op.f("ck_policy_product_versions_positive_version_number"),
        ),
        sa.CheckConstraint(
            "policy_type IN ('HEALTH', 'AUTO', 'LIFE', 'PROPERTY')",
            name=op.f("ck_policy_product_versions_policy_type"),
        ),
        sa.CheckConstraint(
            "coverage_amount > 0",
            name=op.f("ck_policy_product_versions_positive_coverage"),
        ),
        sa.CheckConstraint(
            "base_premium > 0",
            name=op.f("ck_policy_product_versions_positive_premium"),
        ),
        sa.CheckConstraint(
            "duration_days > 0",
            name=op.f("ck_policy_product_versions_positive_duration"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f(
                "fk_policy_product_versions_created_by_user_id_users"
            ),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["policy_products.id"],
            name=op.f("fk_policy_product_versions_product_id_policy_products"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policy_product_versions")),
    )
    op.create_index(
        "uq_policy_product_versions_product_version",
        "policy_product_versions",
        ["product_id", "version_number"],
        unique=True,
    )
    op.create_index(
        "uq_policy_product_versions_current",
        "policy_product_versions",
        ["product_id"],
        unique=True,
        postgresql_where=sa.text("is_current = true"),
        sqlite_where=sa.text("is_current = 1"),
    )

    terms_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "policy_endorsements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("endorsement_number", sa.String(length=32), nullable=False),
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("endorsement_type", sa.String(length=32), nullable=False),
        sa.Column("previous_terms", terms_type, nullable=False),
        sa.Column("new_terms", terms_type, nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "endorsement_type IN "
            "('COVERAGE_CHANGE', 'DURATION_EXTENSION', 'COMBINED')",
            name=op.f("ck_policy_endorsements_valid_endorsement_type"),
        ),
        sa.CheckConstraint(
            "length(trim(reason)) > 0",
            name=op.f("ck_policy_endorsements_non_empty_reason"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_policy_endorsements_created_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["policy_id"],
            ["policies.id"],
            name=op.f("fk_policy_endorsements_policy_id_policies"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policy_endorsements")),
    )
    op.create_index(
        "uq_policy_endorsements_endorsement_number",
        "policy_endorsements",
        ["endorsement_number"],
        unique=True,
    )
    op.create_index(
        "ix_policy_endorsements_policy_id",
        "policy_endorsements",
        ["policy_id"],
        unique=False,
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=140), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
        sa.Column(
            "is_read",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_notifications_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
    )
    op.create_index(
        "ix_notifications_user_read_created",
        "notifications",
        ["user_id", "is_read", "created_at"],
        unique=False,
    )

    op.add_column(
        "policies", sa.Column("product_version_id", sa.Uuid(), nullable=True)
    )

    bind = op.get_bind()
    product_table = sa.table(
        "policy_products",
        sa.column("id", sa.Uuid()),
        sa.column("policy_type", sa.String()),
        sa.column("coverage_amount", sa.Numeric(12, 2)),
        sa.column("base_premium", sa.Numeric(12, 2)),
        sa.column("duration_days", sa.Integer()),
    )
    version_table = sa.table(
        "policy_product_versions",
        sa.column("id", sa.Uuid()),
        sa.column("product_id", sa.Uuid()),
        sa.column("version_number", sa.Integer()),
        sa.column("policy_type", sa.String()),
        sa.column("coverage_amount", sa.Numeric(12, 2)),
        sa.column("base_premium", sa.Numeric(12, 2)),
        sa.column("duration_days", sa.Integer()),
        sa.column("is_current", sa.Boolean()),
    )
    policy_table = sa.table(
        "policies",
        sa.column("product_id", sa.Uuid()),
        sa.column("product_version_id", sa.Uuid()),
    )

    for product in bind.execute(
        sa.select(
            product_table.c.id,
            product_table.c.policy_type,
            product_table.c.coverage_amount,
            product_table.c.base_premium,
            product_table.c.duration_days,
        )
    ).mappings():
        version_id = uuid4()
        bind.execute(
            version_table.insert().values(
                id=version_id,
                product_id=product["id"],
                version_number=1,
                policy_type=product["policy_type"],
                coverage_amount=product["coverage_amount"],
                base_premium=product["base_premium"],
                duration_days=product["duration_days"],
                is_current=True,
            )
        )
        bind.execute(
            policy_table.update()
            .where(policy_table.c.product_id == product["id"])
            .values(product_version_id=version_id)
        )

    with op.batch_alter_table("policies") as batch_op:
        batch_op.alter_column(
            "product_version_id",
            existing_type=sa.Uuid(),
            nullable=False,
        )
        batch_op.create_foreign_key(
            op.f("fk_policies_product_version_id_policy_product_versions"),
            "policy_product_versions",
            ["product_version_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_index(
            "ix_policies_product_version_id",
            ["product_version_id"],
            unique=False,
        )


def downgrade():
    with op.batch_alter_table("policies") as batch_op:
        batch_op.drop_index("ix_policies_product_version_id")
        batch_op.drop_constraint(
            op.f("fk_policies_product_version_id_policy_product_versions"),
            type_="foreignkey",
        )
        batch_op.drop_column("product_version_id")

    op.drop_index("ix_notifications_user_read_created", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index(
        "ix_policy_endorsements_policy_id", table_name="policy_endorsements"
    )
    op.drop_index(
        "uq_policy_endorsements_endorsement_number",
        table_name="policy_endorsements",
    )
    op.drop_table("policy_endorsements")
    op.drop_index(
        "uq_policy_product_versions_current",
        table_name="policy_product_versions",
    )
    op.drop_index(
        "uq_policy_product_versions_product_version",
        table_name="policy_product_versions",
    )
    op.drop_table("policy_product_versions")
