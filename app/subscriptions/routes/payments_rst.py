from pydantic import BaseModel
from starlette import status

from app.common.dependencies.authorization_dep import AuthorizationData
from app.common.fastapi_ext import APIRouterExt
from app.subscriptions.dependencies.payments_dep import MyPaymentByID
from app.subscriptions.models.payments_db import (
    AnyPayment,
    AnyPaymentResponseSchema,
    ManualSubscriptionPayment,
)
from app.subscriptions.schemas.subscriptions_sch import SubscriptionPeriod
from app.subscriptions.services import payments_svc

router = APIRouterExt(tags=["payments"])


class ManualSubscriptionPaymentInputSchema(BaseModel):
    period: SubscriptionPeriod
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
    return await payments_svc.create_manual_subscription_payment(
        user_id=auth_data.user_id,
        period=data.period,
        should_auto_renew=data.should_auto_renew,
    )


@router.get(
    path="/users/current/payments/{payment_id}/",
    response_model=AnyPaymentResponseSchema,
    summary="Retrieve a payment by id for the current user",
)
async def retrieve_payment(payment: MyPaymentByID) -> AnyPayment:
    return payment
