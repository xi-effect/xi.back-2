import random
from base64 import b64encode
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import pytest
from faker import Faker
from freezegun import freeze_time
from pydantic_marshals.contains import assert_contains
from pytest_lazy_fixtures import lf
from respx import MockRouter, Route
from starlette import status
from starlette.testclient import TestClient

from app.common.schemas.notifications_sch import (
    AutomaticPaymentCanceledV2NotificationPayloadSchema,
    NotificationInputV2Schema,
    NotificationKind,
    SingleUserRecipientFilterSchema,
)
from app.common.schemas.subscriptions_sch import PaidPlanKind, UserPlanUpdateEventSchema
from app.common.utils.datetime import datetime_utc_now
from app.subscriptions.models.auto_renewals_db import AutoRenewal
from app.subscriptions.models.payments_db import AnyPayment, SubscriptionPayment
from app.subscriptions.models.subscriptions_db import Subscription
from app.subscriptions.routes.yookassa_webhook_rst import (
    PERMISSION_REVOKED_REASON,
    InvalidPaymentStatusException,
    UnexpectedYooKassaEventException,
)
from app.subscriptions.schemas.payments_sch import PaymentCorrelationSchema
from app.subscriptions.schemas.subscriptions_sch import SubscriptionPeriod
from app.subscriptions.schemas.yookassa_sch import (
    YooKassaCanceledPaymentSchema,
    YooKassaCancellationDetailsSchema,
    YooKassaEventSchema,
    YooKassaEventType,
    YooKassaPaymentMethodSchema,
)
from tests.common.active_session import ActiveSession
from tests.common.assert_contains_ext import assert_nodata_response, assert_response
from tests.common.polyfactory_ext import BaseModelFactory
from tests.common.respx_ext import assert_last_httpx_request
from tests.subscriptions import factories
from tests.subscriptions.conftest import existing_subscription_parametrization

pytestmark = pytest.mark.anyio


@pytest.fixture()
def yookassa_retrieve_payment_mock(
    yookassa_respx_mock: MockRouter,
    parametrized_pending_payment: AnyPayment,
) -> Route:
    return yookassa_respx_mock.get(
        path=f"/payments/{parametrized_pending_payment.provider_payment_id}"
    )


@existing_subscription_parametrization
@pytest.mark.parametrize(
    "existing_auto_renewal",
    [
        pytest.param(None, id="no_auto_renewal"),
        pytest.param(lf("auto_renewal"), id="existing_auto_renewal"),
    ],
)
@pytest.mark.parametrize(
    "is_auto_renewal_period_specified",
    [
        pytest.param(False, id="auto_renewal_period_not_specified"),
        pytest.param(True, id="auto_renewal_period_specified"),
    ],
)
@pytest.mark.parametrize(
    "is_payment_method_saved",
    [
        pytest.param(None, id="payment_method_missing"),
        pytest.param(False, id="payment_method_not_saved"),
        pytest.param(True, id="payment_method_saved"),
    ],
)
@freeze_time()
async def test_handling_event_from_yookassa_payment_succeeded(
    active_session: ActiveSession,
    client: TestClient,
    authorized_user_id: int,
    publish_user_plan_update_mock: AsyncMock,
    yookassa_credentials: str,
    parametrized_pending_payment: AnyPayment,
    yookassa_retrieve_payment_mock: Route,
    existing_subscription: Subscription | None,
    subscription_extended_from: datetime | None,
    existing_auto_renewal: AutoRenewal | None,
    is_auto_renewal_period_specified: bool,
    is_payment_method_saved: bool | None,
) -> None:
    saved_yookassa_payment_method: YooKassaPaymentMethodSchema | None = (
        None
        if is_payment_method_saved is None
        else factories.YooKassaPaymentMethodFactory.build(saved=is_payment_method_saved)
    )
    auto_renewal_period = (
        random.choice(list(SubscriptionPeriod))
        if is_auto_renewal_period_specified
        else None
    )
    yookassa_retrieve_payment_mock.respond(
        json=factories.YooKassaSucceededPaymentFactory.build_json(
            metadata=PaymentCorrelationSchema(
                payment_id=parametrized_pending_payment.id,
                auto_renewal_period=auto_renewal_period,
            ),
            payment_method=saved_yookassa_payment_method,
        )
    )

    assert_nodata_response(
        client.post(
            "/api/public/subscription-service/yookassa-events/",
            json=factories.YooKassaEventFactory.build_json(
                event=YooKassaEventType.PAYMENT_SUCCEEDED,
                object=factories.YooKassaEventObjectFactory.build(
                    id=parametrized_pending_payment.provider_payment_id
                ),
            ),
        ),
        expected_code=status.HTTP_200_OK,
    )

    async with active_session() as session:
        session.add(parametrized_pending_payment)
        await session.refresh(parametrized_pending_payment)
        assert_contains(
            parametrized_pending_payment,
            {"completed_at": datetime_utc_now(), "cancellation_reason": None},
        )

        subscription = await Subscription.find_first_by_id(authorized_user_id)
        assert subscription is not None
        assert_contains(
            subscription,
            {
                "plan_kind": PaidPlanKind.PRO,
                "ends_at": (subscription_extended_from or datetime_utc_now())
                + timedelta(days=parametrized_pending_payment.subscription_days),
            },
        )
        if existing_subscription is None:
            await subscription.delete()

        auto_renewal = await AutoRenewal.find_first_by_id(authorized_user_id)
        if (
            auto_renewal_period is not None
            and saved_yookassa_payment_method is not None
            and saved_yookassa_payment_method.saved
        ):
            assert auto_renewal is not None
            assert_contains(
                auto_renewal,
                {
                    "provider_payment_method_id": saved_yookassa_payment_method.id,
                    "renewal_period": auto_renewal_period,
                },
            )
            if existing_auto_renewal is None:
                await auto_renewal.delete()
        else:
            assert auto_renewal is None

    assert_last_httpx_request(
        yookassa_retrieve_payment_mock,
        expected_headers={
            "Authorization": f"Basic {b64encode(yookassa_credentials.encode()).decode()}",
        },
    )
    publish_user_plan_update_mock.assert_awaited_once_with(
        UserPlanUpdateEventSchema(user_id=authorized_user_id)
    )


