from typing import Final, assert_never
from uuid import UUID

from app.common.config_bdg import notifications_bridge, subscriptions_bridge
from app.common.fastapi_ext import APIRouterExt
from app.common.schemas.notifications_sch import (
    AutomaticPaymentCanceledV2NotificationPayloadSchema,
    NotificationInputV2Schema,
    NotificationKind,
    SingleUserRecipientFilterSchema,
)
from app.common.schemas.subscriptions_sch import UserPlanUpdateEventSchema
from app.subscriptions.config import yookassa_client
from app.subscriptions.dependencies.payments_dep import PaymentResponses
from app.subscriptions.models.auto_renewals_db import AutoRenewal
from app.subscriptions.models.payments_db import PaymentKind, SubscriptionPayment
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


async def find_and_complete_payment_by_id(
    payment_id: UUID,
    cancellation_reason: str | None = None,
) -> SubscriptionPayment | None:
    payment = await SubscriptionPayment.find_and_complete_by_id(
        payment_id=payment_id,
        cancellation_reason=cancellation_reason,
    )
    if payment is None and not await SubscriptionPayment.is_present_by_id(
        payment_id=payment_id,
    ):
        raise PaymentResponses.PAYMENT_NOT_FOUND
    return payment


async def handle_succeeded_payment(
    yookassa_payment: YooKassaSucceededPaymentSchema,
) -> None:
    payment = await find_and_complete_payment_by_id(
        payment_id=yookassa_payment.metadata.payment_id,
    )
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
    cancellation_reason: str = yookassa_payment.cancellation_details.reason
    payment = await find_and_complete_payment_by_id(
        payment_id=yookassa_payment.metadata.payment_id,
        cancellation_reason=cancellation_reason,
    )
    if payment is None:
        return  # the payment was already completed, the event is a repeated one

    if cancellation_reason == PERMISSION_REVOKED_REASON:
        await AutoRenewal.delete_by_user_id(user_id=payment.user_id)
    elif payment.kind is PaymentKind.AUTOMATIC_SUBSCRIPTION:
        await notifications_bridge.send_notification(
            NotificationInputV2Schema(
                payload=AutomaticPaymentCanceledV2NotificationPayloadSchema(
                    kind=NotificationKind.AUTOMATIC_PAYMENT_CANCELED_V2,
                    payment_id=payment.id,
                    cancellation_reason=cancellation_reason,
                ),
                recipient_filters=[
                    SingleUserRecipientFilterSchema(user_id=payment.user_id),
                ],
            )
        )


class UnexpectedYooKassaEventException(Exception):
    pass


class InvalidPaymentStatusException(Exception):
    pass


@router.post(
    path="/yookassa-events/",
    responses=PaymentResponses.responses(),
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
