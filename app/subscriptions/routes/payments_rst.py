from uuid import uuid4

from pydantic import BaseModel
from starlette import status

from app.common.config import settings
from app.common.config_bdg import users_internal_bridge
from app.common.dependencies.authorization_dep import AuthorizationData
from app.common.fastapi_ext import APIRouterExt
from app.common.schemas.subscriptions_sch import PaidPlanKind
from app.subscriptions.config import yookassa_client
from app.subscriptions.dependencies.payments_dep import MyPaymentByID
from app.subscriptions.models.payments_db import (
    AnyPayment,
    AnyPaymentResponseSchema,
    ManualSubscriptionPayment,
)
from app.subscriptions.schemas.payments_sch import PaymentCorrelationSchema
from app.subscriptions.schemas.subscriptions_sch import (
    DiscountedSubscriptionPeriod,
    SubscriptionPeriod,
)
from app.subscriptions.schemas.yookassa_sch import (
    YooKassaAmountSchema,
    YooKassaCreatePaymentRequestSchema,
    YooKassaRedirectConfirmationSchema,
)
from app.subscriptions.services.payments_svc import (
    DISCOUNTED_SUBSCRIPTION_PERIOD_TO_SUBSCRIPTION_PERIOD,
    PERIOD_TO_SUBSCRIPTION_DAYS,
    PLAN_TO_PERIOD_TO_PRICE,
    build_payment_receipt,
)

router = APIRouterExt(tags=["payments"])


class ManualSubscriptionPaymentInputSchema(BaseModel):
    period: SubscriptionPeriod | DiscountedSubscriptionPeriod
    should_auto_renew: bool


@router.post(
    path="/users/current/payments/",
    status_code=status.HTTP_201_CREATED,
    response_model=ManualSubscriptionPayment.ResponseSchema,
    summary="Use `POST /api/protected/subscription-service/users/current/manual-subscription-payments/` instead",
    # TODO remove after xi.tutor switches to POST /users/current/manual-subscription-payments/
    deprecated=True,
)
@router.post(
    path="/users/current/manual-subscription-payments/",
    status_code=status.HTTP_201_CREATED,
    response_model=ManualSubscriptionPayment.ResponseSchema,
    summary="Create a new manual subscription payment for the current user",
)
async def create_manual_subscription_payment(
    auth_data: AuthorizationData,
    data: ManualSubscriptionPaymentInputSchema,
) -> ManualSubscriptionPayment:
    payment_id = uuid4()
    amount_roubles = PLAN_TO_PERIOD_TO_PRICE[PaidPlanKind.PRO][data.period]
    subscription_days = PERIOD_TO_SUBSCRIPTION_DAYS[data.period]

    user = await users_internal_bridge.retrieve_user(user_id=auth_data.user_id)

    amount = YooKassaAmountSchema(value=f"{amount_roubles:.2f}")

    auto_renewal_period: SubscriptionPeriod | None
    if data.should_auto_renew:
        if isinstance(data.period, DiscountedSubscriptionPeriod):
            auto_renewal_period = DISCOUNTED_SUBSCRIPTION_PERIOD_TO_SUBSCRIPTION_PERIOD[
                data.period
            ]
        else:
            auto_renewal_period = data.period
    else:
        auto_renewal_period = None

    yookassa_payment = await yookassa_client.create_payment(
        data=YooKassaCreatePaymentRequestSchema(
            amount=amount,
            save_payment_method=data.should_auto_renew,
            confirmation=YooKassaRedirectConfirmationSchema(
                return_url=f"{settings.yookassa_return_url}?payment_id={payment_id}"
            ),
            receipt=build_payment_receipt(
                email=user.email,
                amount=amount,
                subscription_days=subscription_days,
            ),
            metadata=PaymentCorrelationSchema(
                payment_id=payment_id,
                auto_renewal_period=auto_renewal_period,
            ),
        ),
        idempotence_key=str(payment_id),
    )

    return await ManualSubscriptionPayment.create(
        id=payment_id,
        user_id=auth_data.user_id,
        provider_payment_id=yookassa_payment.id,
        amount_roubles=amount_roubles,
        subscription_days=subscription_days,
        confirmation_url=yookassa_payment.confirmation.confirmation_url,
    )


@router.get(
    path="/users/current/payments/{payment_id}/",
    response_model=AnyPaymentResponseSchema,
    summary="Retrieve a payment by id for the current user",
)
async def retrieve_payment(payment: MyPaymentByID) -> AnyPayment:
    return payment