async def test_handling_event_from_yookassa_payment_succeeded_payment_not_found(
    yookassa_respx_mock: MockRouter,
    client: TestClient,
    yookassa_credentials: str,
) -> None:
    yookassa_event: YooKassaEventSchema = factories.YooKassaEventFactory.build(
        event=YooKassaEventType.PAYMENT_SUCCEEDED
    )
    yookassa_retrieve_payment_mock = yookassa_respx_mock.get(
        path=f"/payments/{yookassa_event.object.id}"
    ).respond(json=factories.YooKassaSucceededPaymentFactory.build_json())

    assert_response(
        client.post(
            "/api/public/subscription-service/yookassa-events/",
            json=yookassa_event.model_dump(mode="json"),
        ),
        expected_code=status.HTTP_404_NOT_FOUND,
        expected_json={"detail": "Payment not found"},
    )

    assert_last_httpx_request(
        yookassa_retrieve_payment_mock,
        expected_headers={
            "Authorization": f"Basic {b64encode(yookassa_credentials.encode()).decode()}",
        },
    )


@pytest.mark.parametrize(
    (
        "parametrized_pending_payment",
        "is_permission_revoked",
        "existing_auto_renewal",
        "is_auto_renewal_expected_to_be_absent",
        "is_notification_expected",
    ),
    [
        pytest.param(
            lf("pending_manual_subscription_payment"),
            False,
            None,
            True,
            False,
            id="manual_other_reason_no_auto_renewal",
        ),
        pytest.param(
            lf("pending_manual_subscription_payment"),
            False,
            lf("auto_renewal"),
            False,
            False,
            id="manual_other_reason_existing_auto_renewal",
        ),
        pytest.param(
            lf("pending_manual_subscription_payment"),
            True,
            None,
            True,
            False,
            id="manual_permission_revoked_no_auto_renewal",
        ),
        pytest.param(
            lf("pending_manual_subscription_payment"),
            True,
            lf("auto_renewal"),
            True,
            False,
            id="manual_permission_revoked_existing_auto_renewal",
        ),
        pytest.param(
            lf("pending_automatic_subscription_payment"),
            False,
            None,
            True,
            True,
            id="automatic_other_reason_no_auto_renewal",
        ),
        pytest.param(
            lf("pending_automatic_subscription_payment"),
            False,
            lf("auto_renewal"),
            False,
            True,
            id="automatic_other_reason_existing_auto_renewal",
        ),
        pytest.param(
            lf("pending_automatic_subscription_payment"),
            True,
            None,
            True,
            False,
            id="automatic_permission_revoked_no_auto_renewal",
        ),
        pytest.param(
            lf("pending_automatic_subscription_payment"),
            True,
            lf("auto_renewal"),
            True,
            False,
            id="automatic_permission_revoked_existing_auto_renewal",
        ),
    ],
)
@freeze_time()
async def test_handling_event_from_yookassa_payment_canceled(
    faker: Faker,
    active_session: ActiveSession,
    client: TestClient,
    authorized_user_id: int,
    send_notification_mock: AsyncMock,
    yookassa_credentials: str,
    yookassa_retrieve_payment_mock: Route,
    parametrized_pending_payment: AnyPayment,
    is_permission_revoked: bool,
    existing_auto_renewal: AutoRenewal | None,
    is_auto_renewal_expected_to_be_absent: bool,
    is_notification_expected: bool,
) -> None:
    cancellation_reason: str = (
        PERMISSION_REVOKED_REASON if is_permission_revoked else faker.word()
    )
    yookassa_payment: YooKassaCanceledPaymentSchema = (
        factories.YooKassaCanceledPaymentFactory.build(
            metadata=PaymentCorrelationSchema(
                payment_id=parametrized_pending_payment.id
            ),
            cancellation_details=YooKassaCancellationDetailsSchema(
                reason=cancellation_reason
            ),
        )
    )
    yookassa_retrieve_payment_mock.respond(
        json=yookassa_payment.model_dump(mode="json")
    )

    assert_nodata_response(
        client.post(
            "/api/public/subscription-service/yookassa-events/",
            json=factories.YooKassaEventFactory.build_json(
                event=YooKassaEventType.PAYMENT_CANCELED,
                object=factories.YooKassaEventObjectFactory.build(
                    id=parametrized_pending_payment.provider_payment_id
                ),
            ),
        ),
        expected_code=status.HTTP_200_OK,
    )

    async with active_session() as session:
        session.add(parametrized_pending_payment)
        await session.refresh(parametrized_pending_payment)
        assert_contains(
            parametrized_pending_payment,
            {
                "completed_at": datetime_utc_now(),
                "cancellation_reason": cancellation_reason,
            },
        )

        assert await Subscription.find_first_by_id(authorized_user_id) is None

        auto_renewal = await AutoRenewal.find_first_by_id(authorized_user_id)
        if is_auto_renewal_expected_to_be_absent:
            assert auto_renewal is None
        else:
            assert existing_auto_renewal is not None
            assert auto_renewal is not None
            assert_contains(
                auto_renewal,
                {
                    "provider_payment_method_id": existing_auto_renewal.provider_payment_method_id,
                    "renewal_period": existing_auto_renewal.renewal_period,
                },
            )

    if is_notification_expected:
        send_notification_mock.assert_awaited_once_with(
            NotificationInputV2Schema(
                payload=AutomaticPaymentCanceledV2NotificationPayloadSchema(
                    kind=NotificationKind.AUTOMATIC_PAYMENT_CANCELED_V2,
                    payment_id=parametrized_pending_payment.id,
                    cancellation_reason=cancellation_reason,
                ),
                recipient_filters=[
                    SingleUserRecipientFilterSchema(user_id=authorized_user_id),
                ],
            ),
        )
    else:
        send_notification_mock.assert_not_called()

    assert_last_httpx_request(
        yookassa_retrieve_payment_mock,
        expected_headers={
            "Authorization": f"Basic {b64encode(yookassa_credentials.encode()).decode()}",
        },
    )


