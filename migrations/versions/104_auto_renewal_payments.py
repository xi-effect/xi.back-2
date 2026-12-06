"""auto_renewal_payments

Revision ID: 104
Revises: 103
Create Date: 2026-12-07 02:16:37.732641

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from migrations.enum_migrator import EnumMigrator

# revision identifiers, used by Alembic.
revision: str = "104"
down_revision: Union[str, None] = "103"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


payment_kind_enum_migrator = EnumMigrator(
    enum_name="paymentkind",
    old_members=("SUBSCRIPTION",),
    new_members=("MANUAL_SUBSCRIPTION", "AUTOMATIC_SUBSCRIPTION"),
    column_paths=[
        ("xi_back_2", "payments", "kind"),
    ],
)


def upgrade() -> None:
    bind = op.get_bind()
    metadata = sa.MetaData(schema="xi_back_2")
    Payments = sa.Table("payments", metadata, autoload_with=bind)

    op.alter_column(
        "payments",
        "kind",
        server_default=None,
        schema="xi_back_2",
    )
    with payment_kind_enum_migrator.upgrade(bind):
        bind.execute(
            sa.update(Payments)
            .where(Payments.c.kind == "SUBSCRIPTION")
            .values(kind="MANUAL_SUBSCRIPTION")
        )


def downgrade() -> None:
    bind = op.get_bind()
    metadata = sa.MetaData(schema="xi_back_2")
    Payments = sa.Table("payments", metadata, autoload_with=bind)

    with payment_kind_enum_migrator.downgrade(bind):
        bind.execute(
            sa.delete(Payments).where(Payments.c.kind == "AUTOMATIC_SUBSCRIPTION")
        )
        bind.execute(
            sa.update(Payments)
            .where(Payments.c.kind == "MANUAL_SUBSCRIPTION")
            .values(kind="SUBSCRIPTION")
        )

    op.alter_column(
        "payments",
        "kind",
        server_default="SUBSCRIPTION",
        schema="xi_back_2",
    )
