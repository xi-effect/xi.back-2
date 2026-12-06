from typing import Final, assert_never

from app.common.config_bdg import subscriptions_bridge
from app.common.fastapi_ext import APIRouterExt
from app.common.schemas.subscriptions_sch import UserPlanUpdateEventSchema
from app.subscriptions.config import yookassa_client
from app.subscriptions.models.auto_renewals_db import AutoRenewal
from app.subscriptions.models.payments_db import SubscriptionPayment
from app.subscriptions.models.subscriptions_db import Subscription
from app.subscriptions.schemas.yookassa_sch import (
    YooKassaCanceledPaymentSchema,
    YooKassaEventSchema,
    YooKassaEventType,
    YooKassaPendingPaymentSchema,
    YooKassaSucceededPaymentSchema,
    YooKassaWaitingForCapturePaymentSchema,
)

router = APIRouterExt()


class SucceededPaymentNotFoundException(Exception):
    pass


async def handle_succeeded_payment(
    yookassa_payment: YooKassaSucceededPaymentSchema,
) -> None:
    payment_id = yookassa_payment.metadata.payment_id
    payment = await SubscriptionPayment.find_first_by_id(payment_id)
    if payment is None:
        raise SucceededPaymentNotFoundException(payment_id)

    payment = await payment.find_and_complete_by_id(payment_id=payment_id)
    if payment is None:
        return  # the payment was already completed, the event is a repeated one

    await Subscription.add_subscription_days_by_user_id(
        user_id=payment.user_id,
        subscription_days=payment.subscription_days,
    )
    await subscriptions_bridge.publish_user_plan_update(
        UserPlanUpdateEventSchema(user_id=payment.user_id)
    )

    if (
        yookassa_payment.metadata.auto_renewal_period is not None
        and yookassa_payment.payment_method is not None
        and yookassa_payment.payment_method.saved
    ):
        await AutoRenewal.upsert_by_user_id(
            user_id=payment.user_id,
            provider_payment_method_id=yookassa_payment.payment_method.id,
            renewal_period=yookassa_payment.metadata.auto_renewal_period,
        )
    else:
        await AutoRenewal.delete_by_user_id(user_id=payment.user_id)


PERMISSION_REVOKED_REASON: Final[str] = "permission_revoked"


async def handle_canceled_payment(
    yookassa_payment: YooKassaCanceledPaymentSchema,
) -> None:
    payment_id = yookassa_payment.metadata.payment_id
    payment = await SubscriptionPayment.find_first_by_id(payment_id)
    if payment is None:
        return  # the payment is unknown

    cancellation_reason: str = yookassa_payment.cancellation_details.reason
    payment = await payment.find_and_complete_by_id(
        payment_id=payment_id,
        cancellation_reason=cancellation_reason,
    )
    if payment is None:
        return  # the payment was already completed

    if cancellation_reason == PERMISSION_REVOKED_REASON:
        await AutoRenewal.delete_by_user_id(user_id=payment.user_id)


class UnexpectedYooKassaEventException(Exception):
    pass


class InvalidPaymentStatusException(Exception):
    pass


@router.post(
    path="/yookassa-events/",
    summary="Execute YooKassa webhook for payments",
)
async def handle_event_from_yookassa(event: YooKassaEventSchema) -> None:
    if event.event not in YooKassaEventType:
        raise UnexpectedYooKassaEventException(event.event)

    yookassa_payment = await yookassa_client.retrieve_payment(
        provider_payment_id=event.object.id
    )

    match yookassa_payment:
        case YooKassaSucceededPaymentSchema():
            await handle_succeeded_payment(yookassa_payment)
        case YooKassaCanceledPaymentSchema():
            await handle_canceled_payment(yookassa_payment)
        case YooKassaPendingPaymentSchema() | YooKassaWaitingForCapturePaymentSchema():
            raise InvalidPaymentStatusException(yookassa_payment.status)
        case _:
            assert_never(yookassa_payment)