async def test_handling_event_from_yookassa_payment_canceled_payment_not_found(
    yookassa_respx_mock: MockRouter,
    client: TestClient,
    yookassa_credentials: str,
) -> None:
    yookassa_event: YooKassaEventSchema = factories.YooKassaEventFactory.build(
        event=YooKassaEventType.PAYMENT_CANCELED
    )
    yookassa_retrieve_payment_mock = yookassa_respx_mock.get(
        path=f"/payments/{yookassa_event.object.id}"
    ).respond(json=factories.YooKassaCanceledPaymentFactory.build_json())

    assert_response(
        client.post(
            "/api/public/subscription-service/yookassa-events/",
            json=yookassa_event.model_dump(mode="json"),
        ),
        expected_code=status.HTTP_404_NOT_FOUND,
        expected_json={"detail": "Payment not found"},
    )

    assert_last_httpx_request(
        yookassa_retrieve_payment_mock,
        expected_headers={
            "Authorization": f"Basic {b64encode(yookassa_credentials.encode()).decode()}",
        },
    )


@pytest.mark.parametrize(
    ("event_type", "yookassa_payment_factory"),
    [
        pytest.param(
            YooKassaEventType.PAYMENT_SUCCEEDED,
            factories.YooKassaSucceededPaymentFactory,
            id="payment_succeeded",
        ),
        pytest.param(
            YooKassaEventType.PAYMENT_CANCELED,
            factories.YooKassaCanceledPaymentFactory,
            id="payment_canceled",
        ),
    ],
)
async def test_handling_event_from_yookassa_payment_already_completed(
    active_session: ActiveSession,
    yookassa_respx_mock: MockRouter,
    client: TestClient,
    authorized_user_id: int,
    yookassa_credentials: str,
    parametrized_completed_payment: AnyPayment,
    event_type: YooKassaEventType,
    yookassa_payment_factory: type[BaseModelFactory[Any]],
) -> None:
    yookassa_retrieve_payment_mock = yookassa_respx_mock.get(
        path=f"/payments/{parametrized_completed_payment.provider_payment_id}"
    ).respond(
        json=yookassa_payment_factory.build_json(
            metadata=PaymentCorrelationSchema(
                payment_id=parametrized_completed_payment.id
            )
        )
    )

    assert_nodata_response(
        client.post(
            "/api/public/subscription-service/yookassa-events/",
            json=factories.YooKassaEventFactory.build_json(
                event=event_type,
                object=factories.YooKassaEventObjectFactory.build(
                    id=parametrized_completed_payment.provider_payment_id
                ),
            ),
        ),
        expected_code=status.HTTP_200_OK,
    )

    async with active_session():
        payment = await SubscriptionPayment.find_first_by_id(
            parametrized_completed_payment.id
        )
        assert payment is not None
        assert_contains(
            payment,
            {
                "completed_at": parametrized_completed_payment.completed_at,
                "cancellation_reason": None,
            },
        )

        assert await Subscription.find_first_by_id(authorized_user_id) is None

    assert_last_httpx_request(
        yookassa_retrieve_payment_mock,
        expected_headers={
            "Authorization": f"Basic {b64encode(yookassa_credentials.encode()).decode()}",
        },
    )


