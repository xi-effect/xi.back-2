from typing import Final

from app.common.schemas.subscriptions_sch import PaidPlanKind
from app.subscriptions.schemas.subscriptions_sch import SubscriptionPeriod
from app.subscriptions.schemas.yookassa_sch import (
    YooKassaAmountSchema,
    YooKassaReceiptCustomerSchema,
    YooKassaReceiptItemSchema,
    YooKassaReceiptSchema,
)

PERIOD_TO_SUBSCRIPTION_DAYS: dict[SubscriptionPeriod, int] = {
    SubscriptionPeriod.MONTHLY: 30,
    SubscriptionPeriod.QUARTERLY: 90,
    SubscriptionPeriod.SEMIYEARLY: 180,
    SubscriptionPeriod.YEARLY: 360,
}

PLAN_TO_PERIOD_TO_PRICE: dict[PaidPlanKind, dict[SubscriptionPeriod, int]] = {
    PaidPlanKind.PRO: {
        SubscriptionPeriod.MONTHLY: 1499,
        SubscriptionPeriod.QUARTERLY: 3990,
        SubscriptionPeriod.SEMIYEARLY: 7590,
        SubscriptionPeriod.YEARLY: 13990,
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
