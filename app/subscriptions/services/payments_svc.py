from typing import Final

from app.common.schemas.subscriptions_sch import PaidPlanKind
from app.subscriptions.schemas.subscriptions_sch import (
    DiscountedSubscriptionPeriod,
    SubscriptionPeriod,
)
from app.subscriptions.schemas.yookassa_sch import (
    YooKassaAmountSchema,
    YooKassaReceiptCustomerSchema,
    YooKassaReceiptItemSchema,
    YooKassaReceiptSchema,
)

PERIOD_TO_SUBSCRIPTION_DAYS: dict[
    SubscriptionPeriod | DiscountedSubscriptionPeriod, int
] = {
    SubscriptionPeriod.MONTHLY: 30,
    SubscriptionPeriod.QUARTERLY: 90,
    SubscriptionPeriod.SEMIYEARLY: 180,
    SubscriptionPeriod.YEARLY: 360,
    DiscountedSubscriptionPeriod.QUARTERLY_DISCOUNTED: 90,
    DiscountedSubscriptionPeriod.SEMIYEARLY_DISCOUNTED: 180,
    DiscountedSubscriptionPeriod.YEARLY_DISCOUNTED: 360,
}

PLAN_TO_PERIOD_TO_PRICE: dict[
    PaidPlanKind, dict[SubscriptionPeriod | DiscountedSubscriptionPeriod, int]
] = {
    PaidPlanKind.PRO: {
        SubscriptionPeriod.MONTHLY: 1499,
        SubscriptionPeriod.QUARTERLY: 3990,
        SubscriptionPeriod.SEMIYEARLY: 7590,
        SubscriptionPeriod.YEARLY: 13990,
        DiscountedSubscriptionPeriod.QUARTERLY_DISCOUNTED: 2790,
        DiscountedSubscriptionPeriod.SEMIYEARLY_DISCOUNTED: 5490,
        DiscountedSubscriptionPeriod.YEARLY_DISCOUNTED: 10990,
    },
}

DISCOUNTED_SUBSCRIPTION_PERIOD_TO_SUBSCRIPTION_PERIOD: dict[
    DiscountedSubscriptionPeriod, SubscriptionPeriod
] = {
    DiscountedSubscriptionPeriod.QUARTERLY_DISCOUNTED: SubscriptionPeriod.QUARTERLY,
    DiscountedSubscriptionPeriod.SEMIYEARLY_DISCOUNTED: SubscriptionPeriod.SEMIYEARLY,
    DiscountedSubscriptionPeriod.YEARLY_DISCOUNTED: SubscriptionPeriod.YEARLY,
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
