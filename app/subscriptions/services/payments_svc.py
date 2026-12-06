from dataclasses import dataclass
from typing import Final
from uuid import UUID, uuid4

from app.common.config import settings
from app.common.config_bdg import users_internal_bridge
from app.common.schemas.subscriptions_sch import PaidPlanKind
from app.subscriptions.config import yookassa_client
from app.subscriptions.models.auto_renewals_db import AutoRenewal
from app.subscriptions.models.payments_db import (
    AutomaticSubscriptionPayment,
    ManualSubscriptionPayment,
)
from app.subscriptions.schemas.payments_sch import PaymentCorrelationSchema
from app.subscriptions.schemas.subscriptions_sch import SubscriptionPeriod
from app.subscriptions.schemas.yookassa_sch import (
    YooKassaAmountSchema,
    YooKassaChargeSavedPaymentMethodRequestSchema,
    YooKassaCreatePaymentRequestSchema,
    YooKassaReceiptCustomerSchema,
    YooKassaReceiptItemSchema,
    YooKassaReceiptSchema,
    YooKassaRedirectConfirmationSchema,
)

PERIOD_TO_SUBSCRIPTION_DAYS: dict[SubscriptionPeriod, int] = {
    SubscriptionPeriod.MONTHLY: 30,
    SubscriptionPeriod.YEARLY: 360,
}

PLAN_TO_PERIOD_TO_PRICE: dict[PaidPlanKind, dict[SubscriptionPeriod, int]] = {
    PaidPlanKind.PRO: {
        SubscriptionPeriod.MONTHLY: 1499,
        SubscriptionPeriod.YEARLY: 14990,
    },
}

RECEIPT_ITEM_DESCRIPTION_TEMPLATE: Final[str] = (
    "Подписка PRO на {subscription_days} дней"
)


def build_payment_receipt(
    email: str,
    amount: YooKassaAmountSchema,
    subscription_days: int,
) -> YooKassaReceiptSchema:
    return YooKassaReceiptSchema(
        customer=YooKassaReceiptCustomerSchema(email=email),
        items=[
            YooKassaReceiptItemSchema(
                description=RECEIPT_ITEM_DESCRIPTION_TEMPLATE.format(
                    subscription_days=subscription_days
                ),
                amount=amount,
            )
        ],
    )


@dataclass
class PreparedSubscriptionPayment:
    payment_id: UUID
    amount_roubles: int
    subscription_days: int
    amount: YooKassaAmountSchema
    receipt: YooKassaReceiptSchema
    metadata: PaymentCorrelationSchema


async def prepare_subscription_payment(
    user_id: int,
    period: SubscriptionPeriod,
    auto_renewal_period: SubscriptionPeriod | None,
) -> PreparedSubscriptionPayment:
    payment_id = uuid4()
    amount_roubles = PLAN_TO_PERIOD_TO_PRICE[PaidPlanKind.PRO][period]
    subscription_days = PERIOD_TO_SUBSCRIPTION_DAYS[period]

    user = await users_internal_bridge.retrieve_user(user_id=user_id)

    amount = YooKassaAmountSchema(value=f"{amount_roubles:.2f}")
    return PreparedSubscriptionPayment(
        payment_id=payment_id,
        amount_roubles=amount_roubles,
        subscription_days=subscription_days,
        amount=amount,
        receipt=build_payment_receipt(
            email=user.email,
            amount=amount,
            subscription_days=subscription_days,
        ),
        metadata=PaymentCorrelationSchema(
            payment_id=payment_id,
            auto_renewal_period=auto_renewal_period,
        ),
    )


async def create_manual_subscription_payment(
    user_id: int,
    period: SubscriptionPeriod,
    should_auto_renew: bool,
) -> ManualSubscriptionPayment:
    prepared = await prepare_subscription_payment(
        user_id=user_id,
        period=period,
        auto_renewal_period=period if should_auto_renew else None,
    )

    yookassa_payment = await yookassa_client.create_payment(
        data=YooKassaCreatePaymentRequestSchema(
            amount=prepared.amount,
            save_payment_method=should_auto_renew,
            confirmation=YooKassaRedirectConfirmationSchema(
                return_url=(
                    f"{settings.yookassa_return_url}?payment_id={prepared.payment_id}"
                )
            ),
            receipt=prepared.receipt,
            metadata=prepared.metadata,
        ),
        idempotence_key=str(prepared.payment_id),
    )

    return await ManualSubscriptionPayment.create(
        id=prepared.payment_id,
        user_id=user_id,
        provider_payment_id=yookassa_payment.id,
        amount_roubles=prepared.amount_roubles,
        subscription_days=prepared.subscription_days,
        confirmation_url=yookassa_payment.confirmation.confirmation_url,
    )


async def create_automatic_subscription_payment(
    auto_renewal: AutoRenewal,
) -> AutomaticSubscriptionPayment:
    prepared = await prepare_subscription_payment(
        user_id=auto_renewal.user_id,
        period=auto_renewal.renewal_period,
        auto_renewal_period=auto_renewal.renewal_period,
    )

    yookassa_payment = await yookassa_client.charge_saved_payment_method(
        data=YooKassaChargeSavedPaymentMethodRequestSchema(
            amount=prepared.amount,
            payment_method_id=auto_renewal.provider_payment_method_id,
            receipt=prepared.receipt,
            metadata=prepared.metadata,
        ),
        idempotence_key=str(prepared.payment_id),
    )

    return await AutomaticSubscriptionPayment.create(
        id=prepared.payment_id,
        user_id=auto_renewal.user_id,
        provider_payment_id=yookassa_payment.id,
        amount_roubles=prepared.amount_roubles,
        subscription_days=prepared.subscription_days,
    )
