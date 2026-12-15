from datetime import datetime
from enum import StrEnum, auto
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field
from pydantic_marshals.sqlalchemy import MappedModel
from sqlalchemy import DateTime, Enum, Index, String, Text, select, update
from sqlalchemy.orm import Mapped, mapped_column

from app.common.sqlalchemy_ext import db
from app.common.utils.datetime import datetime_utc_now
from app.subscriptions.config import Base


class PaymentKind(StrEnum):
    MANUAL_SUBSCRIPTION = auto()
    AUTOMATIC_SUBSCRIPTION = auto()


class Payment(Base):
    __tablename__: str | None = "payments"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[PaymentKind] = mapped_column(Enum(PaymentKind))
    user_id: Mapped[int] = mapped_column(index=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime_utc_now
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )

    __mapper_args__ = {
        "polymorphic_on": kind,
        "polymorphic_abstract": True,
        "with_polymorphic": "*",
    }

    ResponseSchema = MappedModel.create(
        columns=[
            id,
            (created_at, AwareDatetime),
            (completed_at, AwareDatetime | None),
        ]
    )

    @classmethod
    async def is_present_by_id(cls, payment_id: UUID) -> bool:
        return await db.is_present(select(cls).filter_by(id=payment_id))


class SubscriptionPayment(Payment):
    __tablename__ = None

    __mapper_args__ = {
        "polymorphic_abstract": True,
    }

    provider_payment_id: Mapped[str] = mapped_column(String(50), nullable=True)
    amount_roubles: Mapped[int] = mapped_column(nullable=True)
    subscription_days: Mapped[int] = mapped_column(nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(100), default=None)

    ResponseSchema = MappedModel.create(
        bases=[Payment.ResponseSchema],
        columns=[
            provider_payment_id,
            amount_roubles,
            subscription_days,
            cancellation_reason,
        ],
    )

    @classmethod
    async def find_and_complete_by_id(
        cls,
        payment_id: UUID,
        cancellation_reason: str | None = None,
    ) -> Self | None:
        stmt = (
            update(cls)
            .filter_by(id=payment_id)
            .filter(cls.completed_at.is_(None))
            .values(
                completed_at=datetime_utc_now(),
                cancellation_reason=cancellation_reason,
            )
            .returning(cls)
        )
        return (await db.session.execute(stmt)).scalar_one_or_none()


class ManualSubscriptionPayment(SubscriptionPayment):
    __tablename__ = None

    __mapper_args__ = {
        "polymorphic_identity": PaymentKind.MANUAL_SUBSCRIPTION,
        "polymorphic_load": "inline",
    }

    confirmation_url: Mapped[str] = mapped_column(Text, nullable=True)

    ResponseSchema = MappedModel.create(
        bases=[SubscriptionPayment.ResponseSchema],
        columns=[confirmation_url],
        extra_fields={
            "kind": (
                Literal[PaymentKind.MANUAL_SUBSCRIPTION],
                PaymentKind.MANUAL_SUBSCRIPTION,
            )
        },
    )


class AutomaticSubscriptionPayment(SubscriptionPayment):
    __tablename__ = None

    __mapper_args__ = {
        "polymorphic_identity": PaymentKind.AUTOMATIC_SUBSCRIPTION,
        "polymorphic_load": "inline",
    }

    ResponseSchema = MappedModel.create(
        bases=[SubscriptionPayment.ResponseSchema],
        extra_fields={
            "kind": (
                Literal[PaymentKind.AUTOMATIC_SUBSCRIPTION],
                PaymentKind.AUTOMATIC_SUBSCRIPTION,
            )
        },
    )


# declared outside the class, because STI doesn't support indexes on child classes
Index(
    "unique_index_subscription_payments_provider_payment_id",
    SubscriptionPayment.provider_payment_id,
    unique=True,
)


AnyPayment = ManualSubscriptionPayment | AutomaticSubscriptionPayment
AnyPaymentResponseSchema = Annotated[
    ManualSubscriptionPayment.ResponseSchema
    | AutomaticSubscriptionPayment.ResponseSchema,
    Field(discriminator="kind"),
]
