from uuid import uuid4

from starlette import status

from app.common.config_bdg import users_internal_bridge
from app.common.fastapi_ext import APIRouterExt
from app.common.schemas.subscriptions_sch import PaidPlanKind
from app.subscriptions.config import yookassa_client
from app.subscriptions.dependencies.auto_renewals_dep import AutoRenewalByUserID
from app.subscriptions.models.payments_db import AutomaticSubscriptionPayment
from app.subscriptions.schemas.payments_sch import PaymentCorrelationSchema
from app.subscriptions.schemas.yookassa_sch import (
    YooKassaAmountSchema,
    YooKassaChargeSavedPaymentMethodRequestSchema,
)
from app.subscriptions.services.payments_svc import (
    PERIOD_TO_SUBSCRIPTION_DAYS,
    PLAN_TO_PERIOD_TO_PRICE,
    build_payment_receipt,
)

router = APIRouterExt(tags=["payments internal"])


@router.post(
    path="/users/{user_id}/automatic-subscription-payments/",
    status_code=status.HTTP_201_CREATED,
    response_model=AutomaticSubscriptionPayment.ResponseSchema,
    summary="Create a new automatic subscription payment for a user by id",
)
async def create_automatic_subscription_payment(
    auto_renewal: AutoRenewalByUserID,
) -> AutomaticSubscriptionPayment:
    payment_id = uuid4()
    amount_roubles = PLAN_TO_PERIOD_TO_PRICE[PaidPlanKind.PRO][
        auto_renewal.renewal_period
    ]
    subscription_days = PERIOD_TO_SUBSCRIPTION_DAYS[auto_renewal.renewal_period]

    user = await users_internal_bridge.retrieve_user(user_id=auto_renewal.user_id)

    amount = YooKassaAmountSchema(value=f"{amount_roubles:.2f}")
    yookassa_payment = await yookassa_client.charge_saved_payment_method(
        data=YooKassaChargeSavedPaymentMethodRequestSchema(
            amount=amount,
            payment_method_id=auto_renewal.provider_payment_method_id,
            receipt=build_payment_receipt(
                email=user.email,
                amount=amount,
                subscription_days=subscription_days,
            ),
            metadata=PaymentCorrelationSchema(
                payment_id=payment_id,
                auto_renewal_period=auto_renewal.renewal_period,
            ),
        ),
        idempotence_key=str(payment_id),
    )

    return await AutomaticSubscriptionPayment.create(
        id=payment_id,
        user_id=auto_renewal.user_id,
        provider_payment_id=yookassa_payment.id,
        amount_roubles=amount_roubles,
        subscription_days=subscription_days,
    )