async def test_handling_event_from_yookassa_unexpected_event(
    faker: Faker,
    yookassa_respx_mock: MockRouter,
    client: TestClient,
) -> None:
    with pytest.raises(UnexpectedYooKassaEventException):
        client.post(
            "/api/public/subscription-service/yookassa-events/",
            json=factories.YooKassaEventFactory.build_json(event=faker.pystr()),
        )

    assert yookassa_respx_mock.calls.call_count == 0


@pytest.mark.parametrize(
    "yookassa_payment_factory",
    [
        pytest.param(factories.YooKassaPendingPaymentFactory, id="pending"),
        pytest.param(
            factories.YooKassaWaitingForCapturePaymentFactory,
            id="waiting_for_capture",
        ),
    ],
)
async def test_handling_event_from_yookassa_invalid_payment_status(
    active_session: ActiveSession,
    client: TestClient,
    authorized_user_id: int,
    yookassa_credentials: str,
    parametrized_pending_payment: AnyPayment,
    yookassa_retrieve_payment_mock: Route,
    yookassa_payment_factory: type[BaseModelFactory[Any]],
) -> None:
    yookassa_retrieve_payment_mock.respond(
        json=yookassa_payment_factory.build_json(
            metadata=PaymentCorrelationSchema(
                payment_id=parametrized_pending_payment.id
            )
        )
    )

    with pytest.raises(InvalidPaymentStatusException):
        client.post(
            "/api/public/subscription-service/yookassa-events/",
            json=factories.YooKassaEventFactory.build_json(
                event=YooKassaEventType.PAYMENT_SUCCEEDED,
                object=factories.YooKassaEventObjectFactory.build(
                    id=parametrized_pending_payment.provider_payment_id
                ),
            ),
        )

    async with active_session() as session:
        session.add(parametrized_pending_payment)
        await session.refresh(parametrized_pending_payment)
        assert_contains(
            parametrized_pending_payment,
            {"completed_at": None, "cancellation_reason": None},
        )

        assert await Subscription.find_first_by_id(authorized_user_id) is None

    assert_last_httpx_request(
        yookassa_retrieve_payment_mock,
        expected_headers={
            "Authorization": f"Basic {b64encode(yookassa_credentials.encode()).decode()}",
        },
    )
